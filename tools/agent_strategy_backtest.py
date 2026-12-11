"""Compatibility entrypoint for the single-candidate backtest worker."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools._support import bootstrap_checkout

bootstrap_checkout()

from app.agent_backtest_feedback import FIRST_CLASS_EVIDENCE as FIRST_CLASS_EVIDENCE
from app.agent_backtest_feedback import _contract_has_errors as _contract_has_errors
from app.agent_backtest_feedback import _derive_iteration_suggestion as _derive_iteration_suggestion
from app.agent_backtest_feedback import _failure_iteration_suggestion as _failure_iteration_suggestion
from app.agent_backtest_feedback import _status_value as _status_value
from app.agent_backtest_feedback import _with_advisory_suggestion_fields as _with_advisory_suggestion_fields
from app.agent_backtest_service import DEFAULT_OUTPUT_ROOT as DEFAULT_OUTPUT_ROOT
from app.agent_backtest_service import DRAFT_STATIC_CHECK_PROFILE as DRAFT_STATIC_CHECK_PROFILE
from app.agent_backtest_service import GENERATED_DIR as GENERATED_DIR
from app.agent_backtest_service import PROMOTION_STATIC_CHECK_PROFILE as PROMOTION_STATIC_CHECK_PROFILE
from app.agent_backtest_service import SENSITIVE_KEY_PARTS as SENSITIVE_KEY_PARTS
from app.agent_backtest_service import SKIPPED_STATIC_CHECK_PROFILE as SKIPPED_STATIC_CHECK_PROFILE
from app.agent_backtest_service import _metrics_from_result as _metrics_from_result
from app.agent_backtest_service import build_arg_parser as build_arg_parser
from app.agent_backtest_service import build_backtest_overrides as build_backtest_overrides
from app.agent_backtest_service import build_precheck as build_precheck
from app.agent_backtest_service import build_task_overrides as build_task_overrides
from app.agent_backtest_service import default_output_dir as default_output_dir
from app.agent_backtest_service import evaluate_objective as evaluate_objective
from app.agent_backtest_service import main as main
from app.agent_backtest_service import parse_min_slots as parse_min_slots
from app.agent_backtest_service import parse_override_items as parse_override_items
from app.agent_backtest_service import resolve_strategy_target as resolve_strategy_target
from app.agent_backtest_service import run_agent_strategy_backtest as run_agent_strategy_backtest
from app.agent_backtest_service import run_static_check as run_static_check
from app.agent_backtest_service import summary_execution as summary_execution
from app.agent_backtest_service import target_weight_assess_overrides as target_weight_assess_overrides
from app.agent_backtest_service import target_weight_curve_overrides as target_weight_curve_overrides
from app.agent_backtest_service import target_weight_execution_overrides as target_weight_execution_overrides

if __name__ == "__main__":
    raise SystemExit(main())
