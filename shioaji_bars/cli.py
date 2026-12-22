"""CLI for shioaji-bars: list-contracts / fetch."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path


from shioaji_bars.contracts import list_contracts
from shioaji_bars.fetcher import fetch_kbars
from shioaji_bars.parquet_io import Mode, write_parquet
from shioaji_bars.session import login, logout

logger = logging.getLogger(__name__)


def _cmd_list_contracts(args: argparse.Namespace) -> int:
    api = login()
    try:
        out = list_contracts(api, kind=args.kind)
    finally:
        logout(api)
    for c in out:
        print(f"{c['code']}\t{c['symbol']}\t{c.get('delivery_date') or '-'}")
    return 0


def _cmd_fetch(args: argparse.Namespace) -> int:
    api = login()
    try:
        df = fetch_kbars(api, contract=args.contract, start=args.start, end=args.end)
        if df.empty:
            logger.warning(
                "[fetch] fetch_kbars returned 0 rows for contract=%s %s..%s; skipping write",
                args.contract, args.start, args.end,
            )
            return 0
        write_parquet(df, Path(args.output), mode=Mode(args.mode))
    finally:
        logout(api)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="shioaji-bars")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ls = sub.add_parser("list-contracts", help="List shioaji contracts")
    p_ls.add_argument("--kind", choices=["futures", "options", "stocks", "indexs"],
                       default="futures")

    p_fetch = sub.add_parser("fetch", help="Fetch one-minute kbars -> parquet")
    p_fetch.add_argument("--contract", required=True,
                          help="MTX/TXF/TMF shortcode, MXFM4-style code, or 4-digit stock code")
    p_fetch.add_argument("--start", required=True, help="first UTC day, YYYY-MM-DD")
    p_fetch.add_argument("--end", required=True, help="last UTC day (inclusive), YYYY-MM-DD")
    p_fetch.add_argument("--output", required=True)
    p_fetch.add_argument("--mode", choices=["append", "overwrite", "skip"],
                          default="append")

    args = parser.parse_args(argv if argv is not None else sys.argv[1:])
    logging.basicConfig(level=logging.INFO,
                         format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    if args.cmd == "list-contracts":
        return _cmd_list_contracts(args)
    if args.cmd == "fetch":
        return _cmd_fetch(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
