from __future__ import annotations

import pandas as pd
import pytest

from backtest.evaluation.assess import build_assess_trades_from_broker_fills
from core.exceptions import DataValidationError

pytestmark = pytest.mark.integration


def test_assess_broker_trade_returns_include_fill_costs():
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["000001.SZ", "000001.SZ"],
            "side": ["buy", "sell"],
            "qty": [100, 100],
            "price": [10.0, 11.0],
            "commission": [10.0, 11.0],
            "stamp_tax": [0.0, 0.0],
            "total_cost": [10.0, 11.0],
            "cash_delta": [-1010.0, 1089.0],
        }
    )

    out = build_assess_trades_from_broker_fills(fills_df)

    assert isinstance(out, pd.DataFrame)
    assert len(out) == 1
    assert abs(float(out.loc[0, "盈亏"]) - ((1089.0 / 1010.0) - 1.0)) < 1e-12
    assert not bool(out.loc[0, "window_end_mark"])


def test_assess_broker_trade_reconstruction_merges_explicit_risk_fills():
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2", "order_3"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-05", "2024-01-06"]),
            "stock_code": ["000001.SZ", "000001.SZ", "000001.SZ"],
            "side": ["buy", "buy", "sell"],
            "qty": [100, 100, 100],
            "price": [10.0, 8.0, 9.0],
            "cash_delta": [-1000.0, -800.0, 900.0],
        }
    )
    risk_fills_df = pd.DataFrame(
        {
            "order_id": ["risk_1"],
            "trade_date": pd.to_datetime(["2024-01-03"]),
            "stock_code": ["000001.SZ"],
            "side": ["sell"],
            "qty": [100],
            "price": [7.0],
            "cash_delta": [700.0],
            "source": ["risk"],
        }
    )

    out = build_assess_trades_from_broker_fills(fills_df, risk_fills_df=risk_fills_df)

    assert isinstance(out, pd.DataFrame)
    assert len(out) == 2
    assert out["买入日"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-02", "2024-01-05"]
    assert out["卖出日"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-03", "2024-01-06"]
    assert abs(float(out.loc[0, "盈亏"]) + 0.3) < 1e-12
    assert abs(float(out.loc[1, "盈亏"]) - 0.125) < 1e-12


def test_assess_open_lot_uses_explicit_terminal_mark_for_the_final_trade_segment():
    fills_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["000001.SZ"],
            "side": ["buy"],
            "qty": [100],
            "price": [10.0],
            "cash_delta": [-1000.0],
        }
    )

    out = build_assess_trades_from_broker_fills(
        fills_df, terminal_marks={"000001.SZ": (pd.Timestamp("2024-01-03"), 12.0)}, require_terminal_marks=True
    )

    assert out["卖出日"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-03"]
    assert float(out.loc[0, "盈亏"]) == pytest.approx(0.2)
    assert bool(out.loc[0, "window_end_mark"])


def test_assess_open_lot_requires_terminal_mark_when_requested():
    fills_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["000001.SZ"],
            "side": ["buy"],
            "qty": [100],
            "price": [10.0],
            "cash_delta": [-1000.0],
        }
    )

    with pytest.raises(DataValidationError, match="requires a terminal mark"):
        build_assess_trades_from_broker_fills(fills_df, require_terminal_marks=True)
