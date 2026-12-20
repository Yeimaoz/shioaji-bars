"""Contract resolution and listing against shioaji >= 1.7 typed-view groups.

From shioaji 1.7 the groups under `api.Contracts` raise `KeyError` (not
`AttributeError`) when an unknown name is looked up as an attribute, so a
`hasattr()` probe on them raises instead of returning False.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import shioaji_bars
from shioaji_bars import fetch_snapshots, fetcher, list_contracts


class _TypedView:
    """Stand-in for a shioaji >= 1.7 contract group.

    Unknown names raise KeyError from attribute access and from item access.
    With `by_attr=False` every attribute lookup raises KeyError, so children
    are reachable by key only.
    """

    def __init__(self, children, by_attr=True):
        self._children = children
        self._by_attr = by_attr

    def __getattr__(self, name):
        if not self._by_attr:
            raise KeyError(name)
        return self._children[name]

    def __getitem__(self, key):
        return self._children[key]

    def __iter__(self):
        return iter(self._children.values())


def _leaf(code, symbol=None, delivery_date=None):
    return SimpleNamespace(code=code, symbol=symbol, delivery_date=delivery_date)


def _api(futures=None, stocks=None):
    api = MagicMock()
    api.Contracts = SimpleNamespace(Futures=futures, Stocks=stocks)
    return api


def _resolved(api, contract):
    """The contract object that `contract` resolves to, via the public API."""
    fetch_snapshots(api, contracts=[contract])
    (resolved,), _kwargs = api.snapshots.call_args
    return resolved[0]


@pytest.mark.parametrize("by_attr", [True, False], ids=["attr", "item-only"])
def test_shortcode_resolves_front_month_on_typed_view(by_attr):
    rolling = _leaf("MXFR1")
    futures = _TypedView({
        "MXF": _TypedView({"MXFR1": rolling, "MXFM4": _leaf("MXFM4")}, by_attr),
    })
    assert _resolved(_api(futures=futures), "MTX") is rolling


@pytest.mark.parametrize("by_attr", [True, False], ids=["attr", "item-only"])
def test_explicit_contract_code_resolves_on_typed_view(by_attr):
    specific = _leaf("MXFM4")
    futures = _TypedView({
        "MXF": _TypedView({"MXFR1": _leaf("MXFR1"), "MXFM4": specific}, by_attr),
    })
    assert _resolved(_api(futures=futures), "MXFM4") is specific


@pytest.mark.parametrize("by_attr", [True, False], ids=["attr", "item-only"])
def test_tse_stock_resolves_on_typed_view(by_attr):
    tse_stock = _leaf("2330")
    stocks = _TypedView({
        "TSE": _TypedView({"2330": tse_stock}, by_attr),
        "OTC": _TypedView({"2330": _leaf("2330")}, by_attr),
    })
    api = _api(futures=_TypedView({}), stocks=stocks)
    assert _resolved(api, "2330") is tse_stock


@pytest.mark.parametrize("by_attr", [True, False], ids=["attr", "item-only"])
def test_otc_stock_resolves_on_typed_view(by_attr):
    otc_stock = _leaf("6488")
    stocks = _TypedView({
        "TSE": _TypedView({"2330": _leaf("2330")}, by_attr),
        "OTC": _TypedView({"6488": otc_stock}, by_attr),
    })
    api = _api(futures=_TypedView({}), stocks=stocks)
    assert _resolved(api, "6488") is otc_stock


@pytest.mark.parametrize("symbol", ["FAKE", "MXFZ9", "9999"])
def test_unknown_symbol_raises_valueerror_on_typed_view(symbol):
    futures = _TypedView({"MXF": _TypedView({"MXFR1": _leaf("MXFR1")})})
    stocks = _TypedView({
        "TSE": _TypedView({"2330": _leaf("2330")}),
        "OTC": _TypedView({"6488": _leaf("6488")}),
    })
    api = _api(futures=futures, stocks=stocks)
    with pytest.raises(ValueError, match="could not resolve contract"):
        fetch_snapshots(api, contracts=[symbol])


def test_shortcode_without_group_raises_valueerror_on_typed_view():
    api = _api(futures=_TypedView({}), stocks=_TypedView({}))
    with pytest.raises(ValueError, match="could not resolve contract"):
        fetch_snapshots(api, contracts=["MTX"])


def test_shortcode_without_rolling_key_raises_valueerror_on_typed_view():
    futures = _TypedView({"MXF": _TypedView({"MXFM4": _leaf("MXFM4")})})
    with pytest.raises(ValueError, match="Cannot resolve front-month"):
        fetch_snapshots(_api(futures=futures), contracts=["MTX"])


def test_otc_stock_resolves_on_dict_groups():
    otc_stock = _leaf("6488")
    api = MagicMock()
    api.Contracts.Futures = None
    api.Contracts.Stocks.TSE = {"2330": _leaf("2330")}
    api.Contracts.Stocks.OTC = {"6488": otc_stock}
    assert _resolved(api, "6488") is otc_stock


def test_list_contracts_walks_typed_views_and_leaves():
    futures = _TypedView({
        "MXF": _TypedView({
            "MXFR1": _leaf("MXFR1", "MXFR1", "2024/04/17"),
            "MXFM4": _leaf("MXFM4", "MXF202404", "2024/04/17"),
        }),
        "TXF": {"TXFR1": _leaf("TXFR1", "TXFR1", "2024/04/17")},
        "loose": _leaf("TMFR1", "TMFR1", "2024/04/17"),
    })
    out = list_contracts(_api(futures=futures), kind="futures")
    assert sorted(c["code"] for c in out) == ["MXFM4", "MXFR1", "TMFR1", "TXFR1"]
    assert {"code": "MXFM4", "symbol": "MXF202404", "delivery_date": "2024/04/17"} in out


def test_fut_shortcode_map_is_public():
    assert shioaji_bars.FUT_SHORTCODE_MAP == {"MTX": "MXF", "TXF": "TXF", "TMF": "TMF"}
    assert "FUT_SHORTCODE_MAP" in shioaji_bars.__all__
    assert fetcher._FUT_SHORTCODE_MAP is shioaji_bars.FUT_SHORTCODE_MAP


class _LazyCategory:
    """Category typed view as seen on a real shioaji 1.8 session: iterable,
    and any attribute name resolves to a lazy sub-view without raising."""

    def __init__(self, groups):
        self._groups = groups

    def __iter__(self):
        return iter(self._groups)

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return object()


def test_list_contracts_does_not_take_a_lazy_category_for_one_contract():
    from types import SimpleNamespace

    from shioaji_bars import list_contracts

    leaf = lambda code: SimpleNamespace(code=code, symbol=code, delivery_date="2026/01/21")  # noqa: E731
    groups = [[leaf("MXFA7"), leaf("MXFR1")], [leaf("TXFA7")]]
    api = SimpleNamespace(Contracts=SimpleNamespace(Futures=_LazyCategory(groups)))

    assert [c["code"] for c in list_contracts(api, "futures")] == ["MXFA7", "MXFR1", "TXFA7"]
