# shioaji-bars

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Historical OHLCV bar + raw tick fetcher for shioaji (永豐金證券) SDK. CLI + Python lib dual API. Parquet output. Requires shioaji API token.

> **Usage skill:** an agent-oriented usage guide lives at
> [`skills/shioaji-bars/SKILL.md`](skills/shioaji-bars/SKILL.md) — credentials,
> the Taiwan trading-session re-fetch ban, fetch_kbars / fetch_ticks /
> fetch_snapshots / list_contracts, output schemas, and the public-crypto
> contrast.

> **Data contract:** [`docs/data-contract.md`](docs/data-contract.md) states
> what shioaji returns, what this package changes, and what the output
> guarantees. In short: prices, volumes and rows are the vendor's, untouched;
> the only values the package changes are times. Every time is converted from
> Taiwan wall-clock time to the real UTC instant, and a bar is labelled by the
> minute it opens in (`open_time`) instead of the minute it closes in.

> **Breaking change in 0.4.0:** the `fetch_kbars` time column is now
> `open_time`: int64 milliseconds, real UTC, the **start** of the bar. It was
> `ts`, a datetime marking the end of the bar. The name, type and meaning
> match the sibling `binance-bars`. Ticks and snapshots are unchanged.
> `Mode.APPEND` refuses a file whose columns differ, so an older file cannot
> be mixed by accident; see
> [Upgrading](docs/data-contract.md#upgrading).

## Install

```bash
pip install git+https://github.com/Yeimaoz/shioaji-bars.git@v0.4.0
```

## Credentials

`login()` takes each credential from the first source that has it:

1. explicit arguments: `login(api_key=..., secret=...)`
2. environment variables: `SHIOAJI_API_KEY` and `SHIOAJI_SECRET` (or
   `SHIOAJI_SECRET_KEY`)
3. the file `~/.shioaji/.env`, using the same variable names

Create the file with owner-only permissions (directory mode 700, file mode 600):

```bash
mkdir -p ~/.shioaji && chmod 700 ~/.shioaji
touch ~/.shioaji/.env && chmod 600 ~/.shioaji/.env
```

```
SHIOAJI_API_KEY=your_key_here
SHIOAJI_SECRET=your_secret_here
```

Environment variables override the file. The file is read when `login()` is
called, not when the package is imported, and only when the arguments and the
environment leave a credential missing.

> **Behaviour change in 0.2.2:** a project-local `.env` is no longer read.
> Earlier versions called `load_dotenv()` when the package was imported, which
> could pick up a `.env` from the current directory or a parent of the
> installed package. Move those credentials to `~/.shioaji/.env` or export
> them as environment variables.

## Quickstart

### CLI

```bash
# List futures contracts
python -m shioaji_bars list-contracts --kind futures

# Fetch MTX 1-min kbars (start/end are YYYY-MM-DD)
python -m shioaji_bars fetch --contract MTX --interval 1m \
    --start 2024-12-01 --end 2024-12-31 \
    --output ./MTX_1min.parquet --mode append

# Fetch one trading day of raw ticks (per-day file; OVERWRITE)
# WARNING: heavy on the daily quota — one day at a time, resume; run after the close.
python -m shioaji_bars fetch-ticks --contract TXF --date 2026-06-13 \
    --output ./TXF/2026-06-13.parquet

# Current snapshots
python -m shioaji_bars snapshots --contracts MTX,TXF,TMF
```

### Python lib

```python
from shioaji_bars import login, logout, list_contracts, fetch_kbars, fetch_ticks, fetch_snapshots

api = login()  # reads SHIOAJI_API_KEY + SHIOAJI_SECRET from env or ~/.shioaji/.env
try:
    contracts = list_contracts(api, kind="futures")
    df = fetch_kbars(api, contract="MTX", interval="1m",
                     start="2024-12-01", end="2024-12-31")
    ticks = fetch_ticks(api, contract="TXF", date="2026-06-13")  # one day, raw
    snap = fetch_snapshots(api, contracts=["MTX", "TXF"])
finally:
    logout(api)
```

## Capability matrix

| Subcommand | Lib method | Needs | Notes |
|---|---|---|---|
| `list-contracts` | `list_contracts` | token | shioaji ≥1.5 may return `[]` — see Known limitations |
| `fetch` | `fetch_kbars` | token + market-data scope | counts toward daily quota |
| `fetch-ticks` | `fetch_ticks` | token + market-data scope | **heavy** on daily quota; one day per call; raw, not aggregated; run after the close |
| `snapshots` | `fetch_snapshots` | token + market-data scope | live polling, not subscribe |

## Known limitations

**shioaji ≥1.5 contract iteration**: the SDK's `ContractCategory` /
`ContractGroup` containers in 1.5+ may raise Pydantic validation errors
mid-iteration (server occasionally returns `code: int` where schema
expects `str`). `list_contracts` is defensive — it returns `[]` (with
warning) rather than emitting `{code: None}` placeholder entries. For
known contract codes use direct SDK access instead:

```python
contract = api.Contracts.Futures.MXF.get("MXFR1")
df = fetch_kbars(api, contract="MTX", start="2024-12-01", end="2024-12-31")
```

`fetch_kbars` resolves shortcodes (MTX/TXF/TMF) via the rolling key
(`MXFR1` etc.) which works on all SDK versions.

**list-contracts exit code**: `list-contracts` returns exit code 0 even when
the result is empty (e.g. because shioaji 1.5+ iteration fails). This is a
known limitation; shell scripts that require a non-zero exit on empty results
must check the output explicitly (e.g. count lines). Changing the exit code
would be a breaking change for scripts that currently rely on exit 0.

**indexs kind spelling**: `Kind = Literal[..., 'indexs']` mirrors the
shioaji SDK's own `api.Contracts.Indexs` attribute name (which itself is a
known SDK typo). Using `kind='indices'` will raise `ValueError`.

## Contract string resolution

The `--contract` flag (and `contract=` lib arg) accepts:

| Input | Maps to |
|---|---|
| `MTX` | front-month MXF futures (e.g. MXFM4) |
| `TXF` | front-month TXF futures |
| `TMF` | front-month TMF futures |
| `MXFM4` | exact MXF April 2024 delivery |
| `2330` | TSMC stock (4-digit code; TSE first, then OTC) |

The shortcode table is exported as `shioaji_bars.FUT_SHORTCODE_MAP`.
Resolution works on both the dict-like contract groups of older shioaji
releases and the typed views of shioaji 1.7 and later.

## DataFrame schemas

The full contract, including what the vendor returns and what this package
changes, is in [`docs/data-contract.md`](docs/data-contract.md). Every time
below is the real UTC instant; the vendor serves Taiwan wall-clock time.

### fetch_kbars

| Column | dtype | Notes |
|---|---|---|
| `open_time` | int64 (ms) | **start** of the one-minute bar, real UTC, milliseconds since the epoch. The vendor labels the bar's end in Taiwan time; the package subtracts eight hours and one minute |
| `open` / `high` / `low` / `close` | float | OHLC |
| `volume` | int | 口數（contracts / 張）|
| `amount` | float | 成交金額 (volume × avg_price, in TWD) |

shioaji `api.kbars` always returns 1-min bars regardless of `interval` arg. Resample downstream for 5m/15m/etc.

A bar holds the trades of `[open_time, open_time + 1 minute)`. The last bar of
a session also holds the trades stamped at the closing instant, and stock
after-hours fixed-price trades (14:30 Taipei) appear in ticks but not in bars.
Details in [`docs/data-contract.md`](docs/data-contract.md).

### fetch_ticks (8-column DataFrame, one trading day)

| Column | dtype | Notes |
|---|---|---|
| `ts` | datetime (UTC) | trade timestamp, real UTC instant; **not unique** (same-ts trades preserved) |
| `price` | float | trade print price (shioaji's native field name is `close`) |
| `volume` | int | trade size |
| `bid_price` / `ask_price` | float | best bid / ask at print time |
| `bid_volume` / `ask_volume` | int | best-bid / best-ask size |
| `tick_type` | int8 | broker-side direction: 1=外盤/buy, 2=內盤/sell, 0=undetermined |

`fetch_ticks` stores **raw** ticks verbatim — no aggregation (no aggTrades-style
merge; the exchange-side aggregate id cannot be reconstructed client-side). One
day per call; loop + resume for multi-day backfills. `tick_type` is a
**broker-side** direction code and is **not** equivalent to a crypto exchange's
`is_buyer_maker` taker-side flag — do not mix across markets. Per-day files use
`Mode.OVERWRITE` so legitimate same-`ts` trades are not lost to `APPEND`'s by-`ts`
dedup. Empty day → typed zero-row frame.

### fetch_snapshots (returns `list[dict]`, NOT DataFrame)

```python
[{"code": "MXFR1", "close": 18000.0, "volume": 12345, "ts": 1704067260_000_000_000}, ...]
```

`ts` here is a nanosecond-precision int, real UTC (the vendor value minus eight hours). Convert via `pd.to_datetime(ts, unit="ns", utc=True)` if needed.

## Schema diff vs `binance-bars`

The six core bar columns are aligned with the sibling lib `binance-bars`: `open_time` (int64 ms, real UTC, bar start), `open`, `high`, `low`, `close`, `volume`. `volume` keeps each market's own unit. Everything else is market-specific: this lib adds `amount` (成交金額), the sibling adds `close_time`. Ticks and snapshots are not aligned — caller normalizes if joining those across markets.

## Error handling

| Condition | Exception |
|---|---|
| `SHIOAJI_API_KEY` / `SHIOAJI_SECRET` missing from args, env and `~/.shioaji/.env` | `ShioajiAuthError` (raised by `login()` immediately) |
| API quota exceeded mid-fetch | shioaji's native error propagates to caller (no auto-retry) |

## Token capability test

Run the live test suite to discover what your token supports:

```bash
export SHIOAJI_API_KEY=...
export SHIOAJI_SECRET=...
pytest -m live -v
```

PASS = your token can do that capability. FAIL on `test_fetch_kbar_2330_recent` (for example) means your token lacks individual-stock market-data scope.

## Testing

```bash
pip install -e .[dev]
pytest -v          # unit tests only (mock shioaji); ~15 tests
pytest -m live -v  # real shioaji (requires env vars)
```

## License

MIT
