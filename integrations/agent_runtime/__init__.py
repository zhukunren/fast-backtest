"""Project-specific agent runtime skeleton.

This package is reserved as the future canonical namespace for repo-local
agent tooling. During the transition period, the active implementation still
lives under ``integrations.openclaw``.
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
    record_experiment,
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
    "record_experiment",
    "resolve_run_dir",
    "run_backtest",
    "run_offline_smoke",
    "run_validation",
    "scaffold_strategy_module",
]
