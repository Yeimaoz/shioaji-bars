from datetime import date, datetime
from unittest.mock import MagicMock

import pandas as pd
import pytest

from shioaji_bars.fetcher import fetch_kbars, fetch_snapshots


def _mock_kbars_response():
    """shioaji api.kbars returns object with .ts/.Open/.High/.Low/.Close/.Volume/.Amount lists."""
    obj = MagicMock()
    # 2024-01-01 08:46 and 08:47 Taiwan wall clock, written as epoch ns
    obj.ts = [1704098760_000_000_000, 1704098820_000_000_000]
    obj.Open = [100.0, 101.0]
    obj.High = [105.0, 106.0]
    obj.Low = [95.0, 96.0]
    obj.Close = [102.0, 103.0]
    obj.Volume = [1000, 1100]
    obj.Amount = [102000.0, 113300.0]
    return obj


def test_fetch_kbars_returns_dataframe():
    api = MagicMock()
    api.kbars.return_value = _mock_kbars_response()
    # H2 fix: mock as dict so _resolve_contract dict-branch works
    rolling = MagicMock(code="MXFR1")
    api.Contracts.Futures.MXF = {"MXFR1": rolling, "MXFM4": MagicMock(code="MXFM4")}

    df = fetch_kbars(api, contract="MTX",
                     start="2024-01-01", end="2024-01-02")
    assert isinstance(df, pd.DataFrame)
    assert list(df.columns) == ["open_time", "open", "high", "low", "close",
                                 "volume", "amount"]
    assert len(df) == 2
    assert df["close"].iloc[0] == 102.0
    # Verify rolling MXFR1 was the contract passed (disjunction fixed: kwargs-only)
    _args, kwargs = api.kbars.call_args
    assert kwargs.get("contract") is rolling


def test_fetch_kbars_open_time_is_the_bar_start_in_utc_ms():
    """shioaji labels a bar with its closing minute in Taiwan wall clock.

    open_time is that label minus eight hours and one minute, as UTC ms.
    """
    api = MagicMock()
    raw = _mock_kbars_response()
    # 2026-12-21 08:46:00 written as if it were an epoch: the first day-session
    # bar, holding the trades of [08:45, 08:46) Taipei.
    raw.ts = [int(pd.Timestamp("2026-12-21 08:46:00").value),
              int(pd.Timestamp("2026-12-21 08:47:00").value)]
    api.kbars.return_value = raw
    api.Contracts.Futures.MXF = {"MXFR1": MagicMock(code="MXFR1")}

    df = fetch_kbars(api, contract="MTX", start="2026-12-21", end="2026-12-21")

    assert str(df["open_time"].dtype) == "int64"
    opened = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    assert list(opened) == [pd.Timestamp("2026-12-21 00:45:00", tz="UTC"),
                            pd.Timestamp("2026-12-21 00:46:00", tz="UTC")]
    assert opened.dt.tz_convert("Asia/Taipei").dt.strftime("%H:%M").tolist() == ["08:45", "08:46"]
    # every other value is the vendor's, untouched
    assert df["open"].tolist() == raw.Open
    assert df["volume"].tolist() == raw.Volume
    assert df["amount"].tolist() == raw.Amount


def test_fetch_kbars_uses_explicit_contract_code():
    """Passing 'MXFM4' (specific delivery code) should look up that exact contract."""
    api = MagicMock()
    api.kbars.return_value = _mock_kbars_response()
    specific = MagicMock(code="MXFM4")
    # H2 fix: dict form for group; explicit code lookup uses dict key
    api.Contracts.Futures.MXF = {"MXFR1": MagicMock(code="MXFR1"), "MXFM4": specific}
    fetch_kbars(api, contract="MXFM4",
                start="2024-01-01", end="2024-01-02")
    _args, kwargs = api.kbars.call_args
    assert kwargs.get("contract") is specific


def test_fetch_kbars_raises_for_unknown_contract():
    """Unresolvable contract string must raise ValueError."""
    api = MagicMock()
    api.Contracts.Futures = None
    api.Contracts.Stocks = None

    with pytest.raises(ValueError, match="could not resolve contract"):
        fetch_kbars(api, contract="FAKE", start="2024-01-01", end="2024-01-02")


def test_fetch_kbars_stock_code_uses_tse_path():
    """4-digit stock code must resolve via api.Contracts.Stocks.TSE."""
    api = MagicMock()
    api.kbars.return_value = _mock_kbars_response()
    stock_contract = MagicMock(code="2330")
    api.Contracts.Futures = None
    api.Contracts.Stocks.TSE = {"2330": stock_contract}

    fetch_kbars(api, contract="2330", start="2024-01-01", end="2024-01-02")
    _args, kwargs = api.kbars.call_args
    assert kwargs.get("contract") is stock_contract


def test_fetch_kbars_r1_fallback_missing_raises_valueerror():
    """If R1 key is absent from the group, _resolve_contract must raise ValueError
    rather than silently returning the group object (wrong-contract bug)."""
    api = MagicMock()
    # Group has only non-R1 entries — no MXFR1 key
    other = MagicMock(code="MXFM4")
    api.Contracts.Futures.MXF = {"MXFM4": other}

    with pytest.raises(ValueError, match="Cannot resolve front-month"):
        fetch_kbars(api, contract="MTX", start="2024-01-01", end="2024-01-02")


def test_fetch_kbars_r1_fallback_logs_warning(caplog):
    """When R1 key is absent, a warning must be logged before the ValueError."""
    api = MagicMock()
    api.Contracts.Futures.MXF = {"MXFM4": MagicMock(code="MXFM4")}

    with caplog.at_level("WARNING"), pytest.raises(ValueError):
        fetch_kbars(api, contract="MTX", start="2024-01-01", end="2024-01-02")

    assert any("R1 key" in r.message for r in caplog.records), (
        "expected warning about missing R1 key"
    )


def _bars_at(labels):
    """A kbars response whose bars carry these Taiwan wall-clock labels."""
    raw = MagicMock()
    raw.ts = [int(pd.Timestamp(label).value) for label in labels]
    n = len(labels)
    raw.Open = raw.High = raw.Low = raw.Close = [100.0] * n
    raw.Volume = [1] * n
    raw.Amount = [100.0] * n
    return raw


def _mtx_api(raw):
    api = MagicMock()
    api.kbars.return_value = raw
    api.Contracts.Futures.MXF = {"MXFR1": MagicMock(code="MXFR1")}
    return api


def test_fetch_kbars_returns_exactly_the_requested_utc_days():
    """shioaji selects by Taiwan date; the caller asks for UTC days."""
    api = _mtx_api(_bars_at([
        "2026-12-21 05:00:00",  # night session of the 18th: 2026-12-20 20:59 UTC
        "2026-12-21 08:00:00",  # 2026-12-20 23:59 UTC
        "2026-12-21 08:01:00",  # 2026-12-21 00:00 UTC, first minute of the day
        "2026-12-21 08:46:00",  # day session
        "2026-12-22 05:00:00",  # night session, 2026-12-21 20:59 UTC
        "2026-12-22 08:00:00",  # 2026-12-21 23:59 UTC, last minute of the day
        "2026-12-22 08:01:00",  # 2026-12-22 00:00 UTC
        "2026-12-22 08:46:00",
    ]))

    df = fetch_kbars(api, contract="MTX", start="2026-12-21", end="2026-12-21")

    opened = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    assert opened.dt.strftime("%m-%d %H:%M").tolist() == [
        "12-21 00:00", "12-21 00:45", "12-21 20:59", "12-21 23:59"]
    assert df.index.tolist() == [0, 1, 2, 3]


def test_fetch_kbars_asks_the_vendor_for_one_more_taiwan_date():
    api = _mtx_api(_bars_at([]))
    fetch_kbars(api, contract="MTX", start="2026-12-21", end=date(2026, 12, 23))
    kwargs = api.kbars.call_args.kwargs
    assert (kwargs["start"], kwargs["end"]) == ("2026-12-21", "2026-12-24")


def test_fetch_kbars_rejects_a_datetime():
    """A range is whole UTC days; a time of day has no meaning here."""
    api = _mtx_api(_bars_at([]))
    with pytest.raises(TypeError, match="start must be"):
        fetch_kbars(api, contract="MTX", start=datetime(2026, 12, 21, 9), end="2026-12-21")
    api.kbars.assert_not_called()


def test_fetch_kbars_rejects_a_malformed_date():
    api = _mtx_api(_bars_at([]))
    with pytest.raises(ValueError):
        fetch_kbars(api, contract="MTX", start="2026/12/21", end="2026-12-21")
    api.kbars.assert_not_called()


def test_fetch_kbars_rejects_start_after_end():
    api = _mtx_api(_bars_at([]))
    with pytest.raises(ValueError, match="after end"):
        fetch_kbars(api, contract="MTX", start="2026-12-22", end="2026-12-21")
    api.kbars.assert_not_called()


def test_fetch_snapshots_returns_list_of_dicts():
    api = MagicMock()
    snap1 = MagicMock(code="MXFR1", close=18000.0, volume=12345,
                       ts=1704067260_000_000_000)
    snap2 = MagicMock(code="TXFR1", close=18500.0, volume=23456,
                       ts=1704067260_000_000_000)
    api.snapshots.return_value = [snap1, snap2]
    api.Contracts.Futures.MXF = {"MXFR1": MagicMock(code="MXFR1")}
    api.Contracts.Futures.TXF = {"TXFR1": MagicMock(code="TXFR1")}

    out = fetch_snapshots(api, contracts=["MTX", "TXF"])
    assert isinstance(out, list)
    assert len(out) == 2
    assert {s["code"] for s in out} == {"MXFR1", "TXFR1"}
    # vendor ts is Taiwan wall clock as epoch ns -> real UTC is 8 hours earlier
    assert out[0]["ts"] == 1704067260_000_000_000 - 8 * 3600 * 1_000_000_000


def test_fetch_snapshots_keeps_a_missing_ts_as_none():
    api = MagicMock()
    api.snapshots.return_value = [MagicMock(code="MXFR1", close=1.0, volume=1, ts=None)]
    api.Contracts.Futures.MXF = {"MXFR1": MagicMock(code="MXFR1")}

    out = fetch_snapshots(api, contracts=["MTX"])
    assert out[0]["ts"] is None


def test_fetch_kbars_with_no_bars_keeps_the_open_time_dtype():
    """A range with no bars must still give an int64 open_time column."""
    api = MagicMock()
    raw = MagicMock()
    raw.ts = raw.Open = raw.High = raw.Low = raw.Close = raw.Volume = raw.Amount = []
    api.kbars.return_value = raw
    api.Contracts.Futures.MXF = {"MXFR1": MagicMock(code="MXFR1")}

    df = fetch_kbars(api, contract="MTX", start="2024-01-01", end="2024-01-01")

    assert len(df) == 0
    assert str(df["open_time"].dtype) == "int64"
