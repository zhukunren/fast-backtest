from __future__ import annotations

import pandas as pd
import pytest

from engine_v2 import EngineRequest, RunSpec, run_backtest_v2
from engine_v2.accounting import LongOnlyAccountingPolicy
from engine_v2.analytics import DefaultAnalyticsPolicy
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionTiming, Frequency
from engine_v2.execution import LongOnlyNextOpenExecutionPolicy
from engine_v2.portfolio import TopNEqualWeightPortfolioPolicy
from engine_v2.strategy import LegacySignalAdapter


pytestmark = pytest.mark.unit


def test_run_backtest_v2_executes_minimal_pipeline_end_to_end() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                        {
                            "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")],
                            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                            "direction": ["buy", "", ""],
                            "score": [3.0, 0.0, 0.0],
                            "open": [10.0, 10.0, 12.0],
                            "close": [10.0, 11.0, 12.0],
                            "volume": [1000, 1000, 1000],
                        }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-04",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=10_000.0,
        ),
        strategy=LegacySignalAdapter(legacy_strategy=lambda df: df),
        market_data=market_data,
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1),
        execution_policy=LongOnlyNextOpenExecutionPolicy(),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )

    result = run_backtest_v2(request)

    assert len(result.intents) == 1
    assert len(result.orders) == 1
    assert len(result.fills) == 1
    assert len(result.ledger) == 3
    assert result.orders[0].symbol == "AAA.SZ"
    assert result.ledger[0].blocked_cash == pytest.approx(10_000.0)
    assert result.ledger[0].available_cash == pytest.approx(0.0)
    assert result.ledger[0].pending_proceeds == pytest.approx(0.0)
    assert result.ledger[0].buying_power == pytest.approx(0.0)
    assert result.fills[0].trade_date == "2024-01-03"
    assert result.ledger[1].blocked_cash == pytest.approx(0.0)
    assert result.ledger[1].available_cash == pytest.approx(0.0)
    assert result.ledger[1].pending_proceeds == pytest.approx(0.0)
    assert result.ledger[1].buying_power == pytest.approx(0.0)
    assert result.positions_end[0].quantity == pytest.approx(1000.0)
    assert result.rejections == ()
    assert result.diagnostics["status"] == "ok"
    assert result.diagnostics["intent_count"] == 1
    assert result.diagnostics["intent_side_counts"] == {"long": 1}
    assert result.diagnostics["intent_head"][0]["symbol"] == "AAA.SZ"
    assert result.diagnostics["assess"]["fill_count"] == 1
    assert result.diagnostics["assess"]["rejection_count"] == 0
    assert result.diagnostics["curve"][-1]["equity"] == pytest.approx(result.ledger[-1].equity)
    assert result.diagnostics["curve"][0]["blocked_cash"] == pytest.approx(10_000.0)
    assert result.diagnostics["curve"][0]["pending_proceeds"] == pytest.approx(0.0)


def test_run_backtest_v2_supports_margin_buying_power_end_to_end() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")],
                        "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                        "direction": ["buy", "", ""],
                        "score": [3.0, 0.0, 0.0],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [1000, 1000, 1000],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-04",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=100.0,
            max_margin_loan=50.0,
        ),
        strategy=LegacySignalAdapter(legacy_strategy=lambda df: df),
        market_data=market_data,
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )

    result = run_backtest_v2(request)

    assert len(result.orders) == 1
    assert result.orders[0].quantity == pytest.approx(15.0)
    assert len(result.fills) == 1
    assert result.ledger[-1].margin_loan == pytest.approx(50.0)
    assert result.ledger[-1].equity == pytest.approx(100.0)
    assert result.diagnostics["curve"][-1]["margin_loan"] == pytest.approx(50.0)


def test_run_backtest_v2_applies_margin_buffer_to_topn_pipeline() -> None:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")],
                        "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                        "direction": ["buy", "", ""],
                        "score": [3.0, 0.0, 0.0],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [1000, 1000, 1000],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-04",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=100.0,
            max_margin_loan=100.0,
            margin_buffer_ratio=0.25,
        ),
        strategy=LegacySignalAdapter(legacy_strategy=lambda df: df),
        market_data=market_data,
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )

    result = run_backtest_v2(request)

    assert len(result.orders) == 1
    assert result.orders[0].quantity == pytest.approx(17.0)
    assert result.fills[0].quantity == pytest.approx(17.0)
    assert result.ledger[-1].margin_loan == pytest.approx(70.0)
    assert result.ledger[-1].margin_headroom == pytest.approx(5.0)
