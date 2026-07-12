from __future__ import annotations

import time
from typing import Any
from core.run_events import build_run_event_snapshot
from core.run_metadata import build_run_metadata, write_run_metadata

from .runtime import RuntimeContext
from .run_protocol_artifacts import write_artifact_manifest, write_completed_run_protocol_artifacts


def read_session_meta_extra(meta: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(meta, dict):
        return {}
    extra = meta.get("extra")
    return extra if isinstance(extra, dict) else {}


def read_session_meta_status(meta: dict[str, Any] | None, *, default: str = "") -> str:
    return str(read_session_meta_extra(meta).get("status") or default)


def read_session_meta_reason(meta: dict[str, Any] | None, *, default: str = "backtest_failed") -> str:
    return str(read_session_meta_extra(meta).get("reason") or default)


def _runtime_cache_diagnostics(ctx: RuntimeContext) -> dict[str, Any] | None:
    runtime_cache = getattr(ctx, "runtime_cache", None)
    snapshot_fn = getattr(runtime_cache, "diagnostics_snapshot", None)
    if callable(snapshot_fn):
        try:
            snapshot = snapshot_fn()
        except Exception:
            return None
        return snapshot if isinstance(snapshot, dict) else None
    diagnostics = getattr(runtime_cache, "diagnostics", None)
    snapshot_fn = getattr(diagnostics, "snapshot", None)
    if callable(snapshot_fn):
        try:
            snapshot = snapshot_fn()
        except Exception:
            return None
        return snapshot if isinstance(snapshot, dict) else None
    return None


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


def _log_metadata_warning(ctx: RuntimeContext, message: str, *args: Any) -> None:
    warning = getattr(getattr(ctx, "logger", None), "warning", None)
    if callable(warning):
        warning(message, *args)


def _ensure_session_metadata(
    ctx: RuntimeContext,
    *,
    strategy_meta,
    risk_cfg,
) -> dict[str, Any]:
    if isinstance(ctx.meta, dict):
        return ctx.meta

    meta = build_run_metadata(
        ctx.cfg,
        run_id=ctx.run_id,
        start_time=ctx.cfg.backtest.start_time,
        end_time=ctx.cfg.backtest.end_time,
        fast_pipeline=ctx.cfg.run.fast_pipeline,
        strategy_module=ctx.cfg.strategy.module,
        strategy_meta=strategy_meta,
        execution_policy=ctx.execution_policy,
        risk_cfg=risk_cfg,
        extra={"status": "running"},
    )
    universe = _universe_snapshot(ctx)
    if universe:
        meta["universe"] = universe
    ctx.meta = meta
    return meta


def write_running_metadata(
    ctx: RuntimeContext,
    *,
    strategy_meta,
    risk_cfg=None,
) -> dict[str, Any]:
    meta = _ensure_session_metadata(
        ctx,
        strategy_meta=strategy_meta,
        risk_cfg=risk_cfg,
    )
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
) -> dict[str, Any]:
    meta = _ensure_session_metadata(
        ctx,
        strategy_meta=strategy_meta,
        risk_cfg=risk_cfg,
    )
    extra = dict(meta.get("extra") or {})
    extra["status"] = "failed"
    extra["reason"] = reason
    extra.pop("stage_timings_sec", None)
    meta["extra"] = extra
    meta["duration_sec"] = float(time.time() - ctx.start_ts)
    write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
    ctx.meta = meta
    return meta


def write_completed_metadata(
    ctx: RuntimeContext,
    *,
    result: object | None,
    strategy_meta=None,
    risk_cfg=None,
) -> dict[str, Any]:
    meta = _ensure_session_metadata(
        ctx,
        strategy_meta=strategy_meta,
        risk_cfg=risk_cfg,
    )
    extra = dict(meta.get("extra") or {})
    extra["status"] = "completed"
    extra.pop("reason", None)
    stage_timings_fn = getattr(result, "stage_timings_or_empty", None)
    stage_timings = stage_timings_fn() if callable(stage_timings_fn) else {}
    if stage_timings:
        extra["stage_timings_sec"] = stage_timings
    else:
        extra.pop("stage_timings_sec", None)
    runtime_cache = _runtime_cache_diagnostics(ctx)
    if runtime_cache:
        extra["runtime_cache"] = runtime_cache
    else:
        extra.pop("runtime_cache", None)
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
    protocol_paths: dict[str, Any] = {}
    if getattr(ctx, "cfg", None) is not None:
        try:
            protocol_paths = write_completed_run_protocol_artifacts(
                ctx,
                meta=meta,
                result=result,
            )
        except Exception as exc:
            _log_metadata_warning(ctx, "run_protocol_artifacts_failed run_id=%s error=%s", ctx.run_id, exc)
    write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
    if protocol_paths:
        try:
            write_artifact_manifest(ctx, paths=protocol_paths)
        except Exception as exc:
            _log_metadata_warning(ctx, "artifact_manifest_write_failed run_id=%s error=%s", ctx.run_id, exc)
    ctx.meta = meta
    return meta


__all__ = [
    "read_session_meta_extra",
    "read_session_meta_reason",
    "read_session_meta_status",
    "write_completed_metadata",
    "write_failed_metadata",
    "write_running_metadata",
]
