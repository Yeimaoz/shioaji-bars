"""List shioaji contracts (futures / options / stocks / indexs).

`list_contracts` walks `api.Contracts.<Kind>` down to the contract leaves.
Anything the SDK raises while a container is enumerated propagates, and an
empty result raises: a partial or empty list is never returned as if it were
the answer.

For single-contract lookup, use shioaji directly:
    contract = api.Contracts.Futures.MXF.get("MXFR1")
"""

from __future__ import annotations

from typing import Any, Literal

Kind = Literal["futures", "options", "stocks", "indexs"]

_KIND_TO_ATTR = {
    "futures": "Futures",
    "options": "Options",
    "stocks": "Stocks",
    "indexs": "Indexs",
}


def _is_leaf(node: Any) -> bool:
    """A contract leaf has a string `code`.

    Checking for a string matters on shioaji 1.7+: a category typed view
    answers any attribute name, `code` included, with a lazy sub-view instead
    of raising, so "has a non-callable `code`" would take the whole category
    for a single contract. A group typed view raises KeyError for a name it
    does not hold, hence the two exception types.
    """
    try:
        code = node.code
    except (AttributeError, KeyError):
        return False
    return isinstance(code, str)


def _children(node: Any) -> list[Any]:
    """Children of a container node: mapping values, else the items it yields."""
    if isinstance(node, dict):
        return list(node.values())
    if callable(getattr(type(node), "items", None)):
        return [v for _k, v in node.items()]
    if not hasattr(type(node), "__iter__"):
        raise TypeError(
            f"cannot enumerate contracts: {type(node).__name__} is neither a "
            "contract nor a container"
        )
    return list(node)


def list_contracts(api: Any, kind: Kind = "futures") -> list[dict]:
    """Walk api.Contracts.{Futures|Options|Stocks|Indexs} -> list of dicts.

    Returns dicts with: code, symbol, delivery_date.

    Raises:
        ValueError: unknown `kind`.
        RuntimeError: the category holds no contracts.
        Whatever the SDK raises while a container is enumerated.
    """
    if kind not in _KIND_TO_ATTR:
        raise ValueError(f"unknown kind: {kind!r}")
    root = getattr(api.Contracts, _KIND_TO_ATTR[kind])

    out: list[dict] = []

    def _flatten(node: Any) -> None:
        if _is_leaf(node):
            out.append({
                "code": node.code,
                "symbol": getattr(node, "symbol", None),
                "delivery_date": getattr(node, "delivery_date", None),
            })
            return
        for child in _children(node):
            _flatten(child)

    _flatten(root)

    if not out:
        raise RuntimeError(
            f"list_contracts(kind={kind!r}) found no contracts under "
            f"api.Contracts.{_KIND_TO_ATTR[kind]}"
        )
    return out
