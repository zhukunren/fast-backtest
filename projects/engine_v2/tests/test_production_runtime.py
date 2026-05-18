from __future__ import annotations

from dataclasses import replace

import pandas as pd
import pytest

from engine_v2.accounting import LongOnlyAccountingPolicy
from engine_v2.adapters import (
    ProductionIOSourceConfig,
    describe_production_rollout_implementation,
    ProductionRuntimeApproval,
    ProductionRuntimeRequest,
    build_broker_rule_profile,
    build_production_request_draft,
    load_production_io_bundle,
    run_ai_runtime,
    run_default_engine_entrypoint,
    run_production_runtime,
    run_web_runtime,
)
from engine_v2.analytics import DefaultAnalyticsPolicy
from engine_v2.api.models import RunSpec
from engine_v2.domain import ExecutionTiming, Frequency
from engine_v2.domain.enums import ExecutionSide
from engine_v2.domain.fills import Fill
from engine_v2.domain.rejections import OrderRejection
from engine_v2.execution import LongOnlyNextOpenExecutionPolicy
from engine_v2.portfolio import TopNEqualWeightPortfolioPolicy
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
    broker_rule = build_broker_rule_profile(
        {
            "commission_rate": 0.001,
            "stamp_duty_rate": 0.001,
            "slippage_bps": 5,
            "lot_size": 1,
            "max_volume_fraction": 1.0,
        }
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
        execution_policy=LongOnlyNextOpenExecutionPolicy(),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
        broker_rule_profile=broker_rule,
        approval=ProductionRuntimeApproval(
            implementation_approved=True,
            default_entrypoint_cutover_approved=True,
            approved_by="rollout_gate",
            notes="test",
        ),
        metadata={"surface": "test"},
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
    assert len(result.run_result.orders) == 1
    assert result.observability.runtime_status == "ok"
    assert result.observability.rollback_ready is True
    assert result.observability.audit_artifacts["order_count"] == len(result.run_result.orders)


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
    assert "production_runtime_surface" in manifest["callable_surfaces"]
    assert "default_entrypoint_surface" in manifest["callable_surfaces"]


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

    from engine_v2.adapters.production_runtime import build_rollout_observability

    observability = build_rollout_observability(
        run_result=augmented,
        broker_rule_profile=request.broker_rule_profile,
    )

    assert observability.ledger_cash_drift_detected is True
    assert "rollback_required_alert" in observability.alert_surfaces
    assert "data_quality_alert" in observability.alert_surfaces
    assert observability.audit_artifacts["rejection_count"] == 1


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
        execution_policy=request.execution_policy,
        accounting_policy=request.accounting_policy,
        analytics_policy=request.analytics_policy,
        metadata=request.metadata,
    )
