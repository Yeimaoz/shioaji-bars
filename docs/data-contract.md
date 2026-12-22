# Data contract

What shioaji hands back, what this package changes, and what you can rely on
in the output. If a value is not listed under "What the package changes", it
is the vendor's value, untouched.

## Summary

| | Vendor (shioaji) | This package |
|---|---|---|
| Prices, volumes, amounts | as served | **unchanged** |
| Rows | as served | **unchanged**: no aggregation, resampling, filling, filtering or dedup in the `fetch_*` functions |
| Timestamps | Taiwan wall clock written as an epoch, no timezone | **converted to the real UTC instant** |
| Column names | `Open` / `High` / `Low` / `Close` / `Volume` / `Amount`; tick price is `close` | lower-cased; tick `close` renamed to `price` |
| Column types | Python lists | fixed dtypes (see each table) |

The timestamp conversion is the only change to a value. It is exact and
reversible: Taiwan has been a fixed UTC+8 with no daylight saving since 1980,
so the vendor value is always the output plus eight hours.

## What the vendor returns

Checked against a live session on 2026-12-21 with a futures contract and a
stock, on shioaji 1.7.0.

- **`ts` is Taiwan wall-clock time written as if it were an epoch.** It is an
  integer of nanoseconds with no timezone attached. Reading it as UTC gives a
  time that is eight hours late. This holds for `api.kbars`, `api.ticks` and
  `api.snapshots`.
- **A bar is labelled by the minute it closes in.** The first day-session
  futures bar carries `08:46`, the first stock bar `09:01`. At the open, the
  volume of the bar labelled `08:46` equals the summed volume of the ticks
  from `08:45:00` up to, but not including, `08:46:00`; the next minute
  matches the same way. How a trade stamped exactly on a minute boundary at
  the session close is assigned was not checked.
- **`api.kbars(start, end)` selects Taiwan calendar dates.** One date returns
  that date's day session and its evening hours up to `23:59`.
- **`api.ticks(date)` selects a trading day.** For futures it starts with the
  previous session's `15:00` evening open and ends at the day-session close.
- Bars are always one minute, whatever interval is asked for.

## What the package changes

1. **`ts` becomes the real UTC instant** in `fetch_kbars`, `fetch_ticks` and
   `fetch_snapshots`. The package reads the vendor value as Asia/Taipei and
   converts it to UTC.
2. **Column names** are lower-cased, and the tick field `close` is renamed
   `price` because it is a trade print, not a bar close.
3. **Dtypes** are fixed as listed below.

What it does **not** change:

- The bar label stays the vendor's: `ts` is the **end** of the minute, not the
  start. Subtract one minute if you need the bar's opening time.
- No rows are added, dropped or merged by the `fetch_*` functions. Ticks that
  share a timestamp are all kept.
- The date arguments keep the vendor's meaning (calendar date for bars,
  trading day for ticks).

`write_parquet` is a separate step and does change rows: `Mode.APPEND` merges
with the existing file, keeps the last row per `ts`, and sorts by `ts`. Use
`Mode.OVERWRITE` for per-day tick files, where equal timestamps are legitimate.

## Output contract

### `fetch_kbars(api, contract, interval="1m", start, end)` → `DataFrame`

| Column | dtype | Meaning | Source |
|---|---|---|---|
| `ts` | `datetime64[ns, UTC]` | real UTC instant of the **end** of the one-minute bar | vendor `ts`, converted |
| `open` / `high` / `low` / `close` | float | OHLC | vendor, unchanged |
| `volume` | int | contracts (futures) or lots (stocks) | vendor, unchanged |
| `amount` | float | traded value in TWD | vendor, unchanged |

Example: the first day-session futures bar covers 08:45–08:46 Taipei and has
`ts = 00:46:00+00:00`.

### `fetch_ticks(api, contract, date)` → `DataFrame`

| Column | dtype | Meaning | Source |
|---|---|---|---|
| `ts` | `datetime64[ns, UTC]` | real UTC instant of the trade; **not unique** | vendor `ts`, converted |
| `price` | float64 | trade print price | vendor `close`, renamed |
| `volume` | int64 | trade size | vendor, unchanged |
| `bid_price` / `ask_price` | float64 | best bid / ask at print time | vendor, unchanged |
| `bid_volume` / `ask_volume` | int64 | best-bid / best-ask size | vendor, unchanged |
| `tick_type` | int8 | broker-side direction: 1 = buy, 2 = sell, 0 = undetermined | vendor, unchanged |

An empty day returns a zero-row frame with the same columns and dtypes.

### `fetch_snapshots(api, contracts)` → `list[dict]`

| Key | Type | Meaning | Source |
|---|---|---|---|
| `code` | str | contract code | vendor, unchanged |
| `close` | float | last price | vendor, unchanged |
| `volume` | int | volume | vendor, unchanged |
| `ts` | int or `None` | nanoseconds since the epoch, real UTC | vendor `ts` minus eight hours |

## Reading the output

```python
# Taiwan wall-clock time, for display or session logic
df["ts"].dt.tz_convert("Asia/Taipei")

# The vendor's original integer, if you need to compare with shioaji directly
(df["ts"].dt.tz_convert("Asia/Taipei").dt.tz_localize(None)).astype("int64")

# Bar opening time instead of closing time
df["ts"] - pd.Timedelta(minutes=1)
```

## Upgrading from 0.2.x

Versions before 0.3.0 attached a UTC label to the vendor value without
converting it, so `ts` was eight hours later than the real instant.

- **Do not append 0.3.0 output to a file written by 0.2.x.** `Mode.APPEND`
  cannot tell the two apart and would mix both meanings in one file.
- Convert an old file once, then keep appending:

```python
import pandas as pd

df = pd.read_parquet(path)
df["ts"] = df["ts"] - pd.Timedelta(hours=8)
df.to_parquet(path, index=False)
```

- Code that compensated for the old behaviour (for example by building a
  Taiwan wall-clock value and stamping it UTC) must drop that workaround.
