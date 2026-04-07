from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from engine_v2 import EngineRequest, RunSpec, ShortBorrowRateTier
from engine_v2.accounting import LongOnlyAccountingPolicy, LongShortAccountingPolicy
from engine_v2.analytics import DefaultAnalyticsPolicy
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionSide, ExecutionTiming, Frequency, Order, OrderType, TimeInForce
from engine_v2.execution import LongOnlyNextOpenExecutionPolicy, LongShortNextOpenExecutionPolicy
from engine_v2.portfolio import PortfolioBuildResult, TopNEqualWeightPortfolioPolicy
from engine_v2.strategy import LegacySignalAdapter


@dataclass(frozen=True, slots=True)
class BaselineCase:
    case_id: str
    title: str
    comparison_type: str
    v1_references: tuple[str, ...]
    request: EngineRequest
    expected_order_count: int
    expected_fill_count: int
    expected_rejection_codes: tuple[str, ...]
    expected_end_equity: float
    expected_fill_quantities: tuple[float, ...] = ()
    expected_end_pending_proceeds: float | None = None
    expected_end_buying_power: float | None = None
    expected_end_available_cash: float | None = None
    expected_end_intraday_credit_used: float | None = None
    expected_end_intraday_credit_headroom: float | None = None
    expected_end_margin_loan: float | None = None
    expected_end_maintenance_margin_requirement: float | None = None
    expected_end_maintenance_margin_excess: float | None = None


def build_baseline_cases() -> tuple[BaselineCase, ...]:
    return (
        _case_topn_next_open_hold(),
        _case_buy_sell_with_costs(),
        _case_structured_rejections_upgrade(),
        _case_partial_fill_cash_limit(),
        _case_partial_fill_volume_cap(),
        _case_pending_proceeds_same_day_reuse(),
        _case_pending_proceeds_carry_at_run_end(),
        _case_multi_order_cash_chain_partial_fill(),
        _case_settlement_lag_two_day_carry(),
        _case_shared_bar_liquidity_queue(),
        _case_partial_fill_position_limit(),
        _case_margin_loan_buying_power(),
        _case_margin_interest_accrual(),
        _case_intraday_credit_same_day_chain(),
        _case_margin_buffer_caps_overnight_leverage(),
        _case_maintenance_margin_caps_levered_buy(),
        _case_house_maintenance_buffer_caps_levered_buy(),
        _case_house_maintenance_buffer_caps_short_sell(),
        _case_forced_maintenance_liquidation_long(),
        _case_short_sell_borrow_fee_cover(),
        _case_short_borrow_capacity_queue(),
        _case_short_locate_lifecycle_queue(),
        _case_short_locate_recall_closeout(),
        _case_short_locate_recall_partial_closeout(),
        _case_short_locate_recall_insufficient_cash(),
        _case_short_locate_recall_unresolved(),
        _case_side_specific_orderbook_pools(),
        _case_short_borrow_pricing_tiers(),
    )


class EmptyStrategy:
    def generate_intents(self, *, run_spec, market_data):
        return ()


@dataclass(frozen=True, slots=True)
class FixedOrdersPortfolioPolicy:
    orders: tuple[Order, ...]

    def build_orders(self, *, intents, context):
        del intents, context
        return PortfolioBuildResult(orders=self.orders)


def _case_topn_next_open_hold() -> BaselineCase:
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
    return BaselineCase(
        case_id="baseline_topn_next_open_hold",
        title="TopN + next_open 单票持有",
        comparison_type="expected_parity",
        v1_references=(
            "tests/test_signal_processor_topn.py",
            "tests/test_net_value_positions_next_open.py",
        ),
        request=request,
        expected_order_count=1,
        expected_fill_count=1,
        expected_rejection_codes=(),
        expected_end_equity=12_000.0,
        expected_fill_quantities=(1000.0,),
    )


def _case_buy_sell_with_costs() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                        "direction": ["buy", "sell", ""],
                        "score": [1.0, 1.0, 0.0],
                        "open": [100.0, 100.0, 100.0],
                        "close": [100.0, 100.0, 100.0],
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
            initial_cash=101.0,
        ),
        strategy=LegacySignalAdapter(legacy_strategy=lambda df: df),
        market_data=market_data,
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1, slippage_bps=100.0),
        execution_policy=LongOnlyNextOpenExecutionPolicy(slippage_bps=100.0),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_buy_sell_with_costs",
        title="买卖 round-trip 成本口径",
        comparison_type="expected_parity",
        v1_references=(
            "tests/test_broker_slippage_cost.py",
            "tests/test_execution_semantics.py",
        ),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_rejection_codes=(),
        expected_end_equity=99.0,
        expected_fill_quantities=(1.0, 1.0),
    )


def _case_structured_rejections_upgrade() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "stock_code": ["AAA.SZ", "AAA.SZ"],
                        "direction": ["buy", ""],
                        "score": [2.0, 0.0],
                        "open": [10.0, 400.0],
                        "close": [10.0, 400.0],
                        "volume": [1000, 0],
                    }
                ),
                "BBB.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "stock_code": ["BBB.SZ", "BBB.SZ"],
                        "direction": ["buy", ""],
                        "score": [1.0, 0.0],
                        "open": [10.0, 600.0],
                        "close": [10.0, 600.0],
                        "volume": [1000, 1000],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-03",
            universe=("AAA.SZ", "BBB.SZ"),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000.0,
        ),
        strategy=LegacySignalAdapter(legacy_strategy=lambda df: df),
        market_data=market_data,
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=2, lot_size=1),
        execution_policy=LongOnlyNextOpenExecutionPolicy(),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_structured_rejections_upgrade",
        title="显式拒单是语义升级",
        comparison_type="intentional_divergence",
        v1_references=(
            "tests/test_require_next_bar.py",
            "tests/test_signal_processor_topn.py",
        ),
        request=request,
        expected_order_count=1,
        expected_fill_count=0,
        expected_rejection_codes=("insufficient_cash", "no_volume"),
        expected_end_equity=1_000.0,
    )


def _case_partial_fill_cash_limit() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [1.0, 1.0],
                        "close": [1.0, 1.0],
                        "volume": [10_000.0, 10_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-03",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="fixed-buy-cash",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=1_000.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_partial_fill_cash",
                    metadata={"order_sequence": 1},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(commission_rate=0.1, lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_partial_fill_cash_limit",
        title="现金不足触发 partial fill",
        comparison_type="expected_parity",
        v1_references=(
            "tests/test_broker_slippage_cost.py",
            "tests/test_slot_cash_regressions.py",
        ),
        request=request,
        expected_order_count=1,
        expected_fill_count=1,
        expected_rejection_codes=("partial_fill_cash_limit",),
        expected_end_equity=909.1,
        expected_fill_quantities=(909.0,),
    )


def _case_partial_fill_volume_cap() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 20.0],
                        "close": [10.0, 10.0, 20.0],
                        "volume": [1_000.0, 20.0, 10.0],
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
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="fixed-buy-volume",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_partial_fill_volume_buy",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="fixed-sell-volume",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SELL,
                    quantity=10.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_partial_fill_volume_sell",
                    metadata={"order_sequence": 2},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1, max_volume_fraction=0.5),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_partial_fill_volume_cap",
        title="流动性上限触发 partial fill",
        comparison_type="intentional_divergence",
        v1_references=("tests/test_slot_cash_regressions.py",),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_rejection_codes=("partial_fill_volume_cap",),
        expected_end_equity=200.0,
        expected_fill_quantities=(10.0, 5.0),
    )


def _case_pending_proceeds_same_day_reuse() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                        ],
                        "open": [10.0, 10.0, 20.0, 20.0],
                        "close": [10.0, 10.0, 20.0, 20.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
                "BBB.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0, 12.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-05",
            universe=("AAA.SZ", "BBB.SZ"),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=100.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="pending-buy-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_pending_buy_a",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="pending-sell-a",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SELL,
                    quantity=10.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_pending_sell_a",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="pending-buy-b",
                    trade_date="2024-01-03",
                    symbol="BBB.SZ",
                    side=ExecutionSide.BUY,
                    quantity=15.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_pending_buy_b",
                    metadata={"order_sequence": 2},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_pending_proceeds_same_day_reuse",
        title="卖出待回款支持同日再买",
        comparison_type="expected_parity",
        v1_references=(
            "tests/test_slot_cash_regressions.py",
            "tests/test_execution_semantics.py",
        ),
        request=request,
        expected_order_count=3,
        expected_fill_count=3,
        expected_rejection_codes=(),
        expected_end_equity=230.0,
        expected_fill_quantities=(10.0, 10.0, 15.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=50.0,
        expected_end_available_cash=50.0,
    )


def _case_pending_proceeds_carry_at_run_end() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 12.0],
                        "close": [10.0, 10.0, 12.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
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
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="carry-buy-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_carry_buy_a",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="carry-sell-a",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SELL,
                    quantity=10.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_carry_sell_a",
                    metadata={"order_sequence": 1},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_pending_proceeds_carry_at_run_end",
        title="期末保留 pending proceeds",
        comparison_type="intentional_divergence",
        v1_references=("tests/test_slot_cash_regressions.py",),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_rejection_codes=(),
        expected_end_equity=120.0,
        expected_fill_quantities=(10.0, 10.0),
        expected_end_pending_proceeds=120.0,
        expected_end_buying_power=120.0,
        expected_end_available_cash=0.0,
    )


def _case_multi_order_cash_chain_partial_fill() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "close": [10.0, 10.0],
                        "volume": [1_000.0, 1_000.0],
                    }
                ),
                "BBB.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "close": [10.0, 10.0],
                        "volume": [1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-03",
            universe=("AAA.SZ", "BBB.SZ"),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=100.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="chain-buy-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=8.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_chain_buy_a",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="chain-buy-b",
                    trade_date="2024-01-02",
                    symbol="BBB.SZ",
                    side=ExecutionSide.BUY,
                    quantity=8.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_chain_buy_b",
                    metadata={"order_sequence": 2},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_multi_order_cash_chain_partial_fill",
        title="同日多订单顺序耗尽 buying power",
        comparison_type="expected_parity",
        v1_references=(
            "tests/test_slot_cash_regressions.py",
            "tests/test_broker_slippage_cost.py",
        ),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_rejection_codes=("partial_fill_cash_limit",),
        expected_end_equity=100.0,
        expected_fill_quantities=(8.0, 2.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=0.0,
        expected_end_available_cash=0.0,
    )


def _case_settlement_lag_two_day_carry() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                        ],
                        "open": [10.0, 10.0, 12.0, 12.0],
                        "close": [10.0, 10.0, 12.0, 12.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-05",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=100.0,
            sell_cash_settlement_lag=2,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="lag-buy-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_lag_buy_a",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="lag-sell-a",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SELL,
                    quantity=10.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_lag_sell_a",
                    metadata={"order_sequence": 1},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_settlement_lag_two_day_carry",
        title="两日结算 lag 保留 pending proceeds",
        comparison_type="intentional_divergence",
        v1_references=("tests/test_slot_cash_regressions.py",),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_rejection_codes=(),
        expected_end_equity=120.0,
        expected_fill_quantities=(10.0, 10.0),
        expected_end_pending_proceeds=120.0,
        expected_end_buying_power=120.0,
        expected_end_available_cash=0.0,
    )


def _case_shared_bar_liquidity_queue() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "close": [10.0, 10.0],
                        "volume": [1_000.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-03",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=100.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="queue-buy-a1",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=3.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_queue_buy_a1",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="queue-buy-a2",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=3.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_queue_buy_a2",
                    metadata={"order_sequence": 2},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1, max_volume_fraction=0.5),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_shared_bar_liquidity_queue",
        title="共享 bar 流动性队列",
        comparison_type="intentional_divergence",
        v1_references=("tests/test_slot_cash_regressions.py",),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_rejection_codes=("partial_fill_volume_cap",),
        expected_end_equity=100.0,
        expected_fill_quantities=(3.0, 2.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=50.0,
        expected_end_available_cash=50.0,
    )


def _case_partial_fill_position_limit() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0, 10.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-05",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=100.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="pos-buy-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_pos_buy_a",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="pos-sell-a",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SELL,
                    quantity=15.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_pos_sell_a",
                    metadata={"order_sequence": 1},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_partial_fill_position_limit",
        title="持仓上限触发 partial fill",
        comparison_type="expected_parity",
        v1_references=("tests/test_slot_cash_regressions.py",),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_rejection_codes=("partial_fill_position_limit",),
        expected_end_equity=100.0,
        expected_fill_quantities=(10.0, 10.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=100.0,
        expected_end_available_cash=100.0,
    )


def _case_margin_loan_buying_power() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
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
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="margin-buy-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=15.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_margin_buy_a",
                    metadata={"order_sequence": 1},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_margin_loan_buying_power",
        title="margin loan 扩展 buying power",
        comparison_type="intentional_divergence",
        v1_references=("tests/test_slot_cash_regressions.py",),
        request=request,
        expected_order_count=1,
        expected_fill_count=1,
        expected_rejection_codes=(),
        expected_end_equity=100.0,
        expected_fill_quantities=(15.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=0.0,
        expected_end_available_cash=0.0,
        expected_end_margin_loan=50.0,
    )


def _case_margin_interest_accrual() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                            pd.Timestamp("2024-01-05"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0, 10.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-05",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=100.0,
            max_margin_loan=50.0,
            margin_interest_daily_rate=0.1,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="margin-interest-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=15.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_margin_interest_a",
                    metadata={"order_sequence": 1},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_margin_interest_accrual",
        title="margin financing 日级累计",
        comparison_type="intentional_divergence",
        v1_references=("tests/test_slot_cash_regressions.py",),
        request=request,
        expected_order_count=1,
        expected_fill_count=1,
        expected_rejection_codes=(),
        expected_end_equity=83.45,
        expected_fill_quantities=(15.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=0.0,
        expected_end_available_cash=0.0,
        expected_end_margin_loan=66.55,
    )


def _case_intraday_credit_same_day_chain() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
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
            intraday_credit_limit=50.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="intraday-buy-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=15.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_intraday_buy_a",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="intraday-sell-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SELL,
                    quantity=15.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_intraday_sell_a",
                    metadata={"order_sequence": 2},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_intraday_credit_same_day_chain",
        title="intraday credit 支持同日资金链",
        comparison_type="intentional_divergence",
        v1_references=("tests/test_slot_cash_regressions.py",),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_rejection_codes=(),
        expected_end_equity=100.0,
        expected_fill_quantities=(15.0, 15.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=150.0,
        expected_end_available_cash=100.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=50.0,
        expected_end_margin_loan=0.0,
    )


def _case_margin_buffer_caps_overnight_leverage() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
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
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buffer-buy-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=20.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_buffer_buy_a",
                    metadata={"order_sequence": 1},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_margin_buffer_caps_overnight_leverage",
        title="margin buffer 限制隔夜杠杆",
        comparison_type="intentional_divergence",
        v1_references=("tests/test_slot_cash_regressions.py",),
        request=request,
        expected_order_count=1,
        expected_fill_count=1,
        expected_rejection_codes=("partial_fill_cash_limit",),
        expected_end_equity=100.0,
        expected_fill_quantities=(17.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=5.0,
        expected_end_available_cash=0.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=70.0,
    )


def _case_maintenance_margin_caps_levered_buy() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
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
            max_margin_loan=200.0,
            long_maintenance_margin_ratio=0.5,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-maint-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=30.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_buy_maintenance_a",
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_maintenance_margin_caps_levered_buy",
        title="maintenance margin 限制杠杆买入",
        comparison_type="intentional_divergence",
        v1_references=("tests/test_slot_cash_regressions.py",),
        request=request,
        expected_order_count=1,
        expected_fill_count=1,
        expected_rejection_codes=("partial_fill_maintenance_margin",),
        expected_end_equity=100.0,
        expected_fill_quantities=(20.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=100.0,
        expected_end_available_cash=0.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=100.0,
        expected_end_maintenance_margin_requirement=100.0,
        expected_end_maintenance_margin_excess=0.0,
    )


def _case_house_maintenance_buffer_caps_levered_buy() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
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
            max_margin_loan=200.0,
            long_maintenance_margin_ratio=0.5,
            house_maintenance_margin_buffer_ratio=0.25,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-house-buffer-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=30.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_buy_house_buffer_a",
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_house_maintenance_buffer_caps_levered_buy",
        title="house maintenance buffer 进一步压缩杠杆买入",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=1,
        expected_fill_count=1,
        expected_rejection_codes=("partial_fill_maintenance_margin",),
        expected_end_equity=100.0,
        expected_fill_quantities=(16.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=140.0,
        expected_end_available_cash=0.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=60.0,
        expected_end_maintenance_margin_requirement=80.0,
        expected_end_maintenance_margin_excess=20.0,
    )


def _case_house_maintenance_buffer_caps_short_sell() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "short_borrow_available": [100.0, 100.0, 100.0],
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
            short_maintenance_margin_ratio=0.5,
            house_maintenance_margin_buffer_ratio=0.25,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="short-house-buffer-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=30.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_house_buffer_a",
                ),
            )
        ),
        execution_policy=LongShortNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongShortAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_house_maintenance_buffer_caps_short_sell",
        title="house maintenance buffer 进一步压缩 short 卖空",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=1,
        expected_fill_count=1,
        expected_rejection_codes=("partial_fill_maintenance_margin",),
        expected_end_equity=100.0,
        expected_fill_quantities=(16.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=100.0,
        expected_end_available_cash=100.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=80.0,
        expected_end_maintenance_margin_excess=20.0,
    )


def _case_forced_maintenance_liquidation_long() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 8.0],
                        "close": [10.0, 10.0, 8.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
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
            max_margin_loan=200.0,
            long_maintenance_margin_ratio=0.5,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-force-liquidation",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=20.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_buy_force_liquidation",
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_forced_maintenance_liquidation_long",
        title="maintenance margin 触发后续强平",
        comparison_type="intentional_divergence",
        v1_references=("tests/test_slot_cash_regressions.py",),
        request=request,
        expected_order_count=1,
        expected_fill_count=2,
        expected_rejection_codes=(),
        expected_end_equity=60.0,
        expected_fill_quantities=(20.0, 5.0),
        expected_end_pending_proceeds=40.0,
        expected_end_buying_power=140.0,
        expected_end_available_cash=0.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=100.0,
        expected_end_maintenance_margin_requirement=60.0,
        expected_end_maintenance_margin_excess=0.0,
    )


def _case_short_sell_borrow_fee_cover() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 9.0],
                        "close": [10.0, 10.0, 9.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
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
            short_borrow_daily_rate=0.01,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="short-open-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=10.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_open_a",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="cover-short-a",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY_TO_COVER,
                    quantity=10.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_cover_short_a",
                    metadata={"order_sequence": 1},
                ),
            )
        ),
        execution_policy=LongShortNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongShortAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_short_sell_borrow_fee_cover",
        title="short sell + borrow fee + cover",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_rejection_codes=(),
        expected_end_equity=109.0,
        expected_fill_quantities=(10.0, 10.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=109.0,
        expected_end_available_cash=109.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


def _case_short_borrow_capacity_queue() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                        ],
                        "open": [10.0, 10.0],
                        "close": [10.0, 10.0],
                        "volume": [1_000.0, 1_000.0],
                        "short_borrow_available": [100.0, 6.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-03",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=100.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="short-borrow-q1",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=4.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_borrow_q1",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="short-borrow-q2",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=4.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_borrow_q2",
                    metadata={"order_sequence": 2},
                ),
            )
        ),
        execution_policy=LongShortNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongShortAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_short_borrow_capacity_queue",
        title="short borrow capacity queue",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_rejection_codes=("partial_fill_borrow_limit",),
        expected_end_equity=100.0,
        expected_fill_quantities=(4.0, 2.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=100.0,
        expected_end_available_cash=100.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


def _case_short_locate_lifecycle_queue() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "short_borrow_available": [100.0, 100.0, 100.0],
                        "short_locate_available": [100.0, 10.0, 6.0],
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
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="short-locate-q1",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=4.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_locate_q1",
                ),
                Order(
                    order_id="short-locate-q2",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=4.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_locate_q2",
                ),
            )
        ),
        execution_policy=LongShortNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongShortAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_short_locate_lifecycle_queue",
        title="short locate lifecycle queue",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_rejection_codes=("partial_fill_locate_limit",),
        expected_end_equity=100.0,
        expected_fill_quantities=(4.0, 2.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=100.0,
        expected_end_available_cash=100.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


def _case_short_locate_recall_closeout() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "short_borrow_available": [100.0, 100.0, 100.0],
                        "short_locate_available": [100.0, 100.0, 5.0],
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
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="short-locate-recall-q1",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=8.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_locate_recall_q1",
                ),
            )
        ),
        execution_policy=LongShortNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongShortAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_short_locate_recall_closeout",
        title="short locate recall closeout",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=1,
        expected_fill_count=2,
        expected_rejection_codes=(),
        expected_end_equity=100.0,
        expected_fill_quantities=(8.0, 3.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=100.0,
        expected_end_available_cash=100.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


def _case_short_locate_recall_partial_closeout() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [1_000.0, 1_000.0, 2.0],
                        "short_borrow_available": [100.0, 100.0, 100.0],
                        "short_locate_available": [100.0, 100.0, 4.0],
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
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="short-locate-partial-q1",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=8.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_locate_partial_q1",
                ),
            )
        ),
        execution_policy=LongShortNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongShortAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_short_locate_recall_partial_closeout",
        title="short locate recall partial closeout + unresolved residual",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=1,
        expected_fill_count=2,
        expected_rejection_codes=("forced_closeout_insufficient_liquidity",),
        expected_end_equity=100.0,
        expected_fill_quantities=(8.0, 2.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=100.0,
        expected_end_available_cash=100.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


def _case_short_locate_recall_insufficient_cash() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 100.0],
                        "close": [10.0, 10.0, 100.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "short_borrow_available": [100.0, 100.0, 100.0],
                        "short_locate_available": [100.0, 100.0, 4.0],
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
            initial_cash=1.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="short-locate-no-cash-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=8.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_locate_no_cash_a",
                ),
            )
        ),
        execution_policy=LongShortNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongShortAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_short_locate_recall_insufficient_cash",
        title="short locate recall closeout insufficient cash",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=1,
        expected_fill_count=1,
        expected_rejection_codes=("forced_closeout_insufficient_cash",),
        expected_end_equity=-719.0,
        expected_fill_quantities=(8.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_available_cash=1.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


def _case_short_locate_recall_unresolved() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "short_borrow_available": [1_000.0, 1_000.0, 1_000.0],
                        "short_locate_available": [1_000.0, 1_000.0, 150.0],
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
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="short-locate-unresolved-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=200.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_locate_unresolved_a",
                ),
            )
        ),
        execution_policy=LongShortNextOpenExecutionPolicy(lot_size=100),
        accounting_policy=LongShortAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_short_locate_recall_unresolved",
        title="short locate recall unresolved min-lot residual",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=1,
        expected_fill_count=1,
        expected_rejection_codes=("forced_closeout_unresolved",),
        expected_end_equity=100.0,
        expected_fill_quantities=(200.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=100.0,
        expected_end_available_cash=100.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


def _case_side_specific_orderbook_pools() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-01"),
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0, 10.0],
                        "volume": [1_000.0, 1_000.0, 3.0, 3.0],
                        "ask_volume": [1_000.0, 1_000.0, 3.0, 3.0],
                        "bid_volume": [1_000.0, 1_000.0, 3.0, 3.0],
                        "short_borrow_available": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "short_locate_available": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04")),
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
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="short-open-side-book-a",
                    trade_date="2024-01-01",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=5.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_open_side_book_a",
                ),
                Order(
                    order_id="cover-side-book-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY_TO_COVER,
                    quantity=3.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_cover_side_book_a",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="reshort-side-book-a",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=3.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_reshort_side_book_a",
                    metadata={"order_sequence": 2},
                ),
            )
        ),
        execution_policy=LongShortNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongShortAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_side_specific_orderbook_pools",
        title="bid/ask orderbook pools allow opposite-side same-bar flow",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=3,
        expected_fill_count=3,
        expected_rejection_codes=(),
        expected_end_equity=100.0,
        expected_fill_quantities=(5.0, 3.0, 3.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=100.0,
        expected_end_available_cash=100.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


def _case_short_borrow_pricing_tiers() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "short_borrow_available": [100.0, 100.0, 100.0],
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
            short_borrow_rate_tiers=(
                ShortBorrowRateTier(up_to_quantity=5.0, daily_rate=0.01),
                ShortBorrowRateTier(up_to_quantity=10.0, daily_rate=0.02),
            ),
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="short-tier-q1",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=3.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_tier_q1",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="short-tier-q2",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=4.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_tier_q2",
                    metadata={"order_sequence": 2},
                ),
            )
        ),
        execution_policy=LongShortNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongShortAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_short_borrow_pricing_tiers",
        title="short borrow pricing tiers",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_rejection_codes=(),
        expected_end_equity=98.2,
        expected_fill_quantities=(3.0, 4.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=98.2,
        expected_end_available_cash=98.2,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


__all__ = ["BaselineCase", "build_baseline_cases"]
