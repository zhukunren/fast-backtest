from __future__ import annotations

from typing import Any, Callable, Mapping

from config import AppConfig, apply_config_overrides

from .backtest_session_service import (
    BacktestSessionOutcome,
    run_backtest_session,
)
from .diagnostics_service import BacktestDiagnosticsService
from .run_summary_service import RunSummaryService
from .runtime_bootstrap_service import RuntimeBootstrapService


def run_backtest_session_with_overrides(
    base_cfg: AppConfig,
    overrides: Mapping[str, Any] | None = None,
    *,
    raw_print: Callable[..., None] = print,
    print_summary: bool,
    bootstrap: RuntimeBootstrapService | None = None,
    summary: RunSummaryService | None = None,
    diagnostics: BacktestDiagnosticsService | None = None,
) -> BacktestSessionOutcome:
    cfg = apply_config_overrides(base_cfg, overrides or {})
    return run_backtest_session(
        cfg,
        raw_print=raw_print,
        print_summary=print_summary,
        bootstrap=bootstrap,
        summary=summary,
        diagnostics=diagnostics,
    )


__all__ = ["run_backtest_session_with_overrides"]
