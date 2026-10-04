"""Failure publication helper for backtest sessions."""

from __future__ import annotations

from contextlib import nullcontext
from typing import Callable

from backtest.artifacts import OutputRunLockTimeout


def record_unhandled_session_failure(
    ctx,
    exc: Exception,
    *,
    stage: str,
    read_status: Callable[[object], str | None],
    write_failed: Callable[..., dict],
    session_lock: Callable[[object], object],
) -> None:
    if read_status(getattr(ctx, "meta", None)) in {"failed", "error"}:
        return
    detail = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
    reason = f"{stage}: {detail}"
    try:
        ctx.logger.exception("backtest_session_failed run_id=%s stage=%s error=%s", ctx.run_id, stage, detail)
    except Exception:
        pass
    ctx.raw_print(f"[ERROR] 回测失败 [{stage}]: {detail}")
    ctx.raw_print(f"详情见日志: {ctx.tag_log_path}")
    event_logger = getattr(ctx, "event_logger", None)
    if event_logger is not None:
        try:
            event_logger.emit("run_failed", stage=stage, status="failed", error_type=type(exc).__name__, error=str(exc))
        except Exception:
            pass
    try:
        failure_lock = nullcontext() if isinstance(exc, OutputRunLockTimeout) else session_lock(ctx)
        with failure_lock:
            ctx.meta = write_failed(ctx, reason=reason, strategy_meta=ctx.strategy_spec, risk_cfg=ctx.risk_cfg)
    except Exception:
        try:
            ctx.logger.exception("backtest_session_failure_metadata_failed run_id=%s stage=%s", ctx.run_id, stage)
        except Exception:
            pass
    emit_summary = getattr(getattr(ctx, "warn_collector", None), "emit_summary", None)
    if callable(emit_summary):
        emit_summary(ctx.raw_print)


__all__ = ["record_unhandled_session_failure"]
