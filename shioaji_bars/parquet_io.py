"""Parquet read/write -- same modes as binance-bars.

The APPEND dedup key is `open_time` for bar files and `ts` for everything else.
"""

from __future__ import annotations

import enum
import logging
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)


class Mode(str, enum.Enum):
    APPEND = "append"
    OVERWRITE = "overwrite"
    SKIP = "skip"


def _time_col(columns: list[str]) -> str:
    """Bars carry `open_time`; ticks carry `ts`. Anything else cannot be appended."""
    for col in ("open_time", "ts"):
        if col in columns:
            return col
    raise ValueError(f"no open_time or ts column to append by: {columns}")


def write_parquet(df: pd.DataFrame, path: Path, *, mode: Mode = Mode.APPEND) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    if df.empty:
        if mode == Mode.OVERWRITE and path.exists():
            logger.warning(
                "[parquet_io] refusing to overwrite %s with empty DataFrame "
                "(0 rows); existing file preserved",
                path,
            )
            return
        # APPEND with empty df: nothing to merge, skip unnecessary IO
        logger.warning("[parquet_io] skipping write -- incoming DataFrame is empty (0 rows)")
        return

    if mode == Mode.SKIP and path.exists():
        logger.info("[parquet_io] skip -- %s already exists", path)
        return

    if mode == Mode.APPEND and path.exists():
        existing = pd.read_parquet(path)
        # A file written by an older version has a different time column with a
        # different meaning. Merging the two would corrupt it silently.
        if list(existing.columns) != list(df.columns):
            raise ValueError(
                f"cannot append to {path}: its columns {list(existing.columns)} "
                f"differ from the incoming {list(df.columns)}. A file written by "
                "an older version must be converted first; see docs/data-contract.md"
            )
        key = _time_col(list(df.columns))
        df = pd.concat([existing, df], ignore_index=True)
        df = df.drop_duplicates(subset=[key], keep="last")
        df = df.sort_values(key).reset_index(drop=True)

    # Atomic write: stage to a sibling .tmp file, then rename. If the
    # process is killed mid-write (OOM / SIGKILL / power loss / WSL
    # restart), the original parquet remains intact and only the .tmp
    # orphan is left (next run overwrites it).
    tmp = path.with_suffix(path.suffix + ".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)
    logger.info("[parquet_io] wrote %s (%d rows, mode=%s)", path, len(df), mode.value)


def read_last_ts(path: Path) -> pd.Timestamp | None:
    path = Path(path)
    if not path.exists():
        return None
    df = pd.read_parquet(path, columns=["ts"])
    if df.empty:
        return None
    return df["ts"].max()


def read_last_open_time(path: Path) -> int | None:
    """Largest `open_time` (UTC ms) in a bar file; None if missing or empty."""
    path = Path(path)
    if not path.exists():
        return None
    df = pd.read_parquet(path, columns=["open_time"])
    if df.empty:
        return None
    return int(df["open_time"].max())
