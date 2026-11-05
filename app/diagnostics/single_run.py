from __future__ import annotations

from typing import Any

from backtest.reporting.diagnostics import build_backtest_single_run_report
from backtest.result import CurvePayload, RunResult


def build_single_run_diagnostic_report(*, result: RunResult | None) -> dict[str, Any] | None:
    if not isinstance(result, RunResult) or not isinstance(result.payload, CurvePayload):
        return None
    payload = result.payload
    merged_df = payload.equity_curve
    if merged_df is None:
        return None
    return build_backtest_single_run_report(result=result)


__all__ = ["build_single_run_diagnostic_report"]
