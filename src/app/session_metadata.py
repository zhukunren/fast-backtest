from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal

from backtest.artifacts import (
    RELEASE_ID,
    ArtifactGenerationError,
    ArtifactSource,
    abort_pending_generation,
    artifact_source_from_output_path,
    current_pointer_path,
    has_pending_generation,
    publish_artifact_generation,
)
from backtest.artifacts.keys import DIAGNOSTICS, RUN_METADATA
from backtest.artifacts.runtime import project_run_result_artifacts
from backtest.reporting.iteration_observations import build_result_observations
from backtest.result import RunDiagnostics, RunResult
from core.runtime.events import build_run_event_snapshot
from core.runtime.metadata import build_run_metadata, write_run_metadata

from .run_protocol_artifacts import write_artifact_manifest, write_completed_run_protocol_artifacts
from .runtime import RuntimeContext

_REQUIRED_GENERATION_PROTOCOL_PATHS = ("artifact_manifest", "audit_research", "compiled_plan", "robustness")


def stage_session_result(ctx: RuntimeContext, result: RunResult) -> RunResult:
    """Stage calculation output; diagnostics and metadata join before activation."""
    prepared = ctx.prepared
    if prepared is None:
        raise ValueError("session result requires sealed preparation")
    from backtest.engines.contracts import validate_execution_artifacts
    from backtest.result import AssessPayload, CurvePayload, SinglePayload

    execution = prepared.execution
    if result.request.mode != execution.run_mode or result.request.engine_id != execution.engine_id:
        raise ValueError("session result does not match prepared execution identity")
    if execution.data_scope == "single_stock":
        if not isinstance(result.payload, SinglePayload):
            raise ValueError("single execution requires a single-stock result")
    else:
        expected_payload = CurvePayload if execution.report_kind == "curve" else AssessPayload
        if not isinstance(result.payload, expected_payload) or result.payload.engine_id != execution.engine_id:
            raise ValueError("session report does not match prepared execution")
        validate_execution_artifacts(execution, result.payload.execution)
    observed_at = time.perf_counter()
    observations = build_result_observations(result.payload)
    timings = dict(result.timings_sec)
    if bool(getattr(ctx.cfg.run, "profile_timing", False)):
        timings["iteration_observations"] = time.perf_counter() - observed_at
    result = replace(
        result,
        diagnostics=RunDiagnostics(
            values=MappingProxyType({**result.diagnostics.values, "iteration_observations": observations})
        ),
        timings_sec=MappingProxyType(timings),
    )
    if not prepared.artifact_policy.writes_outputs:
        return result
    if result.identity.run_id != ctx.run_id:
        raise ValueError("session result belongs to a different run")
    return project_run_result_artifacts(
        cfg=ctx.cfg,
        result=result,
        strategy_descriptor=prepared.strategy_descriptor,
        control=ctx.control,
        defer_publish=True,
        logger=ctx.logger,
    )


def read_session_meta_extra(meta: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(meta, dict):
        return {}
    extra = meta.get("extra")
    return extra if isinstance(extra, dict) else {}


def read_session_meta_status(meta: dict[str, Any] | None, *, default: str = "") -> str:
    return str(read_session_meta_extra(meta).get("status") or default)


def read_session_meta_reason(meta: dict[str, Any] | None, *, default: str = "backtest_failed") -> str:
    return str(read_session_meta_extra(meta).get("reason") or default)


def _run_event_snapshot(ctx: RuntimeContext) -> dict[str, Any] | None:
    return build_run_event_snapshot(getattr(ctx, "event_logger", None))


def _universe_snapshot(ctx: RuntimeContext) -> dict[str, Any] | None:
    resolution = getattr(ctx, "universe_resolution", None)
    to_dict = getattr(resolution, "to_dict", None)
    if callable(to_dict):
        try:
            payload = to_dict()
        except Exception:
            return None
        return payload if isinstance(payload, dict) else None
    return None


def _strategy_contract_snapshot(ctx: RuntimeContext) -> dict[str, Any] | None:
    descriptor = getattr(ctx, "strategy_descriptor", None)
    if descriptor is None:
        return None
    return {
        "contract_hash": descriptor.contract_hash,
        "contract": descriptor.contract.to_dict(),
        "plan": descriptor.plan.to_dict(),
        "requirements": (ctx.strategy_runtime_requirements or descriptor.requirements).to_dict(),
    }


def _log_metadata_warning(ctx: RuntimeContext, message: str, *args: Any) -> None:
    warning = getattr(getattr(ctx, "logger", None), "warning", None)
    if callable(warning):
        warning(message, *args)


def _generation_extra_sources(
    ctx: RuntimeContext, protocol_sources: dict[str, ArtifactSource]
) -> tuple[ArtifactSource, ...]:
    sources = list(protocol_sources.values())
    sources.append(
        artifact_source_from_output_path(
            ctx.cfg, Path(ctx.run_meta_dir) / f"{ctx.run_id}.json", catalog_key=RUN_METADATA
        )
    )
    diagnostic_path = getattr(ctx, "diagnostic_path", None)
    if diagnostic_path:
        sources.append(artifact_source_from_output_path(ctx.cfg, Path(diagnostic_path), catalog_key=DIAGNOSTICS))
    by_path = {source.relative_path: source for source in sources if source.path.is_file()}
    return tuple(by_path[key] for key in sorted(by_path, key=str.casefold))


def _publish_completed_generation(ctx: RuntimeContext, *, protocol_sources: dict[str, ArtifactSource]) -> None:
    output_root = Path(ctx.output_root)
    missing = [
        name
        for name in _REQUIRED_GENERATION_PROTOCOL_PATHS
        if name not in protocol_sources or not protocol_sources[name].path.is_file()
    ]
    run_meta_path = Path(ctx.run_meta_dir) / f"{ctx.run_id}.json"
    if not run_meta_path.is_file():
        missing.append("run_metadata")
    if missing:
        raise ArtifactGenerationError(
            "completed artifact generation is missing required protocol files: "
            + ", ".join(sorted(missing, key=str.casefold))
        )
    sources = _generation_extra_sources(ctx, protocol_sources)
    publish_artifact_generation(output_root, ctx.run_id, additional_artifacts=sources)


def _ensure_session_metadata(ctx: RuntimeContext, *, strategy_meta, risk_cfg) -> dict[str, Any]:
    if isinstance(ctx.meta, dict):
        return ctx.meta

    meta = build_run_metadata(
        ctx.cfg,
        run_id=ctx.run_id,
        start_time=ctx.cfg.backtest.start_time,
        end_time=ctx.cfg.backtest.end_time,
        strategy_module=ctx.cfg.strategy.module,
        strategy_meta=strategy_meta,
        execution_policy=ctx.execution_policy,
        risk_cfg=risk_cfg,
        extra={"status": "running"},
    )
    universe = _universe_snapshot(ctx)
    if universe:
        meta["universe"] = universe
    strategy_contract = _strategy_contract_snapshot(ctx)
    if strategy_contract:
        meta["strategy_contract"] = strategy_contract
    ctx.meta = meta
    return meta


def write_running_metadata(ctx: RuntimeContext, *, strategy_meta, risk_cfg=None) -> dict[str, Any]:
    meta = _ensure_session_metadata(ctx, strategy_meta=strategy_meta, risk_cfg=risk_cfg)
    extra = dict(meta.get("extra") or {})
    extra["status"] = "running"
    extra.pop("reason", None)
    extra.pop("stage_timings_sec", None)
    meta["extra"] = extra
    write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
    ctx.meta = meta
    return meta


def write_failed_metadata(
    ctx: RuntimeContext,
    *,
    reason: str,
    strategy_meta=None,
    risk_cfg=None,
    status: Literal["failed", "cancelled"] = "failed",
) -> dict[str, Any]:
    meta = _ensure_session_metadata(ctx, strategy_meta=strategy_meta, risk_cfg=risk_cfg)
    extra = dict(meta.get("extra") or {})
    extra["status"] = status
    extra["reason"] = reason
    extra.pop("stage_timings_sec", None)
    meta["extra"] = extra
    meta["duration_sec"] = float(time.time() - ctx.start_ts)
    write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
    ctx.meta = meta
    return meta


def write_completed_metadata(
    ctx: RuntimeContext, *, result: object | None, strategy_meta=None, risk_cfg=None
) -> dict[str, Any]:
    meta = _ensure_session_metadata(ctx, strategy_meta=strategy_meta, risk_cfg=risk_cfg)
    execution = getattr(ctx, "execution", None)
    if execution is not None:
        meta["execution_profile"] = execution.to_dict()
    extra = dict(meta.get("extra") or {})
    extra["status"] = "completed"
    extra.pop("reason", None)
    stage_timings = dict(getattr(result, "timings_sec", {}) or {})
    if stage_timings:
        extra["stage_timings_sec"] = stage_timings
    else:
        extra.pop("stage_timings_sec", None)
    run_events = _run_event_snapshot(ctx)
    if run_events:
        extra["run_events"] = run_events
    else:
        extra.pop("run_events", None)
    universe = _universe_snapshot(ctx)
    if universe:
        meta["universe"] = universe
    meta["extra"] = extra
    meta["duration_sec"] = float(time.time() - ctx.start_ts)
    ctx.meta = meta
    raw_output_root = getattr(ctx, "output_root", None)
    output_root = Path(raw_output_root) if raw_output_root is not None else None
    generation_pending = bool(output_root is not None and has_pending_generation(output_root, ctx.run_id))
    if generation_pending:
        meta["artifact_generation"] = {
            "release_id": RELEASE_ID,
            "generation_id": ctx.run_id,
            "current_pointer_path": str(current_pointer_path(output_root)),
            "publication_protocol": "manifest_ready_current",
        }
    protocol_sources: dict[str, ArtifactSource] = {}
    protocol_error: Exception | None = None
    if getattr(ctx, "cfg", None) is not None:
        try:
            protocol_sources = write_completed_run_protocol_artifacts(ctx, meta=meta, result=result)
        except Exception as exc:
            protocol_error = exc
            _log_metadata_warning(ctx, "run_protocol_artifacts_failed run_id=%s error=%s", ctx.run_id, exc)
    write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
    if protocol_sources:
        try:
            write_artifact_manifest(
                ctx,
                paths={name: source.path for name, source in protocol_sources.items()},
                require_complete=generation_pending,
            )
        except Exception as exc:
            protocol_error = exc
            _log_metadata_warning(ctx, "artifact_manifest_write_failed run_id=%s error=%s", ctx.run_id, exc)
    if generation_pending:
        if protocol_error is not None:
            abort_pending_generation(output_root, ctx.run_id)
            raise ArtifactGenerationError(
                f"required protocol artifacts failed before generation publication: {protocol_error}"
            ) from protocol_error
        try:
            _publish_completed_generation(ctx, protocol_sources=protocol_sources)
        except Exception:
            abort_pending_generation(output_root, ctx.run_id)
            raise
    ctx.meta = meta
    return meta


def write_completed_metadata_or_fail(
    ctx: RuntimeContext, *, result: object | None, strategy_meta=None, risk_cfg=None
) -> dict[str, Any]:
    try:
        return write_completed_metadata(ctx, result=result, strategy_meta=strategy_meta, risk_cfg=risk_cfg)
    except Exception as exc:
        try:
            ctx.logger.exception("artifact_generation_publish_failed run_id=%s", ctx.run_id)
        except Exception as report_error:
            exc.add_note(f"publication failure logging failed: {report_error}")
        try:
            ctx.meta = write_failed_metadata(
                ctx, reason=f"artifact_generation: {exc}", strategy_meta=strategy_meta, risk_cfg=risk_cfg
            )
        except Exception as report_error:
            exc.add_note(f"publication failure metadata reporting failed: {report_error}")
        event_logger = getattr(ctx, "event_logger", None)
        if event_logger is not None:
            try:
                event_logger.emit(
                    "run_failed",
                    stage="artifact_generation",
                    status="failed",
                    error_type=type(exc).__name__,
                    error=str(exc),
                )
            except Exception as report_error:
                exc.add_note(f"publication failure event reporting failed: {report_error}")
        raise


__all__ = [
    "read_session_meta_extra",
    "read_session_meta_reason",
    "read_session_meta_status",
    "stage_session_result",
    "write_completed_metadata",
    "write_completed_metadata_or_fail",
    "write_failed_metadata",
    "write_running_metadata",
]
