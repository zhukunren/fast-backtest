from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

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


def _trade_constraints(
    *,
    enable_no_trade_day: bool = True,
    enable_limit: bool = False,
    enable_volume_limit: bool = False,
    max_participation_rate: float = 0.05,
) -> SimpleNamespace:
    return SimpleNamespace(
        enable_no_trade_day=enable_no_trade_day,
        enable_limit=enable_limit,
        limit_up_pct=0.098,
        limit_down_pct=0.098,
        enable_volume_limit=enable_volume_limit,
        max_participation_rate=max_participation_rate,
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
            trade_days=pd.DatetimeIndex(
                ["2024-01-02", "2024-01-03", "2024-02-01", "2024-02-02"]
            ),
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
            trade_days=pd.DatetimeIndex(["2024-01-02", "2024-01-03"]),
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
            trade_days=pd.DatetimeIndex(["2024-01-02", "2024-01-03", "2024-02-01"]),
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
            trade_days=pd.DatetimeIndex(
                ["2024-01-02", "2024-01-03", "2024-02-01", "2024-02-02"]
            ),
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


@pytest.mark.parametrize(
    ("trade_days", "start_date", "end_date", "message"),
    [
        (None, None, None, "explicitly supplied"),
        (["2024-01-03", "2024-01-02"], None, None, "sorted"),
        (["2024-01-02", "2024-01-02"], None, None, "duplicate"),
        ([], None, None, "non-empty"),
        (["2024-01-01"], "2024-01-02", "2024-01-03", "outside the requested window"),
    ],
)
def test_static_allocation_validates_explicit_trade_day_axis(
    trade_days,
    start_date,
    end_date,
    message: str,
) -> None:
    quotes = make_quote_store(
        {
            "AAA.SH": _price_frame(
                "AAA.SH",
                ["2024-01-02", "2024-01-03"],
                [10.0, 10.0],
                [10.0, 10.0],
            )
        }
    )

    with pytest.raises(DataValidationError, match=message):
        run_static_allocation_backtest(
            quotes,
            StaticAllocationConfig(
                target_weights={"AAA.SH": 1.0},
                trade_days=trade_days,
                start_date=start_date,
                end_date=end_date,
                initial_capital=10_000.0,
                lot_size=1,
                cost=StaticAllocationCostConfig(enable=False),
            ),
        )


def test_static_allocation_keeps_official_rebalance_axis_when_quotes_are_missing() -> None:
    official_trade_days = pd.DatetimeIndex(
        ["2024-01-02", "2024-01-03", "2024-02-01", "2024-02-02"]
    )
    quotes = make_quote_store(
        {
            "AAA.SH": _price_frame(
                "AAA.SH",
                ["2024-01-02", "2024-02-01", "2024-02-02"],
                [10.0, 10.0, 10.0],
                [10.0, 10.0, 10.0],
            ),
            "BBB.SH": _price_frame(
                "BBB.SH",
                ["2024-01-02", "2024-02-02"],
                [10.0, 10.0],
                [10.0, 10.0],
            ),
        }
    )

    result = run_static_allocation_backtest(
        quotes,
        StaticAllocationConfig(
            target_weights={"AAA.SH": 1.0},
            target_weight_schedule={"2024-02-01": {"BBB.SH": 1.0}},
            trade_days=official_trade_days,
            initial_capital=10_000.0,
            lot_size=1,
            cost=StaticAllocationCostConfig(enable=False),
        ),
    )

    assert result.merged_df["trade_date"].tolist() == official_trade_days.tolist()
    assert result.merged_df.loc[result.merged_df["rebalance"], "trade_date"].tolist() == [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-02-01"),
    ]
    assert float(
        result.merged_df.loc[
            result.merged_df["trade_date"].eq(pd.Timestamp("2024-01-03")),
            "weight_AAA.SH",
        ].iloc[0]
    ) == pytest.approx(1.0)
    assert result.fills_df.loc[
        result.fills_df["stock_code"].eq("BBB.SH")
        & result.fills_df["side"].eq("buy")
    ].empty


def test_static_allocation_defers_rebalance_on_no_trade_day() -> None:
    frames = {
        "AAA.SH": _price_frame(
            "AAA.SH",
            ["2024-01-02", "2024-01-03"],
            [10.0, 10.0],
            [10.0, 10.0],
        )
    }
    frames["AAA.SH"].loc[0, "volume"] = 0.0

    result = run_static_allocation_backtest(
        make_quote_store(frames),
        StaticAllocationConfig(
            target_weights={"AAA.SH": 1.0},
            trade_days=pd.DatetimeIndex(["2024-01-02", "2024-01-03"]),
            initial_capital=10_000.0,
            lot_size=1,
            rebalance_frequency="daily",
            cost=StaticAllocationCostConfig(enable=False),
            trade_constraints=_trade_constraints(enable_no_trade_day=True),
        ),
    )

    assert result.fills_df["trade_date"].tolist() == ["2024-01-03"]
    assert int(result.fills_df.iloc[0]["qty"]) == 1_000


def test_static_allocation_blocks_limit_locked_buy_and_sell() -> None:
    frames = {
        "AAA.SH": pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "stock_code": ["AAA.SH", "AAA.SH"],
                "open": [10.0, 9.0],
                "high": [10.0, 9.0],
                "low": [10.0, 9.0],
                "close": [10.0, 9.0],
                "pre_close": [float("nan"), 0.0],
                "volume": [1_000_000.0, 1_000_000.0],
            }
        ),
        "BBB.SH": _price_frame(
            "BBB.SH",
            ["2024-01-02", "2024-01-03"],
            [10.0, 10.0],
            [10.0, 10.0],
        ),
    }

    result = run_static_allocation_backtest(
        make_quote_store(frames),
        StaticAllocationConfig(
            target_weights={"AAA.SH": 1.0},
            target_weight_schedule={"2024-01-03": {"BBB.SH": 1.0}},
            trade_days=pd.DatetimeIndex(["2024-01-02", "2024-01-03"]),
            initial_capital=10_000.0,
            lot_size=1,
            rebalance_frequency="daily",
            cost=StaticAllocationCostConfig(enable=False),
            trade_constraints=_trade_constraints(enable_limit=True),
        ),
    )

    sells = result.fills_df.loc[result.fills_df["side"].eq("sell")]
    assert sells.empty
    assert int(result.merged_df.iloc[-1]["qty_AAA.SH"]) == 1_000
    assert int(result.merged_df.iloc[-1]["qty_BBB.SH"]) == 0


def test_static_allocation_applies_volume_limit_to_rebalance_fill() -> None:
    frames = {
        "AAA.SH": _price_frame(
            "AAA.SH",
            ["2024-01-02"],
            [10.0],
            [10.0],
        )
    }
    frames["AAA.SH"].loc[0, "volume"] = 50.0

    result = run_static_allocation_backtest(
        make_quote_store(frames),
        StaticAllocationConfig(
            target_weights={"AAA.SH": 1.0},
            trade_days=pd.DatetimeIndex(["2024-01-02"]),
            initial_capital=10_000.0,
            lot_size=1,
            rebalance_frequency="daily",
            cost=StaticAllocationCostConfig(enable=False),
            trade_constraints=_trade_constraints(
                enable_volume_limit=True,
                max_participation_rate=1.0,
            ),
        ),
    )

    assert int(result.fills_df.iloc[0]["qty"]) == 50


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
