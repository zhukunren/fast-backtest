from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.static_allocation import (
    StaticAllocationConfig,
    StaticAllocationCostConfig,
    run_static_allocation_backtest,
)
from core.exceptions import DataValidationError
from tests_support.panel_native_fixtures import make_quote_store


pytestmark = pytest.mark.unit


def _price_frame(
    stock_code: str,
    dates: list[str],
    opens: list[float],
    closes: list[float],
) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(dates),
            "stock_code": [stock_code] * len(dates),
            "open": opens,
            "high": [max(o, c) for o, c in zip(opens, closes)],
            "low": [min(o, c) for o, c in zip(opens, closes)],
            "close": closes,
            "volume": [1_000_000] * len(dates),
        }
    )


def test_static_allocation_reallocates_open_sale_proceeds_to_close_buy() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    quotes = make_quote_store(
        {
            "AAA.SH": _price_frame("AAA.SH", dates, [10.0, 20.0], [10.0, 20.0]),
            "BBB.SH": _price_frame("BBB.SH", dates, [10.0, 10.0], [10.0, 10.0]),
        }
    )

    result = run_static_allocation_backtest(
        quotes,
        StaticAllocationConfig(
            target_weights={"AAA.SH": 1.0},
            target_weight_schedule={"2024-01-03": {"BBB.SH": 1.0}},
            trade_days=pd.DatetimeIndex(dates),
            initial_capital=10_000.0,
            lot_size=1,
            rebalance_frequency="daily",
            buy_price_col="close",
            sell_price_col="open",
            cost=StaticAllocationCostConfig(enable=False),
        ),
    )

    switch_fills = result.fills_df.loc[
        result.fills_df["trade_date"].eq("2024-01-03")
    ].reset_index(drop=True)
    switch_row = result.merged_df.iloc[-1]

    assert switch_fills[["side", "stock_code", "qty"]].to_dict("records") == [
        {"side": "sell", "stock_code": "AAA.SH", "qty": 1_000},
        {"side": "buy", "stock_code": "BBB.SH", "qty": 2_000},
    ]
    assert int(switch_row["qty_AAA.SH"]) == 0
    assert int(switch_row["qty_BBB.SH"]) == 2_000
    assert float(switch_row["cash"]) == pytest.approx(0.0)


def test_static_allocation_cash_buffer_is_one_portfolio_reserve() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    quotes = make_quote_store(
        {
            "AAA.SH": _price_frame("AAA.SH", dates, [10.0, 10.0], [10.0, 10.0]),
            "BBB.SH": _price_frame("BBB.SH", dates, [10.0, 10.0], [10.0, 10.0]),
        }
    )

    result = run_static_allocation_backtest(
        quotes,
        StaticAllocationConfig(
            target_weights={"AAA.SH": 0.5, "BBB.SH": 0.5},
            trade_days=pd.DatetimeIndex(dates),
            initial_capital=100_000.0,
            lot_size=100,
            cash_buffer_pct=0.10,
            rebalance_frequency="daily",
            cost=StaticAllocationCostConfig(enable=False),
        ),
    )

    first, second = result.merged_df.iloc[0], result.merged_df.iloc[1]
    assert int(first["qty_AAA.SH"]) == 4_500
    assert int(first["qty_BBB.SH"]) == 4_500
    assert float(first["cash"]) == pytest.approx(10_000.0)
    assert int(second["qty_AAA.SH"]) == 4_500
    assert int(second["qty_BBB.SH"]) == 4_500
    assert float(second["cash"]) == pytest.approx(10_000.0)


def test_static_allocation_close_execution_freezes_target_quantity_at_open() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    quotes = make_quote_store(
        {
            "AAA.SH": _price_frame("AAA.SH", dates, [10.0, 10.0], [10.0, 100.0]),
            "BBB.SH": _price_frame("BBB.SH", dates, [10.0, 10.0], [10.0, 10.0]),
        }
    )

    result = run_static_allocation_backtest(
        quotes,
        StaticAllocationConfig(
            target_weights={"AAA.SH": 1.0},
            target_weight_schedule={"2024-01-03": {"BBB.SH": 1.0}},
            trade_days=pd.DatetimeIndex(dates),
            initial_capital=10_000.0,
            lot_size=1,
            rebalance_frequency="daily",
            buy_price_col="close",
            sell_price_col="close",
            cost=StaticAllocationCostConfig(enable=False),
        ),
    )

    switch_row = result.merged_df.iloc[-1]

    assert int(switch_row["qty_AAA.SH"]) == 0
    assert int(switch_row["qty_BBB.SH"]) == 1_000
    assert float(switch_row["cash"]) == pytest.approx(90_000.0)


def test_static_allocation_does_not_use_close_sale_cash_for_open_buy() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    quotes = make_quote_store(
        {
            "AAA.SH": _price_frame("AAA.SH", dates, [10.0, 10.0], [10.0, 20.0]),
            "BBB.SH": _price_frame("BBB.SH", dates, [10.0, 10.0], [10.0, 10.0]),
        }
    )

    result = run_static_allocation_backtest(
        quotes,
        StaticAllocationConfig(
            target_weights={"AAA.SH": 1.0},
            target_weight_schedule={"2024-01-03": {"BBB.SH": 1.0}},
            trade_days=pd.DatetimeIndex(dates),
            initial_capital=10_000.0,
            lot_size=1,
            rebalance_frequency="daily",
            buy_price_col="open",
            sell_price_col="close",
            cost=StaticAllocationCostConfig(enable=False),
        ),
    )

    switch_fills = result.fills_df.loc[
        result.fills_df["trade_date"].eq("2024-01-03")
    ]
    switch_row = result.merged_df.iloc[-1]

    assert switch_fills[["side", "stock_code", "qty"]].to_dict("records") == [
        {"side": "sell", "stock_code": "AAA.SH", "qty": 1_000},
    ]
    assert int(switch_row["qty_AAA.SH"]) == 0
    assert int(switch_row["qty_BBB.SH"]) == 0
    assert float(switch_row["cash"]) == pytest.approx(20_000.0)


def test_static_allocation_rejects_high_execution_price_columns() -> None:
    dates = ["2024-01-02", "2024-01-03"]
    quotes = make_quote_store(
        {
            "AAA.SH": _price_frame("AAA.SH", dates, [10.0, 10.0], [10.0, 100.0]),
            "BBB.SH": _price_frame("BBB.SH", dates, [10.0, 10.0], [10.0, 10.0]),
        }
    )

    with pytest.raises(DataValidationError, match="buy_price_col must be open or close"):
        run_static_allocation_backtest(
            quotes,
            StaticAllocationConfig(
                target_weights={"AAA.SH": 1.0},
                target_weight_schedule={"2024-01-03": {"BBB.SH": 1.0}},
                trade_days=pd.DatetimeIndex(dates),
                initial_capital=10_000.0,
                lot_size=1,
                rebalance_frequency="daily",
                buy_price_col="high",
                sell_price_col="high",
                cost=StaticAllocationCostConfig(enable=False),
            ),
        )
