# Data contract

What shioaji hands back, what this package changes, and what you can rely on
in the output. If a value is not listed under "What the package changes", it
is the vendor's value, untouched.

## Summary

| | Vendor (shioaji) | This package |
|---|---|---|
| Prices, volumes, amounts | as served | **unchanged** |
| Rows | as served | **unchanged**: no aggregation, resampling, filling or dedup. `fetch_kbars` returns the rows of the UTC days asked for |
| Bar range | Taiwan calendar dates | **UTC calendar days** |
| Timestamps | Taiwan wall clock written as an epoch, no timezone | **converted to the real UTC instant** |
| Bar label | the minute the bar **closes** in | **the minute the bar opens in** (`open_time`) |
| Column names | `Open` / `High` / `Low` / `Close` / `Volume` / `Amount` / `ts` | lower-cased; `ts` renamed to `open_time` |
| Column types | Python lists | fixed dtypes (see each table) |

The two time changes are the only changes to a value. Both are exact and
reversible: Taiwan has been a fixed UTC+8 with no daylight saving since 1980,
and bars are always one minute.

## What the vendor returns

Checked against live data for the 2026-12-21 trading day on shioaji 1.7.0,
with two index futures, a stock future, a stock, an ETF and an index option.

- **`ts` is Taiwan wall-clock time written as if it were an epoch.** It is an
  integer of nanoseconds with no timezone attached. Reading it as UTC gives a
  time that is eight hours late.
- **A bar is labelled by the minute it closes in.** The first day-session
  futures bar carries `08:46`, the first stock bar `09:01`.
- **`api.kbars(start, end)` selects Taiwan calendar dates.** One date returns
  that date's day session and its evening hours up to `23:59`.
- Bars are always one minute. No other timeframe is served.

### Which trades a bar holds

For one trading day, each instrument's trades (the vendor's `api.ticks`)
were summed per minute and compared with the vendor's bars on volume and on
open / high / low / close.

| Instrument | Bars compared | Bars equal to the trades of `[label − 1 min, label)` |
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
- **Stock after-hours fixed-price trades (`14:30`) have no bar.**

The option sample is too thin to prove more than "no counter-example".

## What the package changes

1. **The bar time becomes the real UTC instant.** The package reads the
   vendor value as Asia/Taipei and converts it to UTC.
2. **A bar is labelled by its opening minute.** `fetch_kbars` returns
   `open_time` = vendor label − 8 hours − 1 minute, as int64 milliseconds
   since the epoch. Name, type and meaning match `open_time` in the sibling
   package `binance-bars`.
3. **Column names** are lower-cased.
4. **Dtypes** are fixed as listed below.
5. **Bar range.** `fetch_kbars(start, end)` takes UTC calendar days, both
   inclusive, and returns exactly the bars with
   `start 00:00 UTC <= open_time < (end + 1 day) 00:00 UTC`. The vendor
   selects by Taiwan date, so the package requests `start` through
   `end + 1 day` and trims. A UTC day never splits a Taiwan session: it holds
   that date's day session and the night session that opens the same
   afternoon (07:00–21:00 UTC).

What it does **not** change:

- No rows are added or merged by `fetch_kbars`, and none are dropped inside
  the requested range.
- No timeframe other than one minute is built.
- Which trades a bar holds. In particular the session-close exception above
  is carried over as is; see the note under `fetch_kbars`.

`write_parquet` is a separate step and does change rows: `Mode.APPEND` merges
with the existing file, keeps the last row per `open_time` and sorts by it.
It accepts bar frames only, and raises `ValueError` if the frame has no
`open_time` or the existing file's columns differ from the incoming frame.

## Output contract

### `fetch_kbars(api, contract, *, start, end)` → `DataFrame`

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
print, read the vendor's `api.ticks`.

An empty range returns a zero-row frame with the same columns and an int64
`open_time`.

## Shared with `binance-bars`

Six bar columns have the same name, type and meaning in both packages:

| Column | Both packages |
|---|---|
| `open_time` | int64 milliseconds since the epoch, real UTC, start of the bar |
| `open` / `high` / `low` / `close` | float |
| `volume` | same name; the unit is each market's own |

Everything else is market-specific and not aligned: `amount` exists only
here, `close_time` only there.

## Reading the output

```python
import pandas as pd

# Bar opening time as a timestamp
opened = pd.to_datetime(df["open_time"], unit="ms", utc=True)

# Taiwan wall-clock time, for display or session logic
opened.dt.tz_convert("Asia/Taipei")

# The vendor's original bar label (closing minute, Taiwan wall clock, epoch ns)
(df["open_time"] + 60_000 + 8 * 3_600_000) * 1_000_000
```
