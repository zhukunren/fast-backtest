"""
Shared web-side backtest execution helpers.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import pandas as pd

from app.backtest_session_service import BacktestSessionOutcome, run_backtest_session_with_overrides
from backtest.results import PortfolioArtifacts, PortfolioRunResult

from .exporter import export_run, require_explicit_artifacts


@dataclass(frozen=True, slots=True)
class WebExecutionResult:
    status: str
    error: str | None
    meta: dict[str, Any]
    outcome: BacktestSessionOutcome | None
    run_result: PortfolioRunResult | None
    artifacts: PortfolioArtifacts | None
    merged_df: pd.DataFrame | None


def execute_web_backtest(
    *,
    base_cfg,
    overrides: Mapping[str, Any],
) -> WebExecutionResult:
    try:
        outcome = run_backtest_session_with_overrides(
            base_cfg,
            overrides,
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
        )
        run_result = outcome.result
        meta = dict(outcome.ctx.meta or {})
        if run_result is None:
            reason = str((meta.get("extra") or {}).get("reason") or "backtest_failed")
            status = "config_failed" if reason.startswith("config_validation") else "failed"
            return WebExecutionResult(
                status=status,
                error=reason,
                meta=meta,
                outcome=outcome,
                run_result=None,
                artifacts=None,
                merged_df=None,
            )

        artifacts = require_explicit_artifacts(run_result=run_result)
        try:
            export_run(outcome.ctx.run_id, run_result=run_result)
        except Exception:
            pass

        merged_df = run_result.data if isinstance(run_result.data, pd.DataFrame) else None
        if merged_df is not None and not merged_df.empty and "sum_net_value" in merged_df.columns:
            status = "completed"
            error = None
        else:
            meta_status = str((meta.get("extra") or {}).get("status") or "").strip().lower()
            if meta_status == "failed":
                status = "failed"
                error = str((meta.get("extra") or {}).get("reason") or "backtest_failed")
            else:
                status = "no_signal"
                error = None

        return WebExecutionResult(
            status=status,
            error=error,
            meta=meta,
            outcome=outcome,
            run_result=run_result,
            artifacts=artifacts,
            merged_df=merged_df,
        )
    except Exception as exc:
        return WebExecutionResult(
            status="failed",
            error=str(exc),
            meta={},
            outcome=None,
            run_result=None,
            artifacts=None,
            merged_df=None,
        )


__all__ = ["WebExecutionResult", "execute_web_backtest"]
