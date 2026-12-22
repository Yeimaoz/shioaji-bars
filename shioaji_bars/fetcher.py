"""Fetch historical one-minute kbars via shioaji SDK.

Timestamps: shioaji stamps `ts` with the Taiwan wall-clock time written as if
it were an epoch (nanoseconds, no timezone) and labels a bar by the minute it
closes in. This module returns `open_time`: the real UTC instant of the start
of the minute. Nothing else in
the vendor's values is changed. See docs/data-contract.md.
"""

from __future__ import annotations

import calendar
import logging
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)

# Map common short symbols -> primary contract attribute path in api.Contracts.
# Spec design D8 §8 open question: "smart-detect (length+digit pattern)".
# Phase 1a impl: if contract looks like a known shortcode, resolve via
# api.Contracts.Futures.{SHORT_TO_CODE[short]}; if it looks like an explicit
# delivery code (e.g. MXFM4 with digit+letter at end), look up nested.
# Else assume stock code (digits).

FUT_SHORTCODE_MAP = {
    "MTX": "MXF",   # 小台
    "TXF": "TXF",   # 大台
    "TMF": "TMF",   # 微台
}

_MISSING = object()


def _lookup(node: Any, name: str, default: Any = None) -> Any:
    """Child `name` of a contracts node, by attribute then by key.

    Never probe a contracts node with `hasattr` or three-argument `getattr`:
    from shioaji 1.7 the groups are typed views whose attribute access raises
    KeyError for an unknown name, which those two do not catch.
    """
    try:
        return getattr(node, name)
    except (AttributeError, KeyError):
        pass
    try:
        return node[name]
    except (KeyError, TypeError, AttributeError):
        return default


def _resolve_contract(api: Any, contract: str) -> Any:
    """Resolve a user-given contract string to a shioaji.Contract instance.

    Strategy:
    - Stock code (all digits, length 4): api.Contracts.Stocks.TSE.{code}
    - Shortcode (MTX/TXF/TMF): pick the nearest-month from api.Contracts.Futures.{MXF/TXF/TMF}
      Prefers MXFR1/TXFR1/TMFR1 rolling front-month key (shioaji standard).
    - Explicit delivery code (e.g. MXFM4): nested lookup
    """
    # Try Futures lookup first
    fut = getattr(api.Contracts, "Futures", None)
    if fut is not None:
        if contract in FUT_SHORTCODE_MAP:
            # shortcode -> rolling front-month (MXFR1/TXFR1/TMFR1 — shioaji standard)
            group_key = FUT_SHORTCODE_MAP[contract]
            group = _lookup(fut, group_key)
            if group is not None:
                # H1 fix: Prefer explicit rolling key (R1 = front-month rolling)
                rolling_key = group_key + "R1"
                found = _lookup(group, rolling_key, _MISSING)
                if found is not _MISSING:
                    return found
                logger.warning(
                    "[_resolve_contract] R1 key %r not found in %s for shortcode %r "
                    "— R1 key unavailable, cannot safely resolve front-month contract",
                    rolling_key, type(group).__name__, contract,
                )
                raise ValueError(
                    f"Cannot resolve front-month contract for shortcode {contract!r}: "
                    f"R1 key {rolling_key!r} not found in group {type(group).__name__}. "
                    "Ensure shioaji SDK is up to date or use an explicit delivery code "
                    "(e.g. 'MXFM4') instead of a shortcode."
                )
        # Try explicit delivery code (e.g. MXFM4)
        found = _lookup(_lookup(fut, contract[:3]), contract, _MISSING)
        if found is not _MISSING:
            return found

    # Stocks fallback (4-digit code)
    if contract.isdigit() and len(contract) == 4:
        stocks = getattr(api.Contracts, "Stocks", None)
        if stocks is not None:
            # Try TSE first, then OTC
            for exchange in ("TSE", "OTC"):
                found = _lookup(_lookup(stocks, exchange), contract, _MISSING)
                if found is not _MISSING:
                    return found

    raise ValueError(f"could not resolve contract: {contract!r}")


# Asia/Taipei has been a fixed UTC+8 with no daylight saving since 1980, so the
# conversion below is exact and reversible for every date shioaji serves.
_TAIPEI_OFFSET_NS = 8 * 3600 * 1_000_000_000


_BAR_NS = 60 * 1_000_000_000


def _vendor_bar_ts_to_open_time_ms(ts_ns: list[int]) -> pd.Series:
    """shioaji bar `ts` (Taiwan wall clock, END of the minute) -> bar start, UTC ms."""
    start_ns = pd.Series(ts_ns, dtype="int64") - _TAIPEI_OFFSET_NS - _BAR_NS
    return start_ns // 1_000_000


def _utc_day(value: str | date, name: str) -> date:
    """Parse a `start` / `end` argument: a UTC calendar day, nothing finer."""
    if isinstance(value, str):
        return date.fromisoformat(value)
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    raise TypeError(f"{name} must be a YYYY-MM-DD str or a datetime.date, got {value!r}")


_DAY_MS = 86_400_000


def fetch_kbars(
    api: Any,
    contract: str,
    *,
    start: str | date,
    end: str | date,
) -> pd.DataFrame:
    """Fetch historical one-minute kbars from shioaji.

    shioaji serves one-minute bars only, and so does this function. Build
    longer bars from them downstream.

    Args:
        api: logged-in shioaji.Shioaji() instance
        contract: "MTX" / "TXF" / "TMF" shortcode, "MXFM4"-style explicit
            delivery code, or 4-digit stock code.
        start: first UTC calendar day, YYYY-MM-DD str or datetime.date
        end: last UTC calendar day, inclusive

    Returns:
        DataFrame cols: open_time (int64 UTC ms), open, high, low, close,
        volume, amount

        `open_time` is the real UTC instant of the START of the one-minute
        bar, in milliseconds since the epoch. shioaji labels a bar by its
        closing minute in Taiwan wall-clock time; the package subtracts the
        eight-hour offset and one minute. The first day-session futures bar
        (vendor label 08:46 Taipei) has open_time 00:45 UTC and holds the
        trades of [00:45, 00:46). The last bar of a session also holds the
        trades stamped at the closing instant; see docs/data-contract.md.

        The result holds exactly the bars with
        start 00:00 UTC <= open_time < (end + 1 day) 00:00 UTC. A UTC day never
        splits a Taiwan session: it holds that date's day session (from 00:45
        UTC) and the night session that opens the same afternoon (07:00-21:00
        UTC). shioaji itself selects by Taiwan calendar date, so the function
        requests `start` through `end + 1 day` from it and trims.
    """
    first, last = _utc_day(start, "start"), _utc_day(end, "end")
    if first > last:
        raise ValueError(f"start {first} is after end {last}")
    c = _resolve_contract(api, contract)
    # A UTC day runs 08:00 Taipei to 08:00 Taipei the next day, so the vendor
    # needs one more Taiwan date than the caller asked for.
    raw = api.kbars(contract=c, start=first.isoformat(),
                    end=(last + timedelta(days=1)).isoformat())
    # shioaji returns object with attribute lists (ts in ns, Taiwan wall clock,
    # labelled with the minute the bar closes in)
    df = pd.DataFrame({
        "open_time": _vendor_bar_ts_to_open_time_ms(list(raw.ts)),
        "open": list(raw.Open),
        "high": list(raw.High),
        "low": list(raw.Low),
        "close": list(raw.Close),
        "volume": list(raw.Volume),
        "amount": list(raw.Amount),
    })
    lo = calendar.timegm(first.timetuple()) * 1000
    hi = calendar.timegm(last.timetuple()) * 1000 + _DAY_MS
    return df[(df["open_time"] >= lo) & (df["open_time"] < hi)].reset_index(drop=True)
