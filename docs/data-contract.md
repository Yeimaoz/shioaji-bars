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
| Bar label | the minute the bar **closes** in | **the minute the bar opens in** (`open_time`) |
| Column names | `Open` / `High` / `Low` / `Close` / `Volume` / `Amount`; tick price is `close` | lower-cased; tick `close` renamed to `price`; bar `ts` renamed to `open_time` |
| Column types | Python lists | fixed dtypes (see each table) |

The two time changes are the only changes to a value. Both are exact and
reversible: Taiwan has been a fixed UTC+8 with no daylight saving since 1980,
and bars are always one minute.

## What the vendor returns

Checked against live data for the 2026-12-21 trading day on shioaji 1.7.0,
with two index futures, a stock future, a stock, an ETF and an index option.

- **`ts` is Taiwan wall-clock time written as if it were an epoch.** It is an
  integer of nanoseconds with no timezone attached. Reading it as UTC gives a
  time that is eight hours late. This holds for `api.kbars`, `api.ticks` and
  `api.snapshots`.
- **A bar is labelled by the minute it closes in.** The first day-session
  futures bar carries `08:46`, the first stock bar `09:01`.
- **`api.kbars(start, end)` selects Taiwan calendar dates.** One date returns
  that date's day session and its evening hours up to `23:59`.
- **`api.ticks(date)` selects a trading day.** For futures it starts with the
  previous session's `15:00` evening open and ends at the day-session close.
- Bars are always one minute, whatever interval is asked for.
- Tick timestamps carry milliseconds for futures and microseconds for stocks.

### How bars map to ticks

For one trading day, each instrument's ticks were summed per minute and
compared with the vendor's bars on volume and on open / high / low / close.

| Instrument | Bars compared | Bars equal to ticks of `[label − 1 min, label)` |
|---|---|---|
| Index future (small) | 1140 | 1139 |
| Index future (large) | 1138 | 1138 |
| Stock future | 714 | 714 |
| Stock | 266 | 265 |
| ETF | 264 | 263 |
| Index option (thinly traded) | 2 | 2 |

Reading the same bars as labelled by their opening minute matched almost
none of them. So:

- **Within a session, the bar labelled `T` holds the trades of
  `[T − 1 min, T)`.** A trade stamped exactly on a minute boundary belongs to
  the next bar.
- **The session's last bar is the exception.** Trades stamped at the closing
  instant are folded into the last bar; no further bar is opened for them.
  - Futures: trades stamped a few milliseconds after `13:45:00` are in the
    bar labelled `13:45`. This is the one bar that did not match above.
  - Stocks and ETFs: the closing auction prints at `13:30:00` and is its own
    bar labelled `13:30`. There are no bars for `13:26`–`13:29`, when the
    closing call auction runs without trades. This is the one bar that did
    not match above.
- **Stock after-hours fixed-price trades (`14:30`) are in ticks but not in
  bars.**

The option sample is too thin to prove more than "no counter-example".

## What the package changes

1. **Every time becomes the real UTC instant** in `fetch_kbars`,
   `fetch_ticks` and `fetch_snapshots`. The package reads the vendor value as
   Asia/Taipei and converts it to UTC.
2. **A bar is labelled by its opening minute.** `fetch_kbars` returns
   `open_time` = vendor label − 8 hours − 1 minute, as int64 milliseconds
   since the epoch. Name, type and meaning match `open_time` in the sibling
   package `binance-bars`.
3. **Column names** are lower-cased, and the tick field `close` is renamed
   `price` because it is a trade print, not a bar close.
4. **Dtypes** are fixed as listed below.

What it does **not** change:

- No rows are added, dropped or merged by the `fetch_*` functions. Ticks that
  share a timestamp are all kept.
- The date arguments keep the vendor's meaning (calendar date for bars,
  trading day for ticks).
- Which trades a bar holds. In particular the session-close exception above
  is carried over as is; see the note under `fetch_kbars`.

`write_parquet` is a separate step and does change rows: `Mode.APPEND` merges
with the existing file, keeps the last row per time key and sorts by it. The
key is `open_time` for bar files and `ts` otherwise. It raises `ValueError`
if the existing file's columns differ from the incoming frame. Use
`Mode.OVERWRITE` for per-day tick files, where equal timestamps are
legitimate.

## Output contract

### `fetch_kbars(api, contract, interval="1m", start, end)` → `DataFrame`

| Column | dtype | Meaning | Source |
|---|---|---|---|
| `open_time` | int64 | **start** of the one-minute bar: milliseconds since the epoch, real UTC | vendor `ts` − 8 hours − 1 minute |
| `open` / `high` / `low` / `close` | float | OHLC | vendor, unchanged |
| `volume` | int | contracts (futures) or lots (stocks) | vendor, unchanged |
| `amount` | float | traded value in TWD | vendor, unchanged |

A bar holds the trades of `[open_time, open_time + 1 minute)`.

Example: the first day-session futures bar holds 08:45–08:46 Taipei. The
vendor labels it `08:46`; its `open_time` is `00:45:00` UTC.

**Session-close note.** The last bar of a session also holds the trades
stamped at the closing instant, which is the end of its interval, not inside
it:

| | Vendor label (Taipei) | `open_time` (Taipei) | Holds |
|---|---|---|---|
| Futures day session | `13:45` | `13:44` | `[13:44, 13:45)` plus trades stamped at `13:45:00` |
| Stocks and ETFs | `13:30` | `13:29` | the closing auction print at `13:30:00` |

Nothing is known earlier than it happened: the closing print is still only
available once the bar is complete. If you need the exact time of a closing
print, use `fetch_ticks`.

An empty range returns a zero-row frame with the same columns and an int64
`open_time`.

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

## Shared with `binance-bars`

Six bar columns have the same name, type and meaning in both packages:

| Column | Both packages |
|---|---|
| `open_time` | int64 milliseconds since the epoch, real UTC, start of the bar |
| `open` / `high` / `low` / `close` | float |
| `volume` | same name; the unit is each market's own |

Everything else is market-specific and not aligned: `amount` exists only
here, `close_time` only there, and ticks and snapshots have their own
columns in each package.

## Reading the output

```python
import pandas as pd

# Bar opening time as a timestamp
opened = pd.to_datetime(df["open_time"], unit="ms", utc=True)

# Taiwan wall-clock time, for display or session logic
opened.dt.tz_convert("Asia/Taipei")

# The vendor's original bar label (closing minute, Taiwan wall clock, epoch ns)
(df["open_time"] + 60_000 + 8 * 3_600_000) * 1_000_000

# Ticks: Taiwan wall-clock time
ticks["ts"].dt.tz_convert("Asia/Taipei")
```

## Upgrading

Bar files only. Tick files and snapshots are unaffected by 0.4.0.

| Written by | Bar time column | Meaning |
|---|---|---|
| 0.2.x and earlier | `ts`, `datetime64[ns, UTC]` | bar **end**, and eight hours **late** (Taiwan wall clock labelled UTC) |
| 0.3.0 | `ts`, `datetime64[ns, UTC]` | bar **end**, real UTC |
| 0.4.0 | `open_time`, int64 ms | bar **start**, real UTC |

`Mode.APPEND` refuses to append 0.4.0 bars to an older bar file, because the
columns differ. Convert the old file once, then keep appending:

```python
import pandas as pd

df = pd.read_parquet(path)
shift = pd.Timedelta(minutes=1)            # file written by 0.3.0
# shift = pd.Timedelta(hours=8, minutes=1) # file written by 0.2.x or earlier
start = df.pop("ts") - shift
df.insert(0, "open_time", start.dt.as_unit("ms").astype("int64"))
df.to_parquet(path, index=False)
```

0.2.x and 0.3.0 files look the same, so the check cannot tell them apart.
Know which version wrote a file before converting it: the first day-session
futures bar is `08:46` in a 0.2.x file and `00:46` in a 0.3.0 file.

Code that compensated for the old behaviour (for example by building a
Taiwan wall-clock value and stamping it UTC, or by subtracting a minute to
get the bar start) must drop that workaround.
