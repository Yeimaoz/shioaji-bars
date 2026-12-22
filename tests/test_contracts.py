from unittest.mock import MagicMock
import pytest

from shioaji_bars.contracts import list_contracts


def _mock_api_with_futures():
    api = MagicMock()
    # shioaji exposes api.Contracts.Futures.MXF / MXFM4 etc as nested attrs
    mxf_apr = MagicMock(code="MXFM4", symbol="MTX",
                         delivery_date="2024-04-17")
    mxf_may = MagicMock(code="MXFK4", symbol="MTX",
                         delivery_date="2024-05-15")
    api.Contracts.Futures = {"MXF": {"MXFM4": mxf_apr, "MXFK4": mxf_may}}
    return api


def test_list_contracts_futures():
    api = _mock_api_with_futures()
    out = list_contracts(api, kind="futures")
    assert len(out) == 2
    codes = {c["code"] for c in out}
    assert codes == {"MXFM4", "MXFK4"}
    assert all(c["symbol"] == "MTX" for c in out)


def test_list_contracts_unknown_kind_raises():
    api = MagicMock()
    with pytest.raises(ValueError, match="kind"):
        list_contracts(api, kind="bogus")


def test_list_contracts_propagates_an_sdk_error_raised_mid_enumeration():
    class _FailsPartWay:
        def __iter__(self):
            yield MagicMock(code="MXFM4", symbol="MTX", delivery_date="2024-04-17")
            raise TypeError("argument 'code': 'int' object is not an instance of 'str'")

    api = MagicMock()
    api.Contracts.Futures = _FailsPartWay()

    with pytest.raises(TypeError, match="not an instance of 'str'"):
        list_contracts(api, kind="futures")


def test_list_contracts_raises_on_a_node_it_cannot_enumerate():
    api = MagicMock()
    api.Contracts.Futures = {"MXF": object()}

    with pytest.raises(TypeError, match="neither a contract nor a container"):
        list_contracts(api, kind="futures")


def test_list_contracts_raises_when_the_category_is_empty():
    api = MagicMock()
    api.Contracts.Futures = {"MXF": {}}

    with pytest.raises(RuntimeError, match="found no contracts"):
        list_contracts(api, kind="futures")
