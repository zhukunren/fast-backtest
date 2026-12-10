"""Failure publication helper for backtest sessions."""

from __future__ import annotations

from contextlib import AbstractContextManager, nullcontext
from typing import TYPE_CHECKING, Any, Callable

from backtest.artifacts import OutputRunLockTimeout

if TYPE_CHECKING:
    from .runtime import RuntimeContext


def record_unhandled_session_failure(
    ctx: RuntimeContext,
    exc: Exception,
    *,
    stage: str,
    read_status: Callable[[dict[str, Any] | None], str],
    write_failed: Callable[..., dict[str, Any]],
    session_lock: Callable[[RuntimeContext], AbstractContextManager[object]],
) -> None:
    if read_status(ctx.meta) in {"failed", "error"}:
        return
    detail = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
    reason = f"{stage}: {detail}"
    try:
        ctx.logger.exception("backtest_session_failed run_id=%s stage=%s error=%s", ctx.run_id, stage, detail)
    except Exception as report_error:
        exc.add_note(f"failure logging failed: {report_error}")
    for message in (f"[ERROR] 回测失败 [{stage}]: {detail}", f"详情见日志: {ctx.tag_log_path}"):
        try:
            ctx.raw_print(message)
        except Exception as report_error:
            exc.add_note(f"failure console reporting failed: {report_error}")
    event_logger = ctx.event_logger
    if event_logger is not None:
        try:
            event_logger.emit("run_failed", stage=stage, status="failed", error_type=type(exc).__name__, error=str(exc))
        except Exception as report_error:
            exc.add_note(f"failure event reporting failed: {report_error}")
    try:
        failure_lock = nullcontext() if isinstance(exc, OutputRunLockTimeout) else session_lock(ctx)
        with failure_lock:
            ctx.meta = write_failed(ctx, reason=reason, strategy_meta=ctx.strategy_spec, risk_cfg=ctx.risk_cfg)
    except Exception as report_error:
        exc.add_note(f"failure metadata reporting failed: {report_error}")
        try:
            ctx.logger.exception("backtest_session_failure_metadata_failed run_id=%s stage=%s", ctx.run_id, stage)
        except Exception:
            pass
    try:
        ctx.warn_collector.emit_summary(ctx.raw_print)
    except Exception as report_error:
        exc.add_note(f"failure warning summary failed: {report_error}")


__all__ = ["record_unhandled_session_failure"]
