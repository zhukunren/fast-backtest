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
    expected_event_types: tuple[str, ...] = ()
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
        _case_house_buffer_forced_closeout_long(),
        _case_house_maintenance_buffer_caps_short_sell(),
        _case_long_maintenance_prefers_largest_burden(),
        _case_forced_maintenance_liquidation_long(),
        _case_short_sell_borrow_fee_cover(),
        _case_short_borrow_capacity_queue(),
        _case_short_locate_lifecycle_queue(),
        _case_short_locate_recall_closeout(),
        _case_short_locate_recall_partial_closeout(),
        _case_short_locate_recall_insufficient_cash(),
        _case_short_locate_recall_unresolved(),
        _case_side_specific_orderbook_pools(),
        _case_bid_ask_price_reference(),
        _case_multilevel_depth_vwap(),
        _case_fok_rejects_insufficient_depth(),
        _case_limit_gtc_cross_later_bar(),
        _case_gtc_replace_later_order(),
        _case_gtc_modify_in_place(),
        _case_gtc_multi_modify_then_cancel(),
        _case_gtc_modify_then_replace_same_day(),
        _case_gtc_replace_residual_uses_lineage_total(),
        _case_gtc_replace_modify_residual_uses_lineage_total(),
        _case_gtc_resting_priority_wins(),
        _case_gtc_cancel_acknowledged(),
        _case_gtc_invalid_modify_target_rejected(),
        _case_gtc_incompatible_replace_target_rejected(),
        _case_gtc_replace_lineage_chain(),
        _case_gtc_stale_competing_replace_ignored(),
        _case_gtc_replace_then_cancel_new_leaf_same_day(),
        _case_gtc_replacement_leaf_resets_queue_priority(),
        _case_gtc_modify_preserves_leaf_priority(),
        _case_mixed_long_short_forced_closeout_chain(),
        _case_short_maintenance_closeout_insufficient_cash(),
        _case_short_maintenance_closeout_unresolved(),
        _case_short_maintenance_depth_cash_gap(),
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


def _case_house_buffer_forced_closeout_long() -> BaselineCase:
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
                        "open": [10.0, 10.0, 7.5],
                        "close": [10.0, 10.0, 7.5],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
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
            initial_cash=125.0,
            max_margin_loan=75.0,
            long_maintenance_margin_ratio=0.5,
            house_maintenance_margin_buffer_ratio=0.25,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-house-buffer-closeout",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=20.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_house_buffer_closeout_long",
                    metadata={"order_sequence": 1},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_house_buffer_forced_closeout_long",
        title="house maintenance buffer can trigger long forced closeout before raw maintenance breach",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=1,
        expected_fill_count=2,
        expected_rejection_codes=(),
        expected_end_equity=75.0,
        expected_fill_quantities=(20.0, 4.0),
        expected_end_pending_proceeds=30.0,
        expected_end_buying_power=30.0,
        expected_end_available_cash=0.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=75.0,
        expected_end_maintenance_margin_requirement=60.0,
        expected_end_maintenance_margin_excess=15.0,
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


def _case_bid_ask_price_reference() -> BaselineCase:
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
                        "close": [10.0, 10.0, 10.1],
                        "ask_price": [10.0, 10.2, 10.4],
                        "bid_price": [10.0, 9.8, 10.1],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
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
            initial_cash=200.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="book-price-buy",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_book_price_buy",
                ),
                Order(
                    order_id="book-price-sell",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SELL,
                    quantity=10.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_book_price_sell",
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_bid_ask_price_reference",
        title="bid/ask prices override open as execution reference",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_rejection_codes=(),
        expected_end_equity=199.0,
        expected_fill_quantities=(10.0, 10.0),
        expected_end_pending_proceeds=101.0,
        expected_end_buying_power=199.0,
        expected_end_available_cash=98.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


def _case_multilevel_depth_vwap() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "close": [10.0, 10.2],
                        "ask_price_1": [10.0, 10.0],
                        "ask_volume_1": [1_000.0, 3.0],
                        "ask_price_2": [10.0, 10.5],
                        "ask_volume_2": [1_000.0, 3.0],
                        "bid_price_1": [10.0, 9.8],
                        "bid_volume_1": [1_000.0, 10.0],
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
            initial_cash=1_000.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-depth-vwap",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=5.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_depth_vwap",
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_multilevel_depth_vwap",
        title="multi-level ask depth prices fills with vwap execution",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=1,
        expected_fill_count=1,
        expected_rejection_codes=(),
        expected_end_equity=1_000.0,
        expected_fill_quantities=(5.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=949.0,
        expected_end_available_cash=949.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=0.0,
        expected_end_maintenance_margin_excess=1_000.0,
    )


def _case_fok_rejects_insufficient_depth() -> BaselineCase:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "open": [10.0, 10.0],
                        "close": [10.0, 10.0],
                        "ask_price_1": [10.0, 10.0],
                        "ask_volume_1": [1_000.0, 3.0],
                        "ask_price_2": [10.0, 10.1],
                        "ask_volume_2": [1_000.0, 1.0],
                        "bid_price_1": [10.0, 9.8],
                        "bid_volume_1": [1_000.0, 10.0],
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
            initial_cash=1_000.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-fok-depth",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=5.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.FOK,
                    reason="baseline_fok_depth",
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_fok_rejects_insufficient_depth",
        title="fok rejects when full depth is unavailable",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=1,
        expected_fill_count=0,
        expected_rejection_codes=("fok_expired",),
        expected_end_equity=1_000.0,
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=1_000.0,
        expected_end_available_cash=1_000.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=0.0,
        expected_end_maintenance_margin_excess=1_000.0,
    )


def _case_long_maintenance_prefers_largest_burden() -> BaselineCase:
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
                        "open": [5.0, 5.0, 4.0],
                        "close": [5.0, 5.0, 4.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
                    }
                ),
                "ZZZ.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [20.0, 20.0, 18.0],
                        "close": [20.0, 20.0, 18.0],
                        "volume": [10_000.0, 10_000.0, 10_000.0],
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
            universe=("AAA.SZ", "ZZZ.SZ"),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=100.0,
            max_margin_loan=400.0,
            long_maintenance_margin_ratio=0.2,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-small-burden",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=20.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_buy_small_burden",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="buy-large-burden",
                    trade_date="2024-01-02",
                    symbol="ZZZ.SZ",
                    side=ExecutionSide.BUY,
                    quantity=20.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_buy_large_burden",
                    metadata={"order_sequence": 2},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_long_maintenance_prefers_largest_burden",
        title="long maintenance closeout 优先释放更大的 maintenance burden",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=2,
        expected_fill_count=3,
        expected_rejection_codes=(),
        expected_end_equity=40.0,
        expected_fill_quantities=(20.0, 20.0, 14.0),
        expected_end_pending_proceeds=252.0,
        expected_end_buying_power=252.0,
        expected_end_available_cash=0.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=400.0,
        expected_end_maintenance_margin_requirement=37.6,
        expected_end_maintenance_margin_excess=2.4,
    )


def _case_limit_gtc_cross_later_bar() -> BaselineCase:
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
                        "close": [10.0, 10.0, 9.5],
                        "ask_price": [10.0, 10.5, 9.5],
                        "bid_price": [10.0, 9.9, 9.3],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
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
            initial_cash=1_000.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-limit-gtc",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    reason="baseline_buy_limit_gtc",
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_limit_gtc_cross_later_bar",
        title="limit GTC rolls until a later bar crosses",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=1,
        expected_fill_count=1,
        expected_rejection_codes=(),
        expected_end_equity=1_000.0,
        expected_fill_quantities=(10.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=905.0,
        expected_end_available_cash=905.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


def _case_gtc_replace_later_order() -> BaselineCase:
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
                        "close": [10.0, 10.0, 10.0, 10.4],
                        "ask_price": [10.0, 10.5, 10.6, 10.4],
                        "bid_price": [10.0, 9.8, 9.8, 10.2],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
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
            initial_cash=1_000.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-gtc-old",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    reason="baseline_gtc_old",
                ),
                Order(
                    order_id="buy-gtc-new",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.5,
                    replace_target_order_id="buy-gtc-old",
                    reason="baseline_gtc_replace",
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_gtc_replace_later_order",
        title="gtc replacement cancels the prior order and rolls the new order",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=2,
        expected_fill_count=1,
        expected_event_types=("replace_acknowledged",),
        expected_rejection_codes=("order_replaced",),
        expected_end_equity=1_000.0,
        expected_fill_quantities=(10.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=896.0,
        expected_end_available_cash=896.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=0.0,
        expected_end_maintenance_margin_excess=1_000.0,
    )


def _case_gtc_modify_in_place() -> BaselineCase:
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
                        "close": [10.0, 9.8, 10.1],
                        "ask_price": [10.0, 9.8, 10.1],
                        "bid_price": [10.0, 9.6, 9.9],
                        "volume": [1_000.0, 3.0, 10.0],
                        "ask_volume": [1_000.0, 3.0, 10.0],
                        "bid_volume": [1_000.0, 3.0, 10.0],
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
            initial_cash=200.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-gtc-target",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    reason="baseline_gtc_modify_target",
                ),
                Order(
                    order_id="modify-buy-gtc",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=8.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.2,
                    modify_target_order_id="buy-gtc-target",
                    reason="baseline_gtc_modify_request",
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_gtc_modify_in_place",
        title="pending gtc modify preserves order identity while changing residual size",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_event_types=("modify_acknowledged",),
        expected_rejection_codes=(),
        expected_end_equity=200.9,
        expected_fill_quantities=(3.0, 5.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=120.1,
        expected_end_available_cash=120.1,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


def _case_gtc_multi_modify_then_cancel() -> BaselineCase:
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
                            pd.Timestamp("2024-01-06"),
                        ],
                        "open": [10.0, 10.0, 10.15, 10.25, 10.4],
                        "close": [10.0, 10.0, 10.15, 10.25, 10.4],
                        "ask_price": [10.0, 10.0, 10.15, 10.25, 10.4],
                        "bid_price": [10.0, 9.9, 10.0, 10.1, 10.2],
                        "volume": [1_000.0, 4.0, 3.0, 1.0, 10.0],
                        "ask_volume": [1_000.0, 4.0, 3.0, 1.0, 10.0],
                        "bid_volume": [1_000.0, 4.0, 3.0, 1.0, 10.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-06",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=200.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-gtc-target",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=12.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    reason="baseline_gtc_multi_modify_target",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="modify-buy-gtc-1",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=11.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.2,
                    modify_target_order_id="buy-gtc-target",
                    reason="baseline_gtc_modify_1",
                    metadata={"order_sequence": 2},
                ),
                Order(
                    order_id="modify-buy-gtc-2",
                    trade_date="2024-01-04",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=9.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.3,
                    modify_target_order_id="buy-gtc-target",
                    reason="baseline_gtc_modify_2",
                    metadata={"order_sequence": 3},
                ),
                Order(
                    order_id="cancel-buy-gtc",
                    trade_date="2024-01-05",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=0.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    cancel_target_order_id="buy-gtc-target",
                    reason="baseline_gtc_cancel_after_multi_modify",
                    metadata={"order_sequence": 4},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_gtc_multi_modify_then_cancel",
        title="multiple gtc modify revisions preserve identity until later cancel",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=4,
        expected_fill_count=3,
        expected_event_types=("modify_acknowledged", "modify_acknowledged", "cancel_acknowledged"),
        expected_rejection_codes=("order_cancelled",),
        expected_end_equity=202.5,
        expected_fill_quantities=(4.0, 3.0, 1.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=119.3,
        expected_end_available_cash=119.3,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


def _case_gtc_modify_then_replace_same_day() -> BaselineCase:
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
                        "ask_price": [10.0, 10.6, 10.2, 10.4],
                        "bid_price": [10.0, 9.8, 10.0, 10.1],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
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
            initial_cash=200.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-gtc-root",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    reason="baseline_gtc_modify_then_replace_root",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="modify-buy-gtc-root",
                    trade_date="2024-01-04",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=8.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.25,
                    modify_target_order_id="buy-gtc-root",
                    reason="baseline_gtc_modify_before_replace",
                    metadata={"order_sequence": 2},
                ),
                Order(
                    order_id="buy-gtc-replacement",
                    trade_date="2024-01-04",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=7.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.5,
                    replace_target_order_id="buy-gtc-root",
                    reason="baseline_gtc_replace_after_modify",
                    metadata={"order_sequence": 3},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_gtc_modify_then_replace_same_day",
        title="modify state is frozen into same-day replacement terminal metadata",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=3,
        expected_fill_count=1,
        expected_event_types=("modify_acknowledged", "replace_acknowledged"),
        expected_rejection_codes=("order_replaced",),
        expected_end_equity=197.2,
        expected_fill_quantities=(7.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=127.2,
        expected_end_available_cash=127.2,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


def _case_gtc_replace_residual_uses_lineage_total() -> BaselineCase:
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
                            pd.Timestamp("2024-01-06"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.0, 10.6, 10.0, 10.0],
                        "bid_price": [10.0, 9.8, 9.8, 9.8, 9.8],
                        "volume": [1_000.0, 3.0, 1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 3.0, 1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 3.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-06",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=200.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-gtc-root",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    replace_target_order_id=None,
                    reason="baseline_gtc_residual_root",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="buy-gtc-leaf",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=8.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.5,
                    replace_target_order_id="buy-gtc-root",
                    reason="baseline_gtc_residual_replace",
                    metadata={"order_sequence": 2},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_gtc_replace_residual_uses_lineage_total",
        title="replacement leaf inherits only lineage residual instead of reopening full size",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_RESIDUAL_QUANTITY_POLICY_PLAN_2026-04-08.md",),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_event_types=("replace_acknowledged",),
        expected_rejection_codes=("order_replaced",),
        expected_end_equity=200.0,
        expected_fill_quantities=(3.0, 5.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=120.0,
        expected_end_available_cash=120.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=0.0,
        expected_end_maintenance_margin_excess=200.0,
    )


def _case_gtc_replace_modify_residual_uses_lineage_total() -> BaselineCase:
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
                            pd.Timestamp("2024-01-06"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.0, 10.0, 10.6, 10.0],
                        "bid_price": [10.0, 9.8, 9.8, 9.8, 9.8],
                        "volume": [1_000.0, 3.0, 2.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 3.0, 2.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 3.0, 2.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-06",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=200.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-gtc-root",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    reason="baseline_gtc_residual_modify_root",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="buy-gtc-leaf",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=9.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    replace_target_order_id="buy-gtc-root",
                    reason="baseline_gtc_residual_modify_replace",
                    metadata={"order_sequence": 2},
                ),
                Order(
                    order_id="modify-buy-gtc-leaf",
                    trade_date="2024-01-04",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=8.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    modify_target_order_id="buy-gtc-leaf",
                    reason="baseline_gtc_residual_modify_request",
                    metadata={"order_sequence": 3},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_gtc_replace_modify_residual_uses_lineage_total",
        title="replacement leaf modify continues from lineage-filled total instead of leaf-local fills",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_RESIDUAL_QUANTITY_POLICY_PLAN_2026-04-08.md",),
        request=request,
        expected_order_count=3,
        expected_fill_count=3,
        expected_event_types=("replace_acknowledged", "modify_acknowledged"),
        expected_rejection_codes=("order_replaced",),
        expected_end_equity=200.0,
        expected_fill_quantities=(3.0, 2.0, 3.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=120.0,
        expected_end_available_cash=120.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=0.0,
        expected_end_maintenance_margin_excess=200.0,
    )


def _case_gtc_resting_priority_wins() -> BaselineCase:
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
                        "ask_price": [10.0, 10.8, 10.0],
                        "bid_price": [10.0, 9.8, 9.8],
                        "volume": [1_000.0, 10.0, 5.0],
                        "ask_volume": [1_000.0, 10.0, 5.0],
                        "bid_volume": [1_000.0, 10.0, 5.0],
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
            initial_cash=200.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-gtc-resting",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=4.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.5,
                    reason="baseline_gtc_resting_priority",
                ),
                Order(
                    order_id="buy-day-new",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=4.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_new_order_same_bar",
                    metadata={"order_sequence": 0},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_gtc_resting_priority_wins",
        title="resting gtc keeps priority over later same-bar demand",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=2,
        expected_fill_count=2,
        expected_rejection_codes=("partial_fill_volume_cap",),
        expected_end_equity=200.0,
        expected_fill_quantities=(4.0, 1.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=150.0,
        expected_end_available_cash=150.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


def _case_gtc_cancel_acknowledged() -> BaselineCase:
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
                        "ask_price": [10.0, 10.5, 9.5],
                        "bid_price": [10.0, 9.8, 9.3],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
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
            initial_cash=1_000.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-gtc-cancelled",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    reason="baseline_gtc_cancel_target",
                ),
                Order(
                    order_id="cancel-buy-gtc",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=0.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    cancel_target_order_id="buy-gtc-cancelled",
                    reason="baseline_gtc_cancel_request",
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_gtc_cancel_acknowledged",
        title="pending gtc cancel produces explicit ack event",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=2,
        expected_fill_count=0,
        expected_event_types=("cancel_acknowledged",),
        expected_rejection_codes=("order_cancelled",),
        expected_end_equity=1_000.0,
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=1_000.0,
        expected_end_available_cash=1_000.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
    )


def _case_gtc_invalid_modify_target_rejected() -> BaselineCase:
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
                        "ask_price": [10.0, 10.6, 10.0],
                        "bid_price": [10.0, 9.8, 9.9],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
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
            initial_cash=200.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-gtc-root",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    reason="baseline_gtc_invalid_modify_root",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="modify-missing-target",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=9.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.1,
                    modify_target_order_id="missing-target",
                    reason="baseline_gtc_invalid_modify_request",
                    metadata={"order_sequence": 2},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_gtc_invalid_modify_target_rejected",
        title="invalid modify target rejects explicitly without mutating the active gtc order",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_CONTROL_ORDER_CORRECTNESS_PLAN_2026-04-08.md",),
        request=request,
        expected_order_count=2,
        expected_fill_count=1,
        expected_event_types=(),
        expected_rejection_codes=("invalid_control_target",),
        expected_end_equity=200.0,
        expected_fill_quantities=(10.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=100.0,
        expected_end_available_cash=100.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=0.0,
        expected_end_maintenance_margin_excess=200.0,
    )


def _case_gtc_incompatible_replace_target_rejected() -> BaselineCase:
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
                        "ask_price": [10.0, 10.6, 10.0],
                        "bid_price": [10.0, 9.8, 9.9],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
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
            initial_cash=200.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-gtc-root",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    reason="baseline_gtc_incompatible_replace_root",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="replace-wrong-side",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SELL,
                    quantity=8.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.1,
                    replace_target_order_id="buy-gtc-root",
                    reason="baseline_gtc_incompatible_replace_request",
                    metadata={"order_sequence": 2},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_gtc_incompatible_replace_target_rejected",
        title="incompatible replace target rejects without replacing the active gtc order",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_CONTROL_ORDER_CORRECTNESS_PLAN_2026-04-08.md",),
        request=request,
        expected_order_count=2,
        expected_fill_count=1,
        expected_event_types=(),
        expected_rejection_codes=("incompatible_control_target",),
        expected_end_equity=200.0,
        expected_fill_quantities=(10.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=100.0,
        expected_end_available_cash=100.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=0.0,
        expected_end_maintenance_margin_excess=200.0,
    )


def _case_gtc_replace_lineage_chain() -> BaselineCase:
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
                            pd.Timestamp("2024-01-06"),
                        ],
                        "open": [10.0, 10.0, 10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0, 10.0, 10.4],
                        "ask_price": [10.0, 10.6, 10.7, 10.6, 10.4],
                        "bid_price": [10.0, 9.8, 9.8, 9.8, 10.2],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-06",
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
                    order_id="buy-gtc-root",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    reason="baseline_gtc_replace_root",
                ),
                Order(
                    order_id="buy-gtc-mid",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.2,
                    replace_target_order_id="buy-gtc-root",
                    reason="baseline_gtc_replace_mid",
                ),
                Order(
                    order_id="buy-gtc-leaf",
                    trade_date="2024-01-04",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.5,
                    replace_target_order_id="buy-gtc-mid",
                    reason="baseline_gtc_replace_leaf",
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_gtc_replace_lineage_chain",
        title="replacement chain keeps explicit lineage and ack trail",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=3,
        expected_fill_count=1,
        expected_event_types=("replace_acknowledged", "replace_acknowledged"),
        expected_rejection_codes=("order_replaced", "order_replaced"),
        expected_end_equity=1_000.0,
        expected_fill_quantities=(10.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=896.0,
        expected_end_available_cash=896.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=0.0,
        expected_end_maintenance_margin_excess=1_000.0,
    )


def _case_gtc_stale_competing_replace_ignored() -> BaselineCase:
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
                        "close": [10.0, 10.0, 10.0, 10.3],
                        "ask_price": [10.0, 10.6, 10.35, 10.25],
                        "bid_price": [10.0, 9.8, 9.9, 10.1],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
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
            initial_cash=200.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-gtc-root",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    reason="baseline_gtc_stale_root",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="buy-gtc-mid",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=9.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.3,
                    replace_target_order_id="buy-gtc-root",
                    reason="baseline_gtc_stale_mid",
                    metadata={"order_sequence": 2},
                ),
                Order(
                    order_id="buy-gtc-stale-competitor",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=8.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.4,
                    replace_target_order_id="buy-gtc-root",
                    reason="baseline_gtc_stale_competitor",
                    metadata={"order_sequence": 3},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_gtc_stale_competing_replace_ignored",
        title="competing stale replacement never becomes executable or targetable",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=3,
        expected_fill_count=1,
        expected_event_types=("replace_acknowledged",),
        expected_rejection_codes=("order_replaced",),
        expected_end_equity=200.45,
        expected_fill_quantities=(9.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=107.75,
        expected_end_available_cash=107.75,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=0.0,
        expected_end_maintenance_margin_excess=200.45,
    )


def _case_gtc_replace_then_cancel_new_leaf_same_day() -> BaselineCase:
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
                        "ask_price": [10.0, 10.6, 10.4],
                        "bid_price": [10.0, 9.8, 10.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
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
            initial_cash=200.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-gtc-root",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=10.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    reason="baseline_gtc_cancel_leaf_root",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="buy-gtc-leaf",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=9.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.5,
                    replace_target_order_id="buy-gtc-root",
                    reason="baseline_gtc_cancel_leaf_replace",
                    metadata={"order_sequence": 2},
                ),
                Order(
                    order_id="cancel-buy-gtc-leaf",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=0.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    cancel_target_order_id="buy-gtc-leaf",
                    reason="baseline_gtc_cancel_leaf_request",
                    metadata={"order_sequence": 3},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_gtc_replace_then_cancel_new_leaf_same_day",
        title="same-day replace then cancel can target the newly active leaf",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=3,
        expected_fill_count=0,
        expected_event_types=("replace_acknowledged", "cancel_acknowledged"),
        expected_rejection_codes=("order_replaced", "order_cancelled"),
        expected_end_equity=200.0,
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=200.0,
        expected_end_available_cash=200.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=0.0,
        expected_end_maintenance_margin_excess=200.0,
    )


def _case_gtc_replacement_leaf_resets_queue_priority() -> BaselineCase:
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
                        "ask_price": [10.0, 10.6, 10.6, 10.0],
                        "bid_price": [10.0, 9.8, 9.8, 9.8],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 6.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0, 6.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0, 6.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-01",
            end_date="2024-01-04",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=200.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-gtc-resting-old",
                    trade_date="2024-01-01",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=4.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.5,
                    reason="baseline_gtc_resting_old",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="buy-gtc-root",
                    trade_date="2024-01-01",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=4.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    reason="baseline_gtc_priority_reset_root",
                    metadata={"order_sequence": 2},
                ),
                Order(
                    order_id="buy-gtc-leaf",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=4.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.5,
                    replace_target_order_id="buy-gtc-root",
                    reason="baseline_gtc_priority_reset_leaf",
                    metadata={"order_sequence": 1},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_gtc_replacement_leaf_resets_queue_priority",
        title="replacement leaf starts with fresh queue priority and loses to older resting demand",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=3,
        expected_fill_count=2,
        expected_event_types=("replace_acknowledged",),
        expected_rejection_codes=("gtc_expired", "order_replaced"),
        expected_end_equity=200.0,
        expected_fill_quantities=(4.0, 2.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=140.0,
        expected_end_available_cash=140.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=0.0,
        expected_end_maintenance_margin_excess=200.0,
    )


def _case_gtc_modify_preserves_leaf_priority() -> BaselineCase:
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
                        "ask_price": [10.0, 10.6, 10.6, 10.0],
                        "bid_price": [10.0, 9.8, 9.8, 9.8],
                        "volume": [1_000.0, 1_000.0, 1_000.0, 6.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0, 6.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0, 6.0],
                    }
                ),
            }
        ),
        calendar=TradingCalendar(("2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04")),
    )
    request = EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-01",
            end_date="2024-01-04",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=200.0,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="buy-gtc-resting-old",
                    trade_date="2024-01-01",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=4.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.5,
                    reason="baseline_gtc_modify_priority_resting_old",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="buy-gtc-root",
                    trade_date="2024-01-01",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=4.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.0,
                    reason="baseline_gtc_modify_priority_root",
                    metadata={"order_sequence": 2},
                ),
                Order(
                    order_id="buy-gtc-leaf",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=4.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.5,
                    replace_target_order_id="buy-gtc-root",
                    reason="baseline_gtc_modify_priority_leaf",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="modify-buy-gtc-leaf",
                    trade_date="2024-01-03",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    quantity=3.0,
                    order_type=OrderType.LIMIT,
                    tif=TimeInForce.GTC,
                    limit_price=10.5,
                    modify_target_order_id="buy-gtc-leaf",
                    reason="baseline_gtc_modify_priority_request",
                    metadata={"order_sequence": 2},
                ),
            )
        ),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_gtc_modify_preserves_leaf_priority",
        title="modify preserves active leaf priority instead of reverting to root queue age",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=4,
        expected_fill_count=2,
        expected_event_types=("replace_acknowledged", "modify_acknowledged"),
        expected_rejection_codes=("gtc_expired", "order_replaced"),
        expected_end_equity=200.0,
        expected_fill_quantities=(4.0, 2.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=140.0,
        expected_end_available_cash=140.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=0.0,
        expected_end_maintenance_margin_excess=200.0,
    )


def _case_mixed_long_short_forced_closeout_chain() -> BaselineCase:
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
                        "open": [10.0, 10.0, 30.0],
                        "close": [10.0, 10.0, 30.0],
                        "ask_price": [10.0, 10.0, 30.0],
                        "bid_price": [10.0, 10.0, 29.5],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "short_borrow_available": [1_000.0, 1_000.0, 1_000.0],
                    }
                ),
                "BBB.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "open": [10.0, 10.0, 10.0],
                        "close": [10.0, 10.0, 10.0],
                        "ask_price": [10.0, 10.0, 10.5],
                        "bid_price": [10.0, 10.0, 10.0],
                        "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                        "bid_volume": [1_000.0, 1_000.0, 1_000.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "short_borrow_available": [1_000.0, 1_000.0, 1_000.0],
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
            universe=("AAA.SZ", "BBB.SZ"),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=100.0,
            long_maintenance_margin_ratio=0.5,
            short_maintenance_margin_ratio=0.5,
            house_maintenance_margin_buffer_ratio=0.25,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="mixed-long",
                    trade_date="2024-01-02",
                    symbol="BBB.SZ",
                    side=ExecutionSide.BUY,
                    quantity=1.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_mixed_long_closeout_seed",
                    metadata={"order_sequence": 1},
                ),
                Order(
                    order_id="mixed-short",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=5.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_mixed_short_closeout_seed",
                    metadata={"order_sequence": 2},
                ),
            )
        ),
        execution_policy=LongShortNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongShortAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_mixed_long_short_forced_closeout_chain",
        title="mixed long-short closeout can chain cover then sell then final cover",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=2,
        expected_fill_count=5,
        expected_rejection_codes=(),
        expected_end_equity=0.0,
        expected_fill_quantities=(1.0, 5.0, 4.0, 1.0, 1.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=0.0,
        expected_end_available_cash=0.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=0.0,
        expected_end_maintenance_margin_excess=0.0,
    )


def _case_short_maintenance_closeout_insufficient_cash() -> BaselineCase:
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
            initial_cash=10.0,
            short_maintenance_margin_ratio=0.9,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="short-maintenance-no-cash",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=1.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_maintenance_no_cash",
                ),
            )
        ),
        execution_policy=LongShortNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongShortAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_short_maintenance_closeout_insufficient_cash",
        title="short maintenance closeout insufficient cash",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=1,
        expected_fill_count=1,
        expected_rejection_codes=("forced_closeout_insufficient_cash",),
        expected_end_equity=-80.0,
        expected_fill_quantities=(1.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=10.0,
        expected_end_available_cash=10.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=90.0,
        expected_end_maintenance_margin_excess=-170.0,
    )


def _case_short_maintenance_depth_cash_gap() -> BaselineCase:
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
                        "ask_price_1": [10.0, 10.0, 20.0],
                        "ask_volume_1": [1_000.0, 1_000.0, 100.0],
                        "ask_price_2": [10.0, 10.0, 25.0],
                        "ask_volume_2": [1_000.0, 1_000.0, 100.0],
                        "bid_price_1": [10.0, 10.0, 19.5],
                        "bid_volume_1": [1_000.0, 1_000.0, 1_000.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "short_borrow_available": [1_000.0, 1_000.0, 1_000.0],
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
            initial_cash=1_600.0,
            short_maintenance_margin_ratio=0.5,
            house_maintenance_margin_buffer_ratio=0.25,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="short-maint-depth",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=200.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_maintenance_depth_cash_gap",
                ),
            )
        ),
        execution_policy=LongShortNextOpenExecutionPolicy(lot_size=100),
        accounting_policy=LongShortAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_short_maintenance_depth_cash_gap",
        title="short maintenance closeout uses depth then stops on covering cash gap",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=1,
        expected_fill_count=2,
        expected_rejection_codes=("forced_closeout_insufficient_cash",),
        expected_end_equity=-400.0,
        expected_fill_quantities=(200.0, 100.0),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=600.0,
        expected_end_available_cash=600.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=1_000.0,
        expected_end_maintenance_margin_excess=-1_400.0,
    )


def _case_short_maintenance_closeout_unresolved() -> BaselineCase:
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
                        "open": [10.0, 10.0, 11.0],
                        "close": [10.0, 10.0, 11.0],
                        "volume": [1_000.0, 1_000.0, 1_000.0],
                        "short_borrow_available": [1_000.0, 1_000.0, 1_000.0],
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
            initial_cash=1_050.0,
            short_maintenance_margin_ratio=0.5,
        ),
        strategy=EmptyStrategy(),
        market_data=market_data,
        portfolio_policy=FixedOrdersPortfolioPolicy(
            orders=(
                Order(
                    order_id="short-maintenance-unresolved",
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    side=ExecutionSide.SHORT_SELL,
                    quantity=200.0,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="baseline_short_maintenance_unresolved",
                ),
            )
        ),
        execution_policy=LongShortNextOpenExecutionPolicy(lot_size=100),
        accounting_policy=LongShortAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return BaselineCase(
        case_id="baseline_short_maintenance_closeout_unresolved",
        title="short maintenance closeout unresolved min-lot residual",
        comparison_type="intentional_divergence",
        v1_references=("projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md",),
        request=request,
        expected_order_count=1,
        expected_fill_count=1,
        expected_rejection_codes=("forced_closeout_unresolved",),
        expected_end_equity=850.0,
        expected_fill_quantities=(200.0,),
        expected_end_pending_proceeds=0.0,
        expected_end_buying_power=1_050.0,
        expected_end_available_cash=1_050.0,
        expected_end_intraday_credit_used=0.0,
        expected_end_intraday_credit_headroom=0.0,
        expected_end_margin_loan=0.0,
        expected_end_maintenance_margin_requirement=1_100.0,
        expected_end_maintenance_margin_excess=-250.0,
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
