---
name: shioaji-bars
description: |
  Use when fetching Taiwan stock / TAIFEX futures historical 1-min OHLCV bars
  via the SinoPac shioaji SDK into parquet. Requires a shioaji account + API
  key (this is an authenticated, non-public data source). Covers
  login/credentials, the Taiwan trading-session re-fetch ban, fetch_kbars /
  list_contracts usage, the output schema, and how this differs from a public
  crypto bars fetcher (public-vs-authenticated).
  抓台股 / 台指期歷史 1 分 K 或列合約落 parquet 時使用；需永豐金 shioaji 帳號。
---

# shioaji-bars usage

`shioaji-bars` is a thin fetcher over the SinoPac (永豐金) **shioaji** SDK that
pulls Taiwan-market historical one-minute bars into parquet. CLI + Python lib,
dual API.

## A. When to use / when not

**Use it for:**

- Historical 1-min OHLCV bars for Taiwan stocks (4-digit code) or TAIFEX
  futures (`MTX` / `TXF` / `TMF`) → parquet.
- Listing available contracts.

**Do NOT use it when:**

- **You have no shioaji account.** This is an *authenticated* data source —
  every call needs a valid API key + secret. There is no public/anonymous mode.
  If you only need crypto data, use a public crypto bars fetcher instead; this
  package will not help you.
- You need 5m / 15m / daily bars. `fetch_kbars` returns **1-min** bars only and
  the package builds no other timeframe: build them downstream.
- You need ticks, snapshots, order placement or live streaming subscriptions.
  Use the shioaji SDK (or `rshioaji`) directly for those.

> **Fail-loud rule:** if you do not have a 永豐金 shioaji account, this package
> is entirely inapplicable. `login()` raises `ShioajiAuthError` immediately when
> credentials are missing — it does not silently degrade.

## B. Install

```bash
pip install "shioaji-bars @ git+https://github.com/Yeimaoz/shioaji-bars.git@v0.6.0"
```

Runtime deps: `shioaji` (vendor SDK, from PyPI), `pandas`, `pyarrow`,
`python-dotenv`.

Verify the install (do **not** assert an exact version string in scripts —
prefer the package metadata):

```python
import importlib.metadata as m
print(m.version("shioaji-bars"))
```

## C. Credentials (handle securely)

You must supply your **own** shioaji API key + secret, applied for from the
official SinoPac / shioaji developer portal. Apply via the official channel:
<https://sinotrade.github.io/> (shioaji official docs). This skill deliberately
does **not** walk through the application flow and never shows a real key.

`login()` takes each credential from the first source that has it:

1. **Explicit arguments:** `login(api_key=..., secret=...)`
2. **Environment variables:**
   - `SHIOAJI_API_KEY`
   - `SHIOAJI_SECRET` (or `SHIOAJI_SECRET_KEY` — both names are accepted; the
     latter matches the shioaji docs convention)
3. **The credentials file `~/.shioaji/.env`** — same variable names. It is read
   when `login()` is called (not at import time), and only when the arguments
   and the environment leave a credential missing.

Credentials live in `~/.shioaji/.env`. Keep the directory at mode 700 and the
file at mode 600:

```bash
mkdir -p ~/.shioaji && chmod 700 ~/.shioaji
touch ~/.shioaji/.env && chmod 600 ~/.shioaji/.env
```

```
# ~/.shioaji/.env
SHIOAJI_API_KEY=<YOUR_API_KEY>
SHIOAJI_SECRET=<YOUR_SECRET>
```

Environment variables override the file.

> A project-local `.env` is not read.

**Hard rules:**

- API key / secret never go into git, issues, PRs, or logs. Always use
  placeholders (`<YOUR_API_KEY>` / `<YOUR_SECRET>`) in examples.
- Do not keep credentials in a `.env` inside a project tree; this package does
  not read one.
- Missing credentials → `ShioajiAuthError` (fail-loud, not a silent skip).

## D. ⚠️ Do NOT re-fetch during Taiwan trading hours (the #1 footgun)

Bulk re-fetch / backfill during an open Taiwan session hits the shioaji
producer-side rate limit and you get throttled or partial data. Schedule heavy
work **after the close.**

| Window (Taiwan time, `Asia/Taipei`) | Status |
|---|---|
| 08:45–13:45 (day session) | ❌ do not bulk-fetch |
| 15:00–05:00 next day (night session) | ❌ do not bulk-fetch |
| 13:45–15:00 | ✅ safe window |
| 05:00–08:45 | ✅ safe window (best: batch right after close) |

- Judge the session using `Asia/Taipei`, **not** server local time — on a
  machine that is not at UTC+8, a naive `date.today()` can be off by a day.
- A public crypto market has no such session/throttle limitation — that
  contrast is a useful reminder that this source is authenticated and
  rate-limited.
- Treat these windows as operational guidance; **follow the official SinoPac
  announcements** for the authoritative trading calendar.

> Recommendation: run any scheduled refresh as a **post-close batch job**.

## E. Fetch bars / list contracts

Log in once, do all the work, log out once (in a `finally`):

```python
from shioaji_bars import (
    login, logout, list_contracts, fetch_kbars, Mode,
    read_last_open_time, write_parquet,
)

api = login()  # reads SHIOAJI_API_KEY + SHIOAJI_SECRET from env or ~/.shioaji/.env
try:
    # List contracts (note the shioaji >=1.5 caveat below)
    contracts = list_contracts(api, kind="futures")

    # Historical 1-min bars; start / end are UTC days, both inclusive
    df = fetch_kbars(api, contract="MTX", start="2024-12-01", end="2024-12-31")
finally:
    logout(api)
```

CLI equivalents:

```bash
python -m shioaji_bars list-contracts --kind futures
python -m shioaji_bars fetch --contract MTX \
    --start 2024-12-01 --end 2024-12-31 --output ./MTX_1min.parquet --mode append
```

**list_contracts raises rather than return a partial list** — an SDK error
during enumeration propagates, and an empty category raises `RuntimeError`.
For a known code, look it up directly instead:

```python
contract = api.Contracts.Futures.MXF.get("MXFR1")
```

**Incremental append** for bars: read the last stored `open_time`, fetch from
that day, and append (`Mode.APPEND` dedups by `open_time` and writes
atomically; it takes bar frames only and raises if the file's columns differ
from the incoming frame):

```python
last = read_last_open_time(path)     # int UTC ms; None if file doesn't exist yet
df = fetch_kbars(api, "MTX", start=..., end=...)
df = df[df["open_time"] > last] if last is not None else df
write_parquet(df, path, mode=Mode.APPEND)
```

**Contract strings:** `MTX` / `TXF` / `TMF` resolve to the rolling front-month
(R1) automatically; `MXFM4`-style codes target an explicit delivery month;
4-digit codes (e.g. `2330`) are TSE stocks.

**`start` / `end` are UTC calendar days**, both inclusive (`YYYY-MM-DD` str or
`datetime.date`; a `datetime` is rejected). The frame holds exactly the bars
with `start 00:00 UTC <= open_time < (end + 1 day) 00:00 UTC`. One UTC day =
that date's day session plus the night session that opens the same afternoon
(07:00–21:00 UTC). When fetching "up to today", build the end date from
`datetime.now(timezone.utc).date()`, not `date.today()`. For intraday manual
runs, drop the still-forming bar yourself.

## F. Output schemas

Every time is the **real UTC instant**. shioaji itself serves Taiwan
wall-clock time written as an epoch; the package converts it. Bars also move
from the vendor's closing-minute label to `open_time`, the start of the
minute. Prices, volumes and rows are the vendor's, untouched. Full contract:
`docs/data-contract.md`. For Taiwan time use
`pd.to_datetime(df["open_time"], unit="ms", utc=True).dt.tz_convert("Asia/Taipei")`.

### `fetch_kbars` → DataFrame

| Column | dtype | Notes |
|---|---|---|
| `open_time` | int64 | **start** of the one-minute bar, real UTC, ms since the epoch (first futures day bar is 00:45 UTC = 08:45 Taipei; the vendor labels it 08:46); `Mode.APPEND` dedup key |
| `open` / `high` / `low` / `close` | float64 | OHLC |
| `volume` | int64 | 口數 (contracts / 張) |
| `amount` | float64 | 成交金額 (≈ volume × avg price, TWD) |

## G. Sibling package cross-reference (vs binance-bars)

`shioaji-bars` (authenticated Taiwan market) and `binance-bars` (public crypto)
are sibling OSS packages. Concept → this package's function ↔ the sibling's
function:

| Concept | shioaji-bars (this package) | binance-bars (sibling) |
|---|---|---|
| Authentication | `login()` / `logout()` | —（public REST, no API key） |
| OHLCV bars | `fetch_kbars(api, contract, *, start, end)` (1-min only, UTC days) | `fetch_klines(market, symbol, *, start, end)` (1-min only, UTC days) |
| Instrument listing | `list_contracts` | `list_symbols` |
| Write / cursor | `write_parquet` / `read_last_open_time` | `write_parquet` / `read_last_open_time` |
| Bar time col | `open_time`（int64 unix-ms, bar start） | `open_time`（int64 unix-ms, bar start） |

Also differs in operational shape: this package is authenticated (`login()`
required), session-limited (❌ no bulk fetch during a TW session, §D), and has
an `amount` (成交金額) column; the sibling is anonymous, unthrottled by session,
and has a `close_time` column instead. Both serve one-minute bars only.

The six core bar columns (`open_time`, `open`, `high`, `low`, `close`,
`volume`) share name, type and meaning across the two packages. Everything
else is intentionally independent — caller normalizes if joining across
markets.

## H. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `ShioajiAuthError` on `login()` | `SHIOAJI_API_KEY` / `SHIOAJI_SECRET` missing — set env vars or `~/.shioaji/.env` (a project-local `.env` is not read). |
| `ValueError: could not resolve contract: ...` | Bad contract string. Use `MTX`/`TXF`/`TMF`, a `MXFM4`-style code, or a 4-digit stock code. |
| `ValueError: Cannot resolve front-month ...` | The R1 rolling key wasn't in the SDK group — update shioaji, or pass an explicit delivery code (`MXFM4`). |
| `list_contracts(...)` raises | The SDK could not enumerate the category, or it is empty — use `api.Contracts.<Kind>.<Group>.get(code)` for known codes. |
| Partial / throttled bar data | Almost certainly fetched **during** a TW session — re-run in a safe window (§D). |
