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
    normalize_target_weights,
    run_static_allocation_backtest,
)
from core.exceptions import DataValidationError
from tests_support.panel_native_fixtures import make_quote_store


pytestmark = pytest.mark.unit


def _price_frame(stock_code: str, dates: list[str], opens: list[float], closes: list[float]) -> pd.DataFrame:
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


def test_static_allocation_rebalances_month_start_to_target_weights() -> None:
    frames = {
        "AAA.SH": _price_frame(
            "AAA.SH",
            ["2024-01-02", "2024-01-03", "2024-02-01", "2024-02-02"],
            [10.0, 10.0, 20.0, 20.0],
            [10.0, 10.0, 20.0, 20.0],
        ),
        "BBB.SH": _price_frame(
            "BBB.SH",
            ["2024-01-02", "2024-01-03", "2024-02-01", "2024-02-02"],
            [10.0, 10.0, 10.0, 10.0],
            [10.0, 10.0, 10.0, 10.0],
        ),
    }

    result = run_static_allocation_backtest(
        make_quote_store(frames),
        StaticAllocationConfig(
            target_weights={"AAA.SH": 0.5, "BBB.SH": 0.5},
            initial_capital=10_000.0,
            lot_size=1,
            cost=StaticAllocationCostConfig(enable=False),
        ),
    )

    positions = result.positions_df.set_index("stock_code")
    assert int(positions.at["AAA.SH", "qty"]) == 375
    assert int(positions.at["BBB.SH", "qty"]) == 750

    fills = result.fills_df
    assert len(fills.loc[fills["trade_date"] == "2024-01-02"]) == 2
    assert len(fills.loc[fills["trade_date"] == "2024-02-01"]) == 2
    assert set(fills.loc[fills["trade_date"] == "2024-02-01", "side"]) == {"buy", "sell"}


def test_static_allocation_applies_double_side_commission_cost() -> None:
    frames = {
        "AAA.SH": _price_frame(
            "AAA.SH",
            ["2024-01-02", "2024-01-03"],
            [10.0, 10.0],
            [10.0, 10.0],
        )
    }

    result = run_static_allocation_backtest(
        make_quote_store(frames),
        StaticAllocationConfig(
            target_weights={"AAA.SH": 1.0},
            initial_capital=10_000.0,
            lot_size=1,
            cost=StaticAllocationCostConfig(
                enable=True,
                commission_rate=0.0003,
                min_commission=0.0,
                stamp_duty_rate=0.0,
            ),
        ),
    )

    assert not result.fills_df.empty
    assert float(result.fills_df["commission"].sum()) > 0
    assert float(result.merged_df["sum_net_value"].iloc[-1]) < 1.0


def test_static_allocation_requires_weights_sum_to_one_by_default() -> None:
    with pytest.raises(DataValidationError):
        normalize_target_weights({"AAA.SH": 0.5, "BBB.SH": 0.4})

    normalized = normalize_target_weights({"AAA.SH": 0.5, "BBB.SH": 0.4}, normalize=True)
    assert abs(sum(normalized.values()) - 1.0) < 1e-12


def test_static_allocation_custom_rebalance_dates_roll_to_next_trade_day() -> None:
    frames = {
        "AAA.SH": _price_frame(
            "AAA.SH",
            ["2024-01-02", "2024-01-03", "2024-02-01"],
            [10.0, 10.0, 10.0],
            [10.0, 10.0, 10.0],
        ),
    }

    result = run_static_allocation_backtest(
        make_quote_store(frames),
        StaticAllocationConfig(
            target_weights={"AAA.SH": 1.0},
            initial_capital=10_000.0,
            lot_size=1,
            rebalance_frequency="custom",
            rebalance_dates=("2024-01-01", "2024-01-03"),
            cost=StaticAllocationCostConfig(enable=False),
        ),
    )

    rebalanced_dates = (
        result.merged_df.loc[result.merged_df["rebalance"], "trade_date"]
        .dt.strftime("%Y-%m-%d")
        .tolist()
    )
    assert rebalanced_dates == ["2024-01-02", "2024-01-03"]


def test_static_allocation_supports_effective_dated_target_weight_schedule() -> None:
    frames = {
        "AAA.SH": _price_frame(
            "AAA.SH",
            ["2024-01-02", "2024-01-03", "2024-02-01", "2024-02-02"],
            [10.0, 10.0, 10.0, 10.0],
            [10.0, 10.0, 10.0, 10.0],
        ),
        "BBB.SH": _price_frame(
            "BBB.SH",
            ["2024-02-01", "2024-02-02"],
            [10.0, 10.0],
            [10.0, 10.0],
        ),
    }

    result = run_static_allocation_backtest(
        make_quote_store(frames),
        StaticAllocationConfig(
            target_weights={"AAA.SH": 1.0},
            target_weight_schedule={
                "2024-02-01": {"AAA.SH": 0.5, "BBB.SH": 0.5},
            },
            initial_capital=10_000.0,
            lot_size=1,
            cost=StaticAllocationCostConfig(enable=False),
        ),
    )

    first_day = result.merged_df.loc[result.merged_df["trade_date"].eq(pd.Timestamp("2024-01-02"))].iloc[0]
    switch_day = result.merged_df.loc[result.merged_df["trade_date"].eq(pd.Timestamp("2024-02-01"))].iloc[0]

    assert int(first_day["qty_AAA.SH"]) == 1000
    assert int(first_day["qty_BBB.SH"]) == 0
    assert int(switch_day["qty_AAA.SH"]) == 500
    assert int(switch_day["qty_BBB.SH"]) == 500
    assert set(result.fills_df.loc[result.fills_df["trade_date"] == "2024-02-01", "side"]) == {"buy", "sell"}
