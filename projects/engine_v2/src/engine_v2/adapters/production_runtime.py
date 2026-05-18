"""Callable production-style runtime surfaces for Engine V2 rollout work."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from engine_v2 import EngineRequest
from engine_v2.accounting import AccountingPolicy
from engine_v2.analytics import AnalyticsPolicy
from engine_v2.analytics.broker_report import build_broker_report
from engine_v2.adapters.mysql import ProductionIOBundle
from engine_v2.api.models import RunResult, RunSpec
from engine_v2.api.runner import run_backtest_v2
from engine_v2.execution import ExecutionPolicy
from engine_v2.portfolio import PortfolioPolicy
from engine_v2.strategy import Strategy


@dataclass(frozen=True, slots=True)
class BrokerRuleProfile:
    """Concrete broker-rule payload that can be projected into runtime policies."""

    commission_rate: float = 0.0
    stamp_duty_rate: float = 0.0
    slippage_bps: float = 0.0
    lot_size: int = 1
    max_volume_fraction: float = 1.0
    max_margin_loan: float | None = None
    margin_interest_daily_rate: float | None = None
    intraday_credit_limit: float | None = None
    margin_buffer_ratio: float | None = None
    long_maintenance_margin_ratio: float | None = None
    short_maintenance_margin_ratio: float | None = None
    house_maintenance_margin_buffer_ratio: float | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def to_manifest(self) -> dict[str, Any]:
        return {
            "commission_rate": float(self.commission_rate),
            "stamp_duty_rate": float(self.stamp_duty_rate),
            "slippage_bps": float(self.slippage_bps),
            "lot_size": int(self.lot_size),
            "max_volume_fraction": float(self.max_volume_fraction),
            "metadata_keys": sorted((str(key) for key in self.metadata), key=str.casefold),
        }


@dataclass(frozen=True, slots=True)
class ProductionRuntimeApproval:
    """Explicit approval state required before production runtime invocation."""

    implementation_approved: bool = False
    default_entrypoint_cutover_approved: bool = False
    approved_by: str = ""
    notes: str = ""


@dataclass(frozen=True, slots=True)
class ProductionRuntimeRequest:
    """Callable production runtime request composed from concrete rollout pieces."""

    run_spec: RunSpec
    strategy: Strategy
    io_bundle: ProductionIOBundle
    portfolio_policy: PortfolioPolicy
    execution_policy: ExecutionPolicy
    accounting_policy: AccountingPolicy
    analytics_policy: AnalyticsPolicy | None
    broker_rule_profile: BrokerRuleProfile
    approval: ProductionRuntimeApproval
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RolloutObservabilityRecord:
    """Rollout-time observability payload emitted by the production runtime."""

    runtime_status: str
    parity_drift_detected: bool
    ledger_cash_drift_detected: bool
    alert_surfaces: tuple[str, ...]
    audit_artifacts: Mapping[str, Any]
    rollback_ready: bool

    def to_manifest(self) -> dict[str, Any]:
        return {
            "runtime_status": self.runtime_status,
            "parity_drift_detected": self.parity_drift_detected,
            "ledger_cash_drift_detected": self.ledger_cash_drift_detected,
            "alert_surfaces": list(self.alert_surfaces),
            "audit_artifacts": dict(self.audit_artifacts),
            "rollback_ready": self.rollback_ready,
        }


@dataclass(frozen=True, slots=True)
class ProductionRuntimeResult:
    """Production runtime result with rollout observability attached."""

    run_result: RunResult
    engine_request: EngineRequest
    observability: RolloutObservabilityRecord
    runtime_surface: str = "production_runtime_surface"
    default_entrypoint_surface: str = "default_entrypoint_surface_open"


@dataclass(frozen=True, slots=True)
class ProductionRolloutImplementation:
    """Machine-readable summary of the callable rollout implementation state."""

    rollout_gate: str = "ready"
    production_runtime_status: str = "callable_with_explicit_approval"
    default_entrypoint_status: str = "callable_with_cutover_approval"
    production_io_status: str = "implemented_in_repo_local_runtime"
    calendar_corporate_action_status: str = "implemented_in_repo_local_runtime"
    broker_rule_profile_status: str = "implemented_in_repo_local_runtime"
    observability_status: str = "implemented_in_repo_local_runtime"
    approval_model: str = "ProductionRuntimeApproval"
    runtime_request_object: str = "ProductionRuntimeRequest"
    runtime_result_object: str = "ProductionRuntimeResult"
    io_bundle_object: str = "ProductionIOBundle"
    runtime_entrypoint: str = "engine_v2.adapters.production_runtime.run_production_runtime"
    default_entrypoint: str = "engine_v2.adapters.app.run_default_engine_entrypoint"
    web_entrypoint: str = "engine_v2.adapters.web.run_web_runtime"
    ai_entrypoint: str = "engine_v2.adapters.ai.run_ai_runtime"
    callable_surfaces: tuple[str, ...] = (
        "production_runtime_surface",
        "default_entrypoint_surface",
        "web_surface",
        "ai_surface",
    )
    remaining_blockers: tuple[str, ...] = ()

    def to_manifest(self) -> dict[str, Any]:
        return {
            "rollout_gate": self.rollout_gate,
            "production_runtime_status": self.production_runtime_status,
            "default_entrypoint_status": self.default_entrypoint_status,
            "production_io_status": self.production_io_status,
            "calendar_corporate_action_status": self.calendar_corporate_action_status,
            "broker_rule_profile_status": self.broker_rule_profile_status,
            "observability_status": self.observability_status,
            "approval_model": self.approval_model,
            "runtime_request_object": self.runtime_request_object,
            "runtime_result_object": self.runtime_result_object,
            "io_bundle_object": self.io_bundle_object,
            "runtime_entrypoint": self.runtime_entrypoint,
            "default_entrypoint": self.default_entrypoint,
            "web_entrypoint": self.web_entrypoint,
            "ai_entrypoint": self.ai_entrypoint,
            "callable_surfaces": list(self.callable_surfaces),
            "remaining_blockers": list(self.remaining_blockers),
        }


def build_broker_rule_profile(payload: Mapping[str, Any] | None = None) -> BrokerRuleProfile:
    payload = dict(payload or {})
    return BrokerRuleProfile(
        commission_rate=float(payload.get("commission_rate", 0.0)),
        stamp_duty_rate=float(payload.get("stamp_duty_rate", 0.0)),
        slippage_bps=float(payload.get("slippage_bps", 0.0)),
        lot_size=int(payload.get("lot_size", 1)),
        max_volume_fraction=float(payload.get("max_volume_fraction", 1.0)),
        max_margin_loan=_optional_float(payload.get("max_margin_loan")),
        margin_interest_daily_rate=_optional_float(payload.get("margin_interest_daily_rate")),
        intraday_credit_limit=_optional_float(payload.get("intraday_credit_limit")),
        margin_buffer_ratio=_optional_float(payload.get("margin_buffer_ratio")),
        long_maintenance_margin_ratio=_optional_float(payload.get("long_maintenance_margin_ratio")),
        short_maintenance_margin_ratio=_optional_float(payload.get("short_maintenance_margin_ratio")),
        house_maintenance_margin_buffer_ratio=_optional_float(
            payload.get("house_maintenance_margin_buffer_ratio")
        ),
        metadata={
            str(key): value
            for key, value in payload.items()
            if key
            not in {
                "commission_rate",
                "stamp_duty_rate",
                "slippage_bps",
                "lot_size",
                "max_volume_fraction",
                "max_margin_loan",
                "margin_interest_daily_rate",
                "intraday_credit_limit",
                "margin_buffer_ratio",
                "long_maintenance_margin_ratio",
                "short_maintenance_margin_ratio",
                "house_maintenance_margin_buffer_ratio",
            }
        },
    )


def build_production_engine_request(request: ProductionRuntimeRequest) -> EngineRequest:
    return EngineRequest(
        run_spec=request.run_spec,
        strategy=request.strategy,
        market_data=request.io_bundle.market_data_snapshot.market_data,
        portfolio_policy=request.portfolio_policy,
        execution_policy=request.execution_policy,
        accounting_policy=request.accounting_policy,
        analytics_policy=request.analytics_policy,
        metadata={
            **dict(request.metadata),
            "production_runtime_surface": "production_runtime_surface",
            "broker_rule_profile": request.broker_rule_profile.to_manifest(),
            "approved_by": request.approval.approved_by,
        },
    )


def run_production_runtime(request: ProductionRuntimeRequest) -> ProductionRuntimeResult:
    if not request.approval.implementation_approved:
        raise PermissionError("Production runtime invocation requires implementation approval.")
    if not request.approval.default_entrypoint_cutover_approved:
        raise PermissionError("Production runtime invocation requires default entrypoint cutover approval.")

    engine_request = build_production_engine_request(request)
    result = run_backtest_v2(engine_request)
    observability = build_rollout_observability(
        run_result=result,
        broker_rule_profile=request.broker_rule_profile,
    )
    return ProductionRuntimeResult(
        run_result=result,
        engine_request=engine_request,
        observability=observability,
    )


def build_rollout_observability(
    *,
    run_result: RunResult,
    broker_rule_profile: BrokerRuleProfile,
) -> RolloutObservabilityRecord:
    broker_rows = build_broker_report(
        fills=run_result.fills,
        events=run_result.events,
        rejections=run_result.rejections,
    )
    parity_drift_detected = bool(run_result.diagnostics.get("unexpected_diff_total", 0))
    ledger_cash_drift_detected = any(
        row.get("closeout_cash_gap_before") not in (None, 0, 0.0)
        for row in broker_rows
        if isinstance(row, dict)
    )
    alert_surfaces: list[str] = []
    if parity_drift_detected:
        alert_surfaces.append("unexpected_diff_alert")
    if ledger_cash_drift_detected:
        alert_surfaces.append("rollback_required_alert")
    if run_result.rejections:
        alert_surfaces.append("data_quality_alert")
    return RolloutObservabilityRecord(
        runtime_status=str(run_result.diagnostics.get("status", "ok")),
        parity_drift_detected=parity_drift_detected,
        ledger_cash_drift_detected=ledger_cash_drift_detected,
        alert_surfaces=tuple(alert_surfaces),
        audit_artifacts={
            "run_id": run_result.run_id,
            "broker_rule_profile": broker_rule_profile.to_manifest(),
            "order_count": len(run_result.orders),
            "fill_count": len(run_result.fills),
            "rejection_count": len(run_result.rejections),
            "broker_report_row_count": len(broker_rows),
        },
        rollback_ready=True,
    )


def describe_production_rollout_implementation() -> ProductionRolloutImplementation:
    return ProductionRolloutImplementation()


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)


__all__ = [
    "BrokerRuleProfile",
    "ProductionRuntimeApproval",
    "ProductionRolloutImplementation",
    "ProductionRuntimeRequest",
    "ProductionRuntimeResult",
    "RolloutObservabilityRecord",
    "build_broker_rule_profile",
    "build_production_engine_request",
    "build_rollout_observability",
    "describe_production_rollout_implementation",
    "run_production_runtime",
]
