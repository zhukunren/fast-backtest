"""Deprecated compatibility exports for the former generic agent runtime.

Codex-only workflows use ``tools.codex_strategy`` and
``tools.codex_campaign``. This package remains importable for old scripts and
payload contracts, but it is not an active agent or a canonical entrypoint.
"""

from .runtime import (
    build_backtest_precheck,
    build_generated_module_name,
    build_health_report,
    build_preflight_report,
    build_validation_precheck,
    compare_runs,
    load_run_pack,
    module_to_path,
    pack_run_result,
    resolve_run_dir,
    run_backtest,
    run_offline_smoke,
    run_validation,
    scaffold_strategy_module,
)
from .promote import build_promotion_plan, promote_candidate

__all__ = [
    "build_backtest_precheck",
    "build_generated_module_name",
    "build_health_report",
    "build_preflight_report",
    "build_promotion_plan",
    "build_validation_precheck",
    "compare_runs",
    "load_run_pack",
    "module_to_path",
    "pack_run_result",
    "promote_candidate",
    "resolve_run_dir",
    "run_backtest",
    "run_offline_smoke",
    "run_validation",
    "scaffold_strategy_module",
]
