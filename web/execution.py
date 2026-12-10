"""
Shared web-side backtest execution helpers.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from importlib import import_module
from typing import Any

import pandas as pd

from app.backtest_session_service import BacktestSessionOutcome, run_backtest_session
from app.runtime_request import SessionRequest
from app.session_metadata import read_session_meta_reason, read_session_meta_status
from backtest.result import CurvePayload, RunResult
from config import apply_config_overrides
from core.numerics.jit_dispatch import enable_shared_jit_dispatchers
from web.operations.logs import log_event

from .exporter import WebPayloadProjection, export_run, use_web_payload_projection


@dataclass(frozen=True, slots=True)
class WebExecutionResult:
    status: str
    error: str | None
    meta: dict[str, Any]
    outcome: BacktestSessionOutcome | None
    run_result: RunResult | None
    merged_df: pd.DataFrame | None
    payload_projection: WebPayloadProjection | None = None


def _default_runtime_host():
    return getattr(import_module("app.runtime_service"), "get_runtime_host")()


def _execution_port(cfg):
    from web.strategies.execution_trust import strategy_execution_port

    return strategy_execution_port(cfg)


def execute_web_backtest(
    *, base_cfg, overrides: Mapping[str, Any], stock_code_list: tuple[str, ...] | None = None, runtime_host=None
) -> WebExecutionResult:
    try:
        enable_shared_jit_dispatchers()
        cfg = apply_config_overrides(base_cfg, overrides)
        with _execution_port(cfg) as descriptor:
            request = SessionRequest.from_config(cfg, descriptor=descriptor, stock_code_list=stock_code_list)
            outcome = run_backtest_session(
                request,
                raw_print=lambda *args, **kwargs: None,
                print_summary=False,
                runtime_host=runtime_host or _default_runtime_host(),
            )
        run_result = outcome.result
        meta = dict(outcome.ctx.meta or {})
        meta_status = read_session_meta_status(meta).strip().lower()
        if meta_status in {"failed", "error", "cancelled"}:
            reason = read_session_meta_reason(meta)
            status = "config_failed" if reason.startswith("config_validation") else "failed"
            return WebExecutionResult(
                status=status, error=reason, meta=meta, outcome=outcome, run_result=None, merged_df=None
            )
        if run_result is None:
            reason = read_session_meta_reason(meta)
            status = "config_failed" if reason.startswith("config_validation") else "failed"
            return WebExecutionResult(
                status=status, error=reason, meta=meta, outcome=outcome, run_result=None, merged_df=None
            )

        if not isinstance(run_result, RunResult):
            return WebExecutionResult(
                status="failed",
                error=f"unsupported run result type: {type(run_result).__name__}",
                meta=meta,
                outcome=outcome,
                run_result=None,
                merged_df=None,
            )

        projection = WebPayloadProjection(run_result)
        try:
            with use_web_payload_projection(projection):
                export_run(outcome.ctx.run_id, run_result=run_result, cfg=getattr(outcome.ctx, "cfg", None))
        except Exception as exc:
            log_event(
                "WARNING",
                "backtest_execution",
                "Web backtest export failed",
                run_id=getattr(outcome.ctx, "run_id", ""),
                error=str(exc),
                exception_type=type(exc).__name__,
            )
            pass

        payload = run_result.payload
        merged_df = payload.equity_curve if isinstance(payload, CurvePayload) else None
        if merged_df is not None:
            status = "completed"
            error = None
        else:
            if meta_status == "completed":
                status = "failed"
                error = "回测元数据标记为 completed，但未生成净值曲线"
            else:
                status = "no_signal"
                error = None

        return WebExecutionResult(
            status=status,
            error=error,
            meta=meta,
            outcome=outcome,
            run_result=run_result,
            merged_df=merged_df,
            payload_projection=projection,
        )
    except Exception as exc:
        log_event(
            "ERROR",
            "backtest_execution",
            "Web backtest execution failed",
            error=str(exc),
            exception_type=type(exc).__name__,
        )
        return WebExecutionResult(
            status="failed", error=str(exc), meta={}, outcome=None, run_result=None, merged_df=None
        )


__all__ = ["WebExecutionResult", "execute_web_backtest"]
