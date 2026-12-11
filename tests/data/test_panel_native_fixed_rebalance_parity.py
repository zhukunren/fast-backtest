from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.allocation.static import (
    StaticAllocationConfig,
    StaticAllocationCostConfig,
    run_static_allocation_backtest,
)
from backtest.decisions import DecisionIdentity, TargetWeightDecision, TargetWeightDecisionArtifacts
from backtest.engines.contracts import SHARED_REBALANCE, EngineServices
from backtest.engines.rebalance import FixedRebalancePreset
from tests.support.panel_native_fixtures import make_quote_store


def _frame(code: str, opens: list[float], closes: list[float]) -> pd.DataFrame:
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-02-01", "2024-02-02"])
    return pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": [code] * len(dates),
            "open": opens,
            "high": [max(open_, close) for open_, close in zip(opens, closes)],
            "low": [min(open_, close) for open_, close in zip(opens, closes)],
            "close": closes,
            "volume": [1_000_000.0] * len(dates),
        }
    )


def test_fixed_rebalance_preset_matches_quote_store_kernel_exactly() -> None:
    quotes = make_quote_store(
        {
            "AAA.SH": _frame("AAA.SH", [10.0, 10.0, 20.0, 18.0], [10.0, 12.0, 20.0, 18.0]),
            "BBB.SH": _frame("BBB.SH", [10.0, 10.0, 10.0, 12.0], [10.0, 8.0, 10.0, 12.0]),
        }
    )
    weights = {"AAA.SH": 0.5, "BBB.SH": 0.5}
    cost = StaticAllocationCostConfig(
        enable=True,
        commission_rate=0.001,
        min_commission=0.0,
        stamp_duty_rate=0.002,
        slippage_bps=0.0,
        include_buy_commission=True,
        include_sell_commission=True,
    )
    direct_config = StaticAllocationConfig(
        target_weights=weights,
        trade_days=quotes.trade_days,
        initial_capital=10_000.0,
        lot_size=1,
        cash_buffer_pct=0.0,
        rebalance_frequency="month_start",
        buy_price_col="open",
        sell_price_col="open",
        mark_price_col="close",
        start_date="20240102",
        end_date="20240202",
        cost=cost,
    )
    expected = run_static_allocation_backtest(quotes, direct_config)
    decision = TargetWeightDecision(
        identity=DecisionIdentity(source="test.fixed_rebalance"),
        target_weights=weights,
        symbol_type="etf",
        rebalance_frequency="month_start",
        rebalance_dates=(),
        buy_price_col="open",
        sell_price_col="open",
        mark_price_col="close",
        normalize_weights=False,
        quote_store=quotes,
        artifacts=TargetWeightDecisionArtifacts(target_weights=weights),
        trade_days=quotes.trade_days,
    )
    runtime = SimpleNamespace(
        portfolio=SimpleNamespace(initial_capital=10_000.0, lot_size=1, cash_buffer_pct=0.0), transaction_cost=cost
    )
    request = SimpleNamespace(
        run_spec=SimpleNamespace(start_time="20240102", end_time="20240202"),
        engine_spec=SimpleNamespace(engine_id="fixed_rebalance", calculation=SHARED_REBALANCE, runtime_config=runtime),
        decision=decision,
        services=EngineServices(),
    )

    actual = FixedRebalancePreset().run(request).execution

    pd.testing.assert_frame_equal(actual.equity_curve, expected.merged_df, check_exact=True)
    pd.testing.assert_frame_equal(actual.orders_df, expected.orders_df, check_exact=True)
    pd.testing.assert_frame_equal(actual.fills_df, expected.fills_df, check_exact=True)
    pd.testing.assert_frame_equal(actual.positions_df, expected.positions_df, check_exact=True)
    assert actual.equity_curve["trade_date"].is_monotonic_increasing
    assert set(actual.fills_df["side"]) == {"buy", "sell"}
    assert float(actual.fills_df["commission"].sum()) > 0.0
    assert float(actual.fills_df["stamp_tax"].sum()) > 0.0
    assert float(actual.equity_curve["sum_net_value"].iloc[-1]) == float(expected.merged_df["sum_net_value"].iloc[-1])


@pytest.mark.parametrize("allow_partial_fill, filled_qty", [(True, 100), (False, 0)])
def test_fixed_rebalance_preset_honors_cash_partial_fill_policy(allow_partial_fill, filled_qty) -> None:
    code = "600000.SH"
    quotes = make_quote_store({code: _frame(code, [10.0] * 4, [10.0] * 4).iloc[:1]})
    weights = {code: 1.0}
    decision = TargetWeightDecision(
        identity=DecisionIdentity(source="test.fixed_rebalance.partial_fill"),
        target_weights=weights,
        symbol_type="stock",
        rebalance_frequency="daily",
        rebalance_dates=(),
        buy_price_col="open",
        sell_price_col="open",
        mark_price_col="close",
        normalize_weights=False,
        quote_store=quotes,
        artifacts=TargetWeightDecisionArtifacts(target_weights=weights),
        trade_days=quotes.trade_days,
    )
    runtime = SimpleNamespace(
        portfolio=SimpleNamespace(
            initial_capital=2025.0, lot_size=100, cash_buffer_pct=0.0, allow_partial_fill=allow_partial_fill
        ),
        transaction_cost=StaticAllocationCostConfig(enable=True, min_commission=10.0, slippage_bps=100.0),
    )
    request = SimpleNamespace(
        run_spec=SimpleNamespace(start_time="20240102", end_time="20240102"),
        engine_spec=SimpleNamespace(engine_id="fixed_rebalance", calculation=SHARED_REBALANCE, runtime_config=runtime),
        decision=decision,
        services=EngineServices(),
    )
    execution = FixedRebalancePreset().run(request).execution
    assert execution.orders_df.iloc[0]["qty"] == 200
    if filled_qty:
        assert execution.fills_df["qty"].tolist() == [filled_qty]
        assert execution.orders_df.iloc[0]["reason"] == "partial_fill"
    else:
        assert execution.fills_df.empty
        assert execution.orders_df.iloc[0]["reason"] == "insufficient_cash"


def test_fixed_rebalance_preset_injects_shared_trade_constraints() -> None:
    quotes = make_quote_store(
        {
            "AAA.SH": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02"]),
                    "stock_code": ["AAA.SH"],
                    "open": [10.0],
                    "high": [10.0],
                    "low": [10.0],
                    "close": [10.0],
                    "volume": [0.0],
                }
            )
        }
    )
    decision = TargetWeightDecision(
        identity=DecisionIdentity(source="test.fixed_rebalance.constraints"),
        target_weights={"AAA.SH": 1.0},
        symbol_type="etf",
        rebalance_frequency="daily",
        rebalance_dates=(),
        buy_price_col="open",
        sell_price_col="open",
        mark_price_col="close",
        normalize_weights=False,
        quote_store=quotes,
        artifacts=TargetWeightDecisionArtifacts(target_weights={"AAA.SH": 1.0}),
        trade_days=quotes.trade_days,
    )
    runtime = SimpleNamespace(
        portfolio=SimpleNamespace(initial_capital=10_000.0, lot_size=1, cash_buffer_pct=0.0),
        transaction_cost=StaticAllocationCostConfig(enable=False),
        trade_constraints=SimpleNamespace(
            enable_no_trade_day=True,
            enable_limit=False,
            limit_up_pct=0.098,
            limit_down_pct=0.098,
            enable_volume_limit=False,
            max_participation_rate=0.05,
        ),
    )
    request = SimpleNamespace(
        run_spec=SimpleNamespace(start_time="20240102", end_time="20240102"),
        engine_spec=SimpleNamespace(engine_id="fixed_rebalance", calculation=SHARED_REBALANCE, runtime_config=runtime),
        decision=decision,
        services=EngineServices(),
    )

    actual = FixedRebalancePreset().run(request).execution

    assert actual.fills_df.empty
    assert int(actual.equity_curve.loc[0, "qty_AAA.SH"]) == 0
