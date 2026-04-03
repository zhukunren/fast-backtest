from __future__ import annotations

import time
from typing import Any

from backtest.results import PortfolioRunResult
from core.run_metadata import build_run_metadata, write_run_metadata

from .runtime import RuntimeContext


def read_session_meta_extra(meta: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(meta, dict):
        return {}
    extra = meta.get("extra")
    return extra if isinstance(extra, dict) else {}


def read_session_meta_status(meta: dict[str, Any] | None, *, default: str = "") -> str:
    return str(read_session_meta_extra(meta).get("status") or default)


def read_session_meta_reason(meta: dict[str, Any] | None, *, default: str = "backtest_failed") -> str:
    return str(read_session_meta_extra(meta).get("reason") or default)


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
    result: PortfolioRunResult | None,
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
    stage_timings = result.stage_timings_or_empty() if isinstance(result, PortfolioRunResult) else {}
    if stage_timings:
        extra["stage_timings_sec"] = stage_timings
    else:
        extra.pop("stage_timings_sec", None)
    meta["extra"] = extra
    meta["duration_sec"] = float(time.time() - ctx.start_ts)
    write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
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
