from __future__ import annotations

import pytest

from engine_v2 import EngineRequest, RunResult, RunSpec
from engine_v2.accounting import LongOnlyAccountingPolicy
from engine_v2.analytics import DefaultAnalyticsPolicy
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import (
    DailyLedgerSnapshot,
    ExecutionTiming,
    OrderEvent,
    OrderRejection,
    Fill,
    Frequency,
    ExecutionSide,
    IntentSide,
    SignalIntent,
)
from engine_v2.execution import LongOnlyNextOpenExecutionPolicy
from engine_v2.portfolio import TopNEqualWeightPortfolioPolicy
from engine_v2.strategy import LegacySignalAdapter


pytestmark = pytest.mark.unit


def _make_result() -> RunResult:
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
        market_data=MarketDataBundle(prices=PricePanel(), calendar=TradingCalendar(())),
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1),
        execution_policy=LongOnlyNextOpenExecutionPolicy(),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )
    return RunResult(
        run_id="engine_v2:test",
        request=request,
        intents=(
            SignalIntent(
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=IntentSide.LONG,
                score=1.5,
            ),
        ),
        orders=(),
        fills=(
            Fill(
                fill_id="fill-1",
                order_id="order-1",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=100.0,
                price=10.0,
                gross_amount=1000.0,
                metadata={
                    "source": "unit_fill",
                    "system_generated": False,
                    "priority_trade_date": "2024-01-02",
                    "priority_sequence": 1,
                    "priority_origin_order_id": "order-1",
                    "priority_origin_kind": "order_submission",
                    "queue_sequence": 1,
                    "execution_attempt_index": 2,
                    "execution_attempt_count": 3,
                    "attempted_execution_dates": ("2024-01-02", "2024-01-03"),
                    "lineage_root_order_id": "order-1",
                    "lineage_path": ("order-1",),
                    "lineage_requested_quantity": 120.0,
                    "lineage_filled_quantity_before": 20.0,
                    "lineage_remaining_quantity_before": 100.0,
                    "lineage_filled_quantity_after": 100.0,
                    "lineage_remaining_quantity_after": 20.0,
                    "reference_price_source": "ask_price",
                    "order_type": "limit",
                    "time_in_force": "gtc",
                    "bar_liquidity_before": 120.0,
                    "bar_liquidity_after": 20.0,
                    "depth_levels_consumed": ({"price_source": "ask_price_1", "quantity": 100.0},),
                    "depth_level_count_consumed": 1,
                },
            ),
        ),
        events=(
            OrderEvent(
                event_id="event-1",
                order_id="order-3",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                event_type="cancel_acknowledged",
                message="unit event",
                metadata={
                    "detail": "unit_event",
                    "queue_sequence": 3,
                    "priority_trade_date": "2024-01-02",
                    "priority_sequence": 1,
                    "priority_origin_order_id": "order-1",
                    "priority_origin_kind": "order_submission",
                    "target_priority_trade_date": "2024-01-02",
                    "target_priority_sequence": 1,
                    "target_priority_origin_order_id": "order-1",
                    "target_priority_origin_kind": "order_submission",
                    "control_priority_trade_date": "2024-01-03",
                    "control_priority_sequence": 3,
                    "control_priority_origin_order_id": "order-3",
                    "control_priority_origin_kind": "order_submission",
                    "lineage_root_order_id": "order-1",
                    "control_action_kind": "cancel",
                    "control_action_order_id": "order-3",
                    "control_action_trade_date": "2024-01-03",
                    "control_action_sequence": 3,
                    "target_requested_quantity": 120.0,
                    "lineage_requested_quantity": 120.0,
                    "remaining_target_quantity": 20.0,
                    "lineage_filled_quantity_total": 100.0,
                    "lineage_remaining_quantity": 20.0,
                    "target_lineage_root_order_id": "order-1",
                    "target_lineage_path": ("order-1",),
                    "control_lineage_path": ("order-1", "order-3"),
                },
            ),
        ),
        ledger=(
            DailyLedgerSnapshot(
                trade_date="2024-01-02",
                cash=10_000.0,
                market_value_long=0.0,
                market_value_short=0.0,
                gross_exposure=0.0,
                net_exposure=0.0,
                realized_pnl=0.0,
                unrealized_pnl=0.0,
                equity=10_000.0,
                blocked_cash=500.0,
            ),
            DailyLedgerSnapshot(
                trade_date="2024-01-03",
                cash=8_750.0,
                market_value_long=1_100.0,
                market_value_short=0.0,
                gross_exposure=1_100.0,
                net_exposure=1_100.0,
                realized_pnl=0.0,
                unrealized_pnl=100.0,
                equity=10_100.0,
                pending_proceeds=250.0,
                intraday_credit_headroom=40.0,
                margin_loan=125.0,
                margin_headroom=25.0,
                maintenance_margin_requirement=80.0,
                maintenance_margin_excess=20.0,
            ),
        ),
        positions_end=(),
        rejections=(
            OrderRejection(
                rejection_id="rej-1",
                order_id="order-2",
                stage="execution",
                trade_date="2024-01-03",
                symbol="BBB.SZ",
                side=ExecutionSide.BUY,
                requested_quantity=100.0,
                reason_code="limit_up",
                message="unit test",
                metadata={
                    "detail": "unit_rejection",
                    "system_generated": True,
                    "forced_closeout": True,
                    "closeout_reason": "maintenance_margin_call",
                    "closeout_trigger_kind": "house_maintenance_buffer",
                    "closeout_target_shortfall_before": 60.0,
                    "closeout_candidate_rank": 1,
                    "closeout_candidate_count": 2,
                    "closeout_executable_quantity_before": 40.0,
                    "closeout_liquidity_gap_before": 20.0,
                    "closeout_cash_gap_before": 10.0,
                },
            ),
        ),
        diagnostics={},
    )


def test_default_analytics_policy_builds_curve_assess_and_trade_log() -> None:
    diagnostics = DefaultAnalyticsPolicy(extra_metadata={"tag": "unit"}).build_diagnostics(result=_make_result())

    assert diagnostics["status"] == "ok"
    assert diagnostics["tag"] == "unit"
    assert diagnostics["has_activity"] is True
    assert diagnostics["intent_count"] == 1
    assert diagnostics["intent_side_counts"] == {"long": 1}
    assert diagnostics["intent_head"][0]["symbol"] == "AAA.SZ"
    assert diagnostics["assess"]["start_equity"] == pytest.approx(10_000.0)
    assert diagnostics["assess"]["end_equity"] == pytest.approx(10_100.0)
    assert diagnostics["assess"]["total_return"] == pytest.approx(0.01)
    assert diagnostics["assess"]["rejection_count"] == 1
    assert diagnostics["curve"][1]["daily_return"] == pytest.approx(0.01)
    assert diagnostics["curve"][0]["blocked_cash"] == pytest.approx(500.0)
    assert diagnostics["curve"][0]["available_cash"] == pytest.approx(9_500.0)
    assert diagnostics["curve"][1]["pending_proceeds"] == pytest.approx(250.0)
    assert diagnostics["curve"][1]["intraday_credit_headroom"] == pytest.approx(40.0)
    assert diagnostics["curve"][1]["margin_loan"] == pytest.approx(125.0)
    assert diagnostics["curve"][1]["margin_headroom"] == pytest.approx(25.0)
    assert diagnostics["curve"][1]["maintenance_margin_requirement"] == pytest.approx(80.0)
    assert diagnostics["curve"][1]["maintenance_margin_excess"] == pytest.approx(20.0)
    assert diagnostics["curve"][1]["buying_power"] == pytest.approx(9_065.0)
    assert diagnostics["trade_log"][0]["symbol"] == "AAA.SZ"
    assert diagnostics["trade_log"][0]["metadata"]["source"] == "unit_fill"
    assert diagnostics["order_events"][0]["event_type"] == "cancel_acknowledged"
    assert diagnostics["order_events"][0]["metadata"]["detail"] == "unit_event"
    assert diagnostics["rejections"][0]["reason_code"] == "limit_up"
    assert diagnostics["rejections"][0]["metadata"]["detail"] == "unit_rejection"
    assert {row["record_type"] for row in diagnostics["execution_replay"]} == {
        "fill",
        "order_event",
        "rejection",
    }
    assert any(row["event_code"] == "cancel_acknowledged" for row in diagnostics["execution_replay"])
    fill_row = next(row for row in diagnostics["execution_replay"] if row["record_type"] == "fill")
    assert fill_row["stage"] == "execution"
    assert fill_row["priority_trade_date"] == "2024-01-02"
    assert fill_row["priority_origin_order_id"] == "order-1"
    assert fill_row["priority_origin_kind"] == "order_submission"
    assert fill_row["execution_attempt_index"] == 2
    assert fill_row["order_type"] == "limit"
    assert fill_row["time_in_force"] == "gtc"
    assert fill_row["attempted_execution_dates"] == ("2024-01-02", "2024-01-03")
    assert fill_row["lineage_root_order_id"] == "order-1"
    assert fill_row["lineage_path"] == ("order-1",)
    assert fill_row["lineage_requested_quantity"] == pytest.approx(120.0)
    assert fill_row["lineage_filled_quantity_before"] == pytest.approx(20.0)
    assert fill_row["lineage_remaining_quantity_after"] == pytest.approx(20.0)
    assert fill_row["reference_price_source"] == "ask_price"
    assert fill_row["bar_liquidity_before"] == pytest.approx(120.0)
    assert fill_row["bar_liquidity_after"] == pytest.approx(20.0)
    assert fill_row["depth_levels_consumed"][0]["price_source"] == "ask_price_1"
    assert fill_row["depth_level_count_consumed"] == 1
    event_row = next(row for row in diagnostics["execution_replay"] if row["record_type"] == "order_event")
    assert event_row["target_lineage_path"] == ("order-1",)
    assert event_row["control_lineage_path"] == ("order-1", "order-3")
    assert event_row["remaining_target_quantity"] == pytest.approx(20.0)
    rejection_row = next(row for row in diagnostics["execution_replay"] if row["record_type"] == "rejection")
    assert rejection_row["forced_closeout"] is True
    assert rejection_row["closeout_reason"] == "maintenance_margin_call"
    assert rejection_row["closeout_trigger_kind"] == "house_maintenance_buffer"
    assert rejection_row["closeout_candidate_rank"] == 1
    assert rejection_row["closeout_executable_quantity_before"] == pytest.approx(40.0)
    assert rejection_row["closeout_liquidity_gap_before"] == pytest.approx(20.0)
    assert rejection_row["closeout_cash_gap_before"] == pytest.approx(10.0)
    broker_fill_row = next(row for row in diagnostics["broker_report"] if row["record_type"] == "fill")
    assert broker_fill_row["status"] == "filled"
    assert broker_fill_row["reference_price_source"] == "ask_price"
    assert broker_fill_row["order_type"] == "limit"
    assert broker_fill_row["time_in_force"] == "gtc"
    assert broker_fill_row["attempted_execution_dates"] == ("2024-01-02", "2024-01-03")
    assert broker_fill_row["lineage_path"] == ("order-1",)
    assert broker_fill_row["lineage_requested_quantity"] == pytest.approx(120.0)
    assert broker_fill_row["lineage_filled_quantity_after"] == pytest.approx(100.0)
    assert broker_fill_row["lineage_remaining_quantity_after"] == pytest.approx(20.0)
    assert broker_fill_row["bar_liquidity_before"] == pytest.approx(120.0)
    assert broker_fill_row["bar_liquidity_after"] == pytest.approx(20.0)
    assert broker_fill_row["depth_levels_consumed"][0]["price_source"] == "ask_price_1"
    broker_event_row = next(row for row in diagnostics["broker_report"] if row["record_type"] == "order_event")
    assert broker_event_row["status"] == "acknowledged"
    assert broker_event_row["requested_quantity"] == pytest.approx(120.0)
    assert broker_event_row["remaining_quantity"] == pytest.approx(20.0)
    assert broker_event_row["control_action_sequence"] == 3
    assert broker_event_row["target_priority_trade_date"] == "2024-01-02"
    assert broker_event_row["control_priority_trade_date"] == "2024-01-03"
    assert broker_event_row["control_priority_origin_order_id"] == "order-3"
    assert broker_event_row["target_lineage_path"] == ("order-1",)
    assert broker_event_row["control_lineage_path"] == ("order-1", "order-3")
    assert broker_event_row["lineage_requested_quantity"] == pytest.approx(120.0)
    assert broker_event_row["lineage_filled_quantity_total"] == pytest.approx(100.0)
    assert broker_event_row["lineage_remaining_quantity"] == pytest.approx(20.0)
    broker_rejection_row = next(row for row in diagnostics["broker_report"] if row["record_type"] == "rejection")
    assert broker_rejection_row["status"] == "rejected"
    assert broker_rejection_row["closeout_trigger_kind"] == "house_maintenance_buffer"
    assert broker_rejection_row["closeout_target_shortfall_before"] == pytest.approx(60.0)
    assert broker_rejection_row["closeout_executable_quantity_before"] == pytest.approx(40.0)
    assert broker_rejection_row["closeout_liquidity_gap_before"] == pytest.approx(20.0)
    assert broker_rejection_row["closeout_cash_gap_before"] == pytest.approx(10.0)


def test_execution_replay_sorts_control_events_by_queue_sequence() -> None:
    diagnostics = DefaultAnalyticsPolicy().build_diagnostics(
        result=RunResult(
            run_id="engine_v2:sort",
            request=_make_result().request,
            events=(
                OrderEvent(
                    event_id="event-2",
                    order_id="modify-2",
                    trade_date="2024-01-04",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    event_type="modify_acknowledged",
                    metadata={
                        "queue_sequence": 5,
                        "priority_trade_date": "2024-01-02",
                        "priority_sequence": 1,
                        "control_action_kind": "modify",
                        "control_action_sequence": 5,
                    },
                ),
                OrderEvent(
                    event_id="event-1",
                    order_id="modify-1",
                    trade_date="2024-01-04",
                    symbol="AAA.SZ",
                    side=ExecutionSide.BUY,
                    event_type="modify_acknowledged",
                    metadata={
                        "queue_sequence": 2,
                        "priority_trade_date": "2024-01-02",
                        "priority_sequence": 1,
                        "control_action_kind": "modify",
                        "control_action_sequence": 2,
                    },
                ),
            ),
            diagnostics={},
        )
    )

    replay_events = [row for row in diagnostics["execution_replay"] if row["record_type"] == "order_event"]
    assert [row["order_id"] for row in replay_events] == ["modify-1", "modify-2"]
