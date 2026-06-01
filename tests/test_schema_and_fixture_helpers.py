from __future__ import annotations

import pytest

from core.dataframe_schema import assert_price_frame_contract, assert_signal_frame_contract
from core.exceptions import DataValidationError
from tests_support.local_data import build_standard_price_frame


pytestmark = pytest.mark.unit


def test_build_standard_price_frame_satisfies_price_contract() -> None:
    frame = build_standard_price_frame(stock_code="AAA.SZ", periods=3)

    assert_price_frame_contract(frame, source="unit_price_frame")
    assert frame["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ", "AAA.SZ"]


def test_signal_contract_rejects_invalid_direction() -> None:
    frame = build_standard_price_frame(stock_code="AAA.SZ", periods=1).loc[:, ["trade_date", "stock_code"]].copy()
    frame["direction"] = "enter"

    with pytest.raises(DataValidationError, match="direction invalid"):
        assert_signal_frame_contract(frame, source="unit_signal_frame")
