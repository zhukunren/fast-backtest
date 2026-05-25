from __future__ import annotations

from dataclasses import dataclass, replace

import pandas as pd
import pytest

from engine_v2.adapters import (
    PRODUCTION_RUNNER_MODE_BATCH,
    PRODUCTION_RUNNER_MODE_DEFAULT,
    PRODUCTION_RUNNER_MODE_INTERLEAVED,
    ProductionIOSourceConfig,
    describe_interleaved_default_switch_approval_evidence,
    describe_production_rollout_implementation,
    describe_runner_mode_decision,
    ProductionRuntimeApproval,
    ProductionRuntimeRequest,
    build_production_request_draft,
    load_production_io_bundle,
    run_ai_runtime,
    run_default_engine_entrypoint,
    run_production_runtime,
    run_web_runtime,
)
from engine_v2.analytics import DefaultAnalyticsPolicy
from engine_v2.api.models import RunSpec
from engine_v2.domain import ExecutionTiming, Frequency, IntentSide, SignalIntent
from engine_v2.domain.enums import ExecutionSide, OrderType, TimeInForce
from engine_v2.domain.fills import Fill
from engine_v2.domain.orders import Order
from engine_v2.domain.rejections import OrderRejection
from engine_v2.portfolio import PortfolioBuildResult
from engine_v2.portfolio import SignalPassthroughPortfolioPolicy, TopNEqualWeightPortfolioPolicy
from engine_v2.rules import (
    build_cn_a_share_cash_v1_template,
    build_cn_a_share_margin_short_v1_template,
    build_cn_a_share_margin_v1_template,
    compile_rule_profile,
)
from engine_v2.strategy import LegacySignalAdapter


pytestmark = pytest.mark.unit


def _price_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "direction": ["buy", "", ""],
            "score": [1.0, 0.0, 0.0],
            "open": [10.0, 10.2, 10.5],
            "close": [10.0, 10.2, 10.5],
            "volume": [1000, 1000, 1000],
        }
    )


def _make_io_bundle():
    return load_production_io_bundle(
        ProductionIOSourceConfig(
            price_frames={"AAA.SZ": _price_frame()},
            trade_dates=["2024-01-02", "2024-01-03", "2024-01-04"],
            corporate_action_rows=[
                {
                    "symbol": "AAA.SZ",
                    "action_type": "cash_dividend",
                    "effective_date": "2024-01-03",
                    "amount": 0.1,
                }
            ],
            metadata={"source": "test"},
        )
    )


def _make_request() -> ProductionRuntimeRequest:
    compiled_rules = compile_rule_profile(
        build_cn_a_share_cash_v1_template(),
        runtime_mode="long_only",
    )
    return ProductionRuntimeRequest(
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
        io_bundle=_make_io_bundle(),
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1),
        compiled_rules=compiled_rules,
        analytics_policy=DefaultAnalyticsPolicy(),
        approval=ProductionRuntimeApproval(
            implementation_approved=True,
            default_entrypoint_cutover_approved=True,
            approved_by="rollout_gate",
            notes="test",
        ),
        metadata={"surface": "test"},
    )


def _make_compiled_rule_request() -> ProductionRuntimeRequest:
    return _make_request()


def _make_margin_request() -> ProductionRuntimeRequest:
    compiled_rules = compile_rule_profile(
        build_cn_a_share_margin_v1_template(),
        runtime_mode="long_only",
    )
    return ProductionRuntimeRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-04",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=100.0,
        ),
        strategy=LegacySignalAdapter(legacy_strategy=lambda df: df),
        io_bundle=_make_io_bundle(),
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1),
        compiled_rules=compiled_rules,
        analytics_policy=DefaultAnalyticsPolicy(),
        approval=ProductionRuntimeApproval(
            implementation_approved=True,
            default_entrypoint_cutover_approved=True,
            approved_by="rollout_gate",
            notes="margin",
        ),
        metadata={"surface": "margin"},
    )


@dataclass(slots=True)
class _StaticIntentStrategy:
    intents: tuple[SignalIntent, ...]

    def generate_intents(self, *, run_spec, market_data):
        del run_spec, market_data
        return self.intents


def _make_margin_short_request() -> ProductionRuntimeRequest:
    compiled_rules = compile_rule_profile(
        build_cn_a_share_margin_short_v1_template(),
        runtime_mode="long_short",
    )
    return ProductionRuntimeRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-04",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1000.0,
        ),
        strategy=_StaticIntentStrategy(
            intents=(
                SignalIntent(
                    "2024-01-02",
                    "AAA.SZ",
                    IntentSide.SHORT,
                    1.0,
                    metadata={
                        "requested_quantity": 100.0,
                        "requested_order_sequence": 1,
                    },
                ),
            )
        ),
        io_bundle=_make_io_bundle(),
        portfolio_policy=SignalPassthroughPortfolioPolicy(),
        compiled_rules=compiled_rules,
        analytics_policy=DefaultAnalyticsPolicy(),
        approval=ProductionRuntimeApproval(
            implementation_approved=True,
            default_entrypoint_cutover_approved=True,
            approved_by="rollout_gate",
            notes="margin-short",
        ),
        metadata={"surface": "margin-short"},
    )


def _make_ledger_state_sizing_request() -> ProductionRuntimeRequest:
    base = build_cn_a_share_cash_v1_template()
    compiled_rules = compile_rule_profile(
        replace(
            base,
            portfolio={
                **dict(base.portfolio),
                "top_n": 1,
                "max_positions": 2,
            },
            execution={
                **dict(base.execution),
                "lot_size": 1,
                "slippage_bps": 0.0,
                "max_volume_fraction": 1.0,
            },
            fees_taxes={
                **dict(base.fees_taxes),
                "commission_rate": 0.0,
                "stamp_duty_rate": 0.0,
            },
        ),
        runtime_mode="long_only",
    )
    return ProductionRuntimeRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-04",
            universe=("AAA.SZ", "BBB.SZ"),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000.0,
        ),
        strategy=_StaticIntentStrategy(
            intents=(
                SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 1.0),
                SignalIntent("2024-01-03", "BBB.SZ", IntentSide.LONG, 1.0),
            )
        ),
        io_bundle=load_production_io_bundle(
            ProductionIOSourceConfig(
                price_frames={
                    "AAA.SZ": _state_sizing_price_frame("AAA.SZ", ask_volumes=(1_000.0, 10.0, 1_000.0)),
                    "BBB.SZ": _state_sizing_price_frame("BBB.SZ", ask_volumes=(1_000.0, 1_000.0, 1_000.0)),
                },
                trade_dates=["2024-01-02", "2024-01-03", "2024-01-04"],
                metadata={"source": "ledger_state_sizing_acceptance"},
            )
        ),
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1),
        compiled_rules=compiled_rules,
        analytics_policy=DefaultAnalyticsPolicy(),
        approval=ProductionRuntimeApproval(
            implementation_approved=True,
            default_entrypoint_cutover_approved=True,
            approved_by="rollout_gate",
            notes="ledger-state sizing acceptance",
        ),
        metadata={"surface": "ledger_state_sizing_acceptance"},
    )


def _make_interleaved_default_candidate_gate_request() -> ProductionRuntimeRequest:
    base = build_cn_a_share_cash_v1_template()
    compiled_rules = compile_rule_profile(
        replace(
            base,
            portfolio={
                **dict(base.portfolio),
                "top_n": 1,
                "max_positions": 2,
            },
            execution={
                **dict(base.execution),
                "lot_size": 1,
                "slippage_bps": 0.0,
                "max_volume_fraction": 1.0,
            },
            fees_taxes={
                **dict(base.fees_taxes),
                "commission_rate": 0.0,
                "stamp_duty_rate": 0.0,
            },
        ),
        runtime_mode="long_only",
    )
    return ProductionRuntimeRequest(
        run_spec=RunSpec(
            start_date="2024-01-30",
            end_date="2024-01-31",
            universe=("AAA.SZ", "BBB.SZ"),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000.0,
            sell_cash_settlement_lag=1,
        ),
        strategy=_StaticIntentStrategy(
            intents=(
                SignalIntent("2024-01-30", "AAA.SZ", IntentSide.LONG, 1.0),
                SignalIntent("2024-01-31", "AAA.SZ", IntentSide.EXIT_LONG, 1.0),
                SignalIntent("2024-01-31", "BBB.SZ", IntentSide.LONG, 1.0),
            )
        ),
        io_bundle=load_production_io_bundle(
            ProductionIOSourceConfig(
                price_frames={
                    "AAA.SZ": _month_end_gate_price_frame("AAA.SZ", ask_volumes=(1_000.0, 10.0, 1_000.0, 1_000.0)),
                    "BBB.SZ": _month_end_gate_price_frame(
                        "BBB.SZ",
                        ask_volumes=(1_000.0, 1_000.0, 1_000.0, 1_000.0),
                        price=11.0,
                    ),
                },
                trade_dates=["2024-01-30", "2024-01-31", "2024-02-01", "2024-02-02"],
                metadata={"source": "interleaved_default_candidate_gate"},
            )
        ),
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1),
        compiled_rules=compiled_rules,
        analytics_policy=DefaultAnalyticsPolicy(),
        approval=ProductionRuntimeApproval(
            implementation_approved=True,
            default_entrypoint_cutover_approved=True,
            approved_by="rollout_gate",
            notes="interleaved default-candidate gate",
        ),
        metadata={"surface": "interleaved_default_candidate_gate"},
    )


def _state_sizing_price_frame(symbol: str, *, ask_volumes: tuple[float, float, float]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": [symbol, symbol, symbol],
            "open": [10.0, 10.0, 10.0],
            "close": [10.0, 10.0, 10.0],
            "ask_price": [10.0, 10.0, 10.0],
            "bid_price": [10.0, 10.0, 10.0],
            "ask_volume": list(ask_volumes),
            "bid_volume": [1_000.0, 1_000.0, 1_000.0],
            "volume": [1_000.0, 1_000.0, 1_000.0],
            "is_suspended": [False, False, False],
            "is_limit_up": [False, False, False],
            "is_limit_down": [False, False, False],
        }
    )


def _month_end_gate_price_frame(
    symbol: str,
    *,
    ask_volumes: tuple[float, float, float, float],
    price: float = 10.0,
) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-30", "2024-01-31", "2024-02-01", "2024-02-02"]),
            "stock_code": [symbol, symbol, symbol, symbol],
            "open": [price, price, price, price],
            "close": [price, price, price, price],
            "ask_price": [price, price, price, price],
            "bid_price": [price, price, price, price],
            "ask_volume": list(ask_volumes),
            "bid_volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
            "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
            "is_suspended": [False, False, False, False],
            "is_limit_up": [False, False, False, False],
            "is_limit_down": [False, False, False, False],
        }
    )


def test_production_io_bundle_normalizes_trade_dates_and_actions() -> None:
    bundle = _make_io_bundle()

    assert bundle.market_data_snapshot.symbol_count == 1
    assert bundle.market_data_snapshot.trade_date_count == 3
    assert bundle.market_data_snapshot.corporate_action_count == 1
    assert bundle.market_data_snapshot.market_data.calendar.trade_dates == (
        "2024-01-02",
        "2024-01-03",
        "2024-01-04",
    )


def test_production_request_builder_builds_engine_request_when_inputs_complete() -> None:
    request = _make_request()
    draft = build_production_request_draft(
        payload=request_to_draft_input(request),
    )

    assert draft.status == "ready"
    assert draft.engine_request is not None
    assert draft.callable_entrypoint.endswith("build_production_request_draft")
    assert draft.evidence["production_runtime_surface"] == "callable_with_explicit_approval"


def test_run_production_runtime_requires_explicit_approval() -> None:
    request = _make_request()
    blocked = replace(request, approval=ProductionRuntimeApproval())

    with pytest.raises(PermissionError, match="implementation approval"):
        run_production_runtime(blocked)


def test_run_production_runtime_requires_default_entrypoint_cutover_approval() -> None:
    request = _make_request()
    blocked = replace(
        request,
        approval=ProductionRuntimeApproval(
            implementation_approved=True,
            default_entrypoint_cutover_approved=False,
            approved_by="rollout_gate",
        ),
    )

    with pytest.raises(PermissionError, match="default entrypoint cutover approval"):
        run_production_runtime(blocked)


def test_run_production_runtime_returns_result_and_observability() -> None:
    result = run_production_runtime(_make_request())

    assert result.runtime_surface == "production_runtime_surface"
    assert result.default_entrypoint_surface == "default_entrypoint_surface_open"
    assert result.run_result.run_id.startswith("engine_v2_interleaved:")
    assert result.engine_request.metadata["production_runner_mode"] == PRODUCTION_RUNNER_MODE_INTERLEAVED
    assert result.engine_request.metadata["production_runner_mode_default"] == PRODUCTION_RUNNER_MODE_DEFAULT
    assert result.engine_request.metadata["production_runner_mode_rollout_stage"] == "default"
    assert (
        result.engine_request.metadata["production_runner_mode_sizing_semantics"]
        == "daily_ledger_state_sizing"
    )
    assert len(result.run_result.intents) == 1
    assert len(result.run_result.orders) == 1
    assert result.run_result.diagnostics["intent_count"] == 1
    assert result.run_result.diagnostics["intent_side_counts"] == {"long": 1}
    assert result.observability.runtime_status == "ok"
    assert result.observability.rollback_ready is True
    assert result.observability.audit_artifacts["intent_count"] == len(result.run_result.intents)
    assert result.observability.audit_artifacts["runner_mode"] == PRODUCTION_RUNNER_MODE_INTERLEAVED
    assert result.observability.audit_artifacts["runner_mode_default"] == PRODUCTION_RUNNER_MODE_DEFAULT
    assert result.observability.audit_artifacts["runner_mode_rollout_stage"] == "default"
    assert result.observability.audit_artifacts["runner_mode_sizing_semantics"] == "daily_ledger_state_sizing"
    assert result.observability.audit_artifacts["intent_side_counts"] == {"long": 1}
    assert result.observability.audit_artifacts["order_count"] == len(result.run_result.orders)


def test_runner_mode_decision_contract_marks_interleaved_as_default_with_batch_rollback() -> None:
    default_decision = describe_runner_mode_decision()
    batch_decision = describe_runner_mode_decision(PRODUCTION_RUNNER_MODE_BATCH)
    interleaved_decision = describe_runner_mode_decision(PRODUCTION_RUNNER_MODE_INTERLEAVED)

    assert default_decision == {
        "runner_mode": PRODUCTION_RUNNER_MODE_INTERLEAVED,
        "default_runner_mode": PRODUCTION_RUNNER_MODE_DEFAULT,
        "is_default": True,
        "rollout_stage": "default",
        "sizing_semantics": "daily_ledger_state_sizing",
        "switch_policy": "approved_default_with_batch_rollback",
    }
    assert batch_decision == {
        "runner_mode": PRODUCTION_RUNNER_MODE_BATCH,
        "default_runner_mode": PRODUCTION_RUNNER_MODE_DEFAULT,
        "is_default": False,
        "rollout_stage": "explicit_rollback_diagnostic",
        "sizing_semantics": "single_pass_full_window_portfolio_build",
        "switch_policy": "available_via_RUN_V2_RUNNER_MODE_batch_or_config_for_rollback",
    }
    assert interleaved_decision == {
        "runner_mode": PRODUCTION_RUNNER_MODE_INTERLEAVED,
        "default_runner_mode": PRODUCTION_RUNNER_MODE_DEFAULT,
        "is_default": True,
        "rollout_stage": "default",
        "sizing_semantics": "daily_ledger_state_sizing",
        "switch_policy": "approved_default_with_batch_rollback",
    }


def test_run_production_runtime_supports_explicit_batch_rollback_runner_mode() -> None:
    request = replace(_make_request(), runner_mode=PRODUCTION_RUNNER_MODE_BATCH)

    result = run_production_runtime(request)

    assert result.run_result.run_id.startswith("engine_v2:")
    assert result.engine_request.metadata["production_runner_mode"] == PRODUCTION_RUNNER_MODE_BATCH
    assert result.engine_request.metadata["production_runner_mode_default"] == PRODUCTION_RUNNER_MODE_DEFAULT
    assert result.engine_request.metadata["production_runner_mode_rollout_stage"] == "explicit_rollback_diagnostic"
    assert (
        result.engine_request.metadata["production_runner_mode_sizing_semantics"]
        == "single_pass_full_window_portfolio_build"
    )
    assert result.observability.audit_artifacts["runner_mode"] == PRODUCTION_RUNNER_MODE_BATCH
    assert result.observability.audit_artifacts["runner_mode_default"] == PRODUCTION_RUNNER_MODE_DEFAULT
    assert result.observability.audit_artifacts["runner_mode_rollout_stage"] == "explicit_rollback_diagnostic"
    assert (
        result.observability.audit_artifacts["runner_mode_sizing_semantics"]
        == "single_pass_full_window_portfolio_build"
    )
    assert len(result.run_result.orders) == 1
    assert len(result.run_result.fills) == 1


def test_interleaved_production_runtime_feeds_prior_ledger_state_into_next_day_sizing() -> None:
    request = _make_ledger_state_sizing_request()

    batch = run_production_runtime(replace(request, runner_mode=PRODUCTION_RUNNER_MODE_BATCH))
    interleaved = run_production_runtime(replace(request, runner_mode=PRODUCTION_RUNNER_MODE_INTERLEAVED))

    assert [(order.symbol, order.quantity) for order in batch.run_result.orders] == [
        ("AAA.SZ", pytest.approx(50.0)),
        ("BBB.SZ", pytest.approx(50.0)),
    ]
    assert [order.symbol for order in interleaved.run_result.orders] == ["AAA.SZ", "BBB.SZ"]
    assert [fill.symbol for fill in interleaved.run_result.fills] == ["AAA.SZ", "BBB.SZ"]
    assert interleaved.run_result.fills[0].quantity == pytest.approx(10.0)
    assert interleaved.run_result.fills[1].quantity == pytest.approx(50.0)

    batch_bbb_order = batch.run_result.orders[1]
    assert batch_bbb_order.metadata["sizing_settled_cash_before"] == pytest.approx(500.0)
    assert batch_bbb_order.metadata["sizing_buying_power_before"] == pytest.approx(500.0)

    interleaved_bbb_order = interleaved.run_result.orders[1]
    assert interleaved_bbb_order.metadata["sizing_settled_cash_before"] == pytest.approx(900.0)
    assert interleaved_bbb_order.metadata["sizing_pending_proceeds_before"] == pytest.approx(0.0)
    assert interleaved_bbb_order.metadata["sizing_buying_power_before"] == pytest.approx(900.0)
    assert interleaved_bbb_order.metadata["active_position_count_before"] == 1


def test_interleaved_default_candidate_gate_covers_month_end_execution_settlement_and_state_sizing() -> None:
    request = _make_interleaved_default_candidate_gate_request()

    batch = run_production_runtime(replace(request, runner_mode=PRODUCTION_RUNNER_MODE_BATCH))
    interleaved = run_production_runtime(replace(request, runner_mode=PRODUCTION_RUNNER_MODE_INTERLEAVED))

    assert batch.run_result.request.run_spec.end_date == "2024-01-31"
    assert interleaved.run_result.request.run_spec.end_date == "2024-01-31"
    assert [order.symbol for order in interleaved.run_result.orders] == ["AAA.SZ", "AAA.SZ", "BBB.SZ"]

    post_window_fills = [
        fill
        for fill in interleaved.run_result.fills
        if fill.trade_date == "2024-02-01"
    ]
    assert [(fill.symbol, fill.side, fill.quantity) for fill in post_window_fills] == [
        ("BBB.SZ", ExecutionSide.BUY, pytest.approx(45.0)),
    ]
    signal_close_fills = [
        fill
        for fill in interleaved.run_result.fills
        if fill.trade_date == "2024-01-31" and fill.side is ExecutionSide.SELL
    ]
    assert [(fill.symbol, fill.quantity, fill.metadata["execution_timing"]) for fill in signal_close_fills] == [
        ("AAA.SZ", pytest.approx(10.0), "signal_close"),
    ]

    bbb_order = interleaved.run_result.orders[2]
    assert bbb_order.symbol == "BBB.SZ"
    assert bbb_order.metadata["sizing_cash_date"] == "2024-02-01"
    assert bbb_order.metadata["sizing_settled_cash_before"] == pytest.approx(1_000.0)
    assert bbb_order.metadata["sizing_pending_proceeds_before"] == pytest.approx(0.0)
    assert bbb_order.metadata["sizing_buying_power_before"] == pytest.approx(1_000.0)
    assert bbb_order.metadata["active_position_count_before"] == 0

    ledger_by_date = {snapshot.trade_date: snapshot for snapshot in interleaved.run_result.ledger}
    assert tuple(ledger_by_date) == ("2024-01-30", "2024-01-31", "2024-02-01")
    assert ledger_by_date["2024-01-31"].pending_proceeds == pytest.approx(100.0)
    assert ledger_by_date["2024-02-01"].pending_proceeds == pytest.approx(0.0)
    assert ledger_by_date["2024-02-01"].cash == pytest.approx(505.0)
    assert interleaved.observability.audit_artifacts["interleaved_prefix_evaluation_refresh_count"] >= 2
    assert interleaved.observability.audit_artifacts["interleaved_prefix_evaluation_reuse_count"] >= 0


def test_run_production_runtime_rejects_invalid_runner_mode() -> None:
    request = replace(_make_request(), runner_mode="legacy")

    with pytest.raises(ValueError, match="runner_mode"):
        run_production_runtime(request)


def test_run_production_runtime_supports_compiled_rule_runtime_bundle_entry() -> None:
    result = run_production_runtime(_make_compiled_rule_request())

    assert result.runtime_surface == "production_runtime_surface"
    assert len(result.run_result.orders) == 1
    assert result.engine_request.metadata["rules_entry_surface"] == "compiled_rule_runtime_bundle"
    assert result.engine_request.metadata["compiled_rule_template_id"] == "cn_a_share_cash_v1"


def test_margin_template_runtime_enables_leveraged_buying_power() -> None:
    result = run_production_runtime(_make_margin_request())

    assert len(result.run_result.orders) == 1
    assert result.run_result.orders[0].quantity > 10.0
    assert result.run_result.ledger[-1].margin_loan > 0.0
    assert result.engine_request.metadata["compiled_rule_template_id"] == "cn_a_share_margin_v1"


def test_margin_short_template_runtime_supports_short_side_execution() -> None:
    result = run_production_runtime(_make_margin_short_request())

    assert len(result.run_result.orders) == 1
    assert result.run_result.orders[0].side.value == "short_sell"
    assert result.run_result.fills[0].side.value == "short_sell"
    assert result.engine_request.metadata["compiled_rule_template_id"] == "cn_a_share_margin_short_v1"


def test_default_web_and_ai_entrypoints_share_same_runtime_chain() -> None:
    request = _make_request()

    default_result = run_default_engine_entrypoint(request)
    web_result = run_web_runtime(request)
    ai_result = run_ai_runtime(request)

    assert default_result.run_result.run_id == web_result.run_result.run_id
    assert web_result.run_result.run_id == ai_result.run_result.run_id


def test_describe_production_rollout_implementation_reports_ready_state() -> None:
    manifest = describe_production_rollout_implementation().to_manifest()

    assert manifest["rollout_gate"] == "ready"
    assert manifest["production_runtime_status"] == "callable_with_explicit_approval"
    assert manifest["default_entrypoint_status"] == "callable_with_cutover_approval"
    assert manifest["production_io_status"] == "implemented_in_repo_local_runtime"
    assert manifest["calendar_corporate_action_status"] == "implemented_in_repo_local_runtime"
    assert manifest["broker_rule_profile_status"] == "implemented_in_repo_local_runtime"
    assert manifest["observability_status"] == "implemented_in_repo_local_runtime"
    assert manifest["interleaved_default_switch_status"] == "approved_applied"
    assert (
        manifest["interleaved_default_switch_approval_evidence"]["approval_status"]
        == "approved"
    )
    assert "production_runtime_surface" in manifest["callable_surfaces"]
    assert "default_entrypoint_surface" in manifest["callable_surfaces"]


def test_interleaved_default_switch_approval_evidence_marks_default_applied_with_batch_rollback() -> None:
    evidence = describe_interleaved_default_switch_approval_evidence()
    manifest = evidence.to_manifest()

    assert manifest["surface"] == "interleaved_default_switch_approval_evidence"
    assert manifest["status"] == "approved_applied"
    assert manifest["approval_status"] == "approved"
    assert manifest["current_default_runner_mode"] == PRODUCTION_RUNNER_MODE_INTERLEAVED
    assert manifest["target_default_runner_mode"] == PRODUCTION_RUNNER_MODE_INTERLEAVED
    assert manifest["default_switch_applied"] is True
    assert manifest["target_config_key"] == "run.v2_runner_mode"
    assert manifest["target_env_override"] == "RUN_V2_RUNNER_MODE"
    assert manifest["current_runner_mode_decision"]["rollout_stage"] == "default"
    assert manifest["target_runner_mode_decision"]["rollout_stage"] == "default"
    assert "interleaved_default_candidate_gate_passed" in manifest["prerequisite_gates"]
    assert "runner_mode_product_decision_contract_passed" in manifest["prerequisite_gates"]
    assert "root_ai_validation_web_interleaved_smoke_passed" in manifest["prerequisite_gates"]
    assert "accept_daily_ledger_state_sizing_as_v2_canonical_runner_semantics" in (
        manifest["required_acceptance_statements"]
    )
    assert "do_not_change_config_v2_runner_mode_default_to_interleaved" not in manifest["blocked_actions"]
    assert "do_not_remove_batch_runner_mode" in manifest["blocked_actions"]
    assert manifest["rollback_policy"] == (
        "set RUN_V2_RUNNER_MODE=batch or restore run.v2_runner_mode=batch"
    )


def test_rollout_observability_marks_rejection_and_cash_gap_alerts() -> None:
    request = _make_request()
    result = run_production_runtime(request)
    augmented = replace(
        result.run_result,
        fills=result.run_result.fills
        + (
            Fill(
                fill_id="forced-closeout-fill",
                order_id="forced-closeout-order",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=1.0,
                price=10.2,
                gross_amount=10.2,
                metadata={"closeout_cash_gap_before": 12.0},
            ),
        ),
        rejections=result.run_result.rejections
        + (
            OrderRejection(
                rejection_id="rejection-1",
                order_id="order-1",
                stage="execution",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                requested_quantity=100.0,
                reason_code="mock_rejection",
                message="mock rejection",
            ),
        ),
    )

    from engine_v2.adapters.production.runtime import build_rollout_observability

    observability = build_rollout_observability(
        run_result=augmented,
        broker_rule_profile=request.compiled_rules.broker_rule_profile,
    )

    assert observability.ledger_cash_drift_detected is True
    assert "rollback_required_alert" in observability.alert_surfaces
    assert "data_quality_alert" in observability.alert_surfaces
    assert observability.audit_artifacts["rejection_count"] == len(augmented.rejections)


def test_default_web_and_ai_entrypoints_return_same_observability_snapshot() -> None:
    request = _make_request()

    default_result = run_default_engine_entrypoint(request)
    web_result = run_web_runtime(request)
    ai_result = run_ai_runtime(request)

    assert default_result.observability.to_manifest() == web_result.observability.to_manifest()
    assert web_result.observability.to_manifest() == ai_result.observability.to_manifest()


def request_to_draft_input(request: ProductionRuntimeRequest):
    from engine_v2.adapters import ProductionRequestDraftInput

    return ProductionRequestDraftInput(
        run_spec=request.run_spec,
        strategy=request.strategy,
        market_data=request.io_bundle.market_data_snapshot.market_data,
        portfolio_policy=request.portfolio_policy,
        compiled_rules=request.compiled_rules,
        analytics_policy=request.analytics_policy,
        runner_mode=request.runner_mode,
        metadata=request.metadata,
    )
