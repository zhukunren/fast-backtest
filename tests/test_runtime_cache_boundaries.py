from __future__ import annotations

from collections.abc import Mapping, Sequence
import inspect
import re
from pathlib import Path

import backtest
import backtest.netvalue as backtest_netvalue
import backtest.netvalue.merge as backtest_netvalue_merge
import backtest.portfolio_runner as portfolio_runner_module
import web.exporter as web_exporter
from app.runtime import RuntimeContext
from app.run_summary_service import RunSummaryService
from backtest.allocation.allocator import build_trade_segments
from backtest.context import BacktestContext, create_backtest_context
from backtest.evaluation.assess import load_assess_broker_fills
from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
from backtest.portfolio_runner import run_portfolio_backtest_result
import backtest.results as backtest_results
from backtest.results import (
    AllocationBuildResult,
    BatchBacktestResult,
    PortfolioArtifacts,
    PortfolioRunResult,
    SignalArtifacts,
    SignalPipelineResult,
    SignalSelectionResult,
)
from core.output_utils import clear_output_files
from core.caching.price_data_cache import PriceDataCache
import pytest


ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = (
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "indicators",
    "strategies",
    "tests_support",
    "tools",
    "trading",
    "web",
)
CONSUMER_RESULT_ACCESS_DIRS = (
    "app",
    "tests_support",
    "tools",
    "web",
)
FORBIDDEN_PATTERNS = {
    "MemoryStore": re.compile(r"\bMemoryStore\b"),
    "global_store": re.compile(r"\bglobal_store\b"),
    "create_store": re.compile(r"\bcreate_store\b"),
    "clear_memory_outputs": re.compile(r"\bclear_memory_outputs\b"),
    "store": re.compile(r"\bstore\b"),
}
FORBIDDEN_ARTIFACT_ACCESS_PATTERNS = {
    "artifacts.backtest_summary_df": re.compile(r"\bartifacts\.backtest_summary_df\b"),
    "artifacts.signal_daily_summary_df": re.compile(r"\bartifacts\.signal_daily_summary_df\b"),
    "artifacts.all_trade_dates_df": re.compile(r"\bartifacts\.all_trade_dates_df\b"),
    "artifacts.all_trade_dates_report_df": re.compile(r"\bartifacts\.all_trade_dates_report_df\b"),
    "artifacts.topn_trade_segments_df": re.compile(r"\bartifacts\.topn_trade_segments_df\b"),
    "artifacts.topn_trade_segments_summary_df": re.compile(r"\bartifacts\.topn_trade_segments_summary_df\b"),
    "artifacts.trade_segments_df": re.compile(r"\bartifacts\.trade_segments_df\b"),
    "artifacts.trade_segments_summary_df": re.compile(r"\bartifacts\.trade_segments_summary_df\b"),
    "artifacts.return_date_with_returns_dict": re.compile(r"\bartifacts\.return_date_with_returns_dict\b"),
    "artifacts.risk_control_summary_df": re.compile(r"\bartifacts\.risk_control_summary_df\b"),
    "artifacts.risk_control_events_df": re.compile(r"\bartifacts\.risk_control_events_df\b"),
    "artifacts.cost_summary_df": re.compile(r"\bartifacts\.cost_summary_df\b"),
    "artifacts.portfolio_orders_df": re.compile(r"\bartifacts\.portfolio_orders_df\b"),
    "artifacts.portfolio_fills_df": re.compile(r"\bartifacts\.portfolio_fills_df\b"),
}
FORBIDDEN_RUN_RESULT_FIELD_ACCESS_PATTERNS = {
    "result.data": re.compile(r"\b(?:run_result|result)\.data\b"),
    "result.artifacts": re.compile(r"\b(?:run_result|result)\.artifacts\b"),
}
LOW_LEVEL_OUTPUT_MODULES = (
    ROOT / "backtest" / "engine_batch.py",
    ROOT / "backtest" / "signal" / "processor.py",
    ROOT / "backtest" / "allocation" / "trade_extraction.py",
    ROOT / "backtest" / "evaluation" / "topn_signal_segments.py",
)


pytestmark = pytest.mark.integration


def _iter_python_files() -> list[Path]:
    files: list[Path] = []
    for dirname in SOURCE_DIRS:
        base = ROOT / dirname
        files.extend(
            sorted(
                p
                for p in base.rglob("*.py")
                if not any(part.startswith(".") for part in p.relative_to(ROOT).parts)
            )
        )
    return files


def _iter_python_files_in(directories: tuple[str, ...]) -> list[Path]:
    files: list[Path] = []
    for dirname in directories:
        base = ROOT / dirname
        files.extend(
            sorted(
                p
                for p in base.rglob("*.py")
                if not any(part.startswith(".") for part in p.relative_to(ROOT).parts)
            )
        )
    return files


def _parameter_names(obj) -> list[str]:
    return list(inspect.signature(obj).parameters)


def test_runtime_context_contract_uses_runtime_cache_field() -> None:
    backtest_fields = set(BacktestContext.__dataclass_fields__)
    runtime_fields = set(RuntimeContext.__dataclass_fields__)

    assert "runtime_cache" in backtest_fields
    assert "runtime_cache" in runtime_fields
    assert "io_context" in dir(RuntimeContext)
    assert "strategy_context" in dir(RuntimeContext)
    assert "diagnostics_context" in dir(RuntimeContext)
    assert "store" not in backtest_fields
    assert "store" not in runtime_fields


def test_public_runtime_cache_apis_do_not_expose_legacy_store_parameters() -> None:
    assert "runtime_cache" in _parameter_names(create_backtest_context)
    assert "output_sink" in _parameter_names(clear_output_files)
    assert "runtime_cache" in _parameter_names(PriceDataCache.__init__)
    assert "use_runtime_cache" in _parameter_names(PriceDataCache.__init__)
    assert "runtime_cache" in _parameter_names(run_portfolio_backtest_result)

    assert "store" not in _parameter_names(create_backtest_context)
    assert "store" not in _parameter_names(run_portfolio_backtest_result)
    assert "store" not in _parameter_names(clear_output_files)
    assert "store" not in _parameter_names(PriceDataCache.__init__)
    assert "use_store" not in _parameter_names(PriceDataCache.__init__)


def test_stage_compute_apis_do_not_expose_output_side_effect_or_disk_fallback_parameters() -> None:
    assert "clear_outputs" not in _parameter_names(build_trade_segments)
    assert "output_folder" not in _parameter_names(merge_net_value_result_from_trading_dfs)
    assert "detail_output_folder" not in _parameter_names(merge_net_value_result_from_trading_dfs)
    assert "ctx" not in _parameter_names(load_assess_broker_fills)


def test_low_level_signal_and_evaluation_modules_do_not_write_csv_directly() -> None:
    violations: list[str] = []
    for path in LOW_LEVEL_OUTPUT_MODULES:
        text = path.read_text(encoding="utf-8")
        if "to_csv(" in text:
            violations.append(str(path.relative_to(ROOT)))
    assert violations == []


def test_public_result_api_removes_legacy_facades_and_container_shims() -> None:
    assert not hasattr(backtest, "run_portfolio_backtest")
    assert not hasattr(backtest, "backtest_one_stock")
    assert not hasattr(backtest, "backtest_all_stocks")
    assert not hasattr(backtest, "build_trades_from_signals")
    assert not hasattr(backtest, "build_daily_equity_curve")
    assert not hasattr(backtest, "backtest_results")
    assert not hasattr(backtest, "compute_max_drawdown")
    assert not hasattr(portfolio_runner_module, "run_portfolio_backtest")
    assert not hasattr(backtest_netvalue, "merge_net_value_from_trading_dfs")
    assert not hasattr(backtest_netvalue_merge, "merge_net_value_from_trading_dfs")
    assert not hasattr(backtest_results, "build_portfolio_artifacts")
    assert not hasattr(backtest_results, "build_portfolio_run_result")
    assert not hasattr(web_exporter, "resolve_artifacts")
    assert not issubclass(BatchBacktestResult, Sequence)
    assert not issubclass(AllocationBuildResult, Mapping)
    assert "__iter__" not in SignalSelectionResult.__dict__
    assert SignalPipelineResult.__module__ == "backtest.results"


def test_portfolio_artifacts_contract_stays_nested_and_accessor_based() -> None:
    assert set(PortfolioArtifacts.__dataclass_fields__) == {"merged_df", "signals", "topn_segments", "stage"}
    assert set(SignalArtifacts.__dataclass_fields__) == {
        "backtest_summary_df",
        "input_report_df",
        "topn_df",
        "candidate_df",
        "daily_summary_df",
    }

    for name in (
        "signals_or_empty",
        "topn_segments_or_empty",
        "stage_or_empty",
        "backtest_summary_df_or_none",
        "signal_input_report_df_or_none",
        "topn_df_or_none",
        "net_value_df_or_none",
        "merged_signals_df_or_none",
        "candidate_df_or_none",
        "signal_daily_summary_df_or_none",
        "topn_trade_segments_df_or_none",
        "topn_trade_segments_summary_df_or_none",
        "trade_segments_df_or_none",
        "trade_segments_summary_df_or_none",
        "return_date_with_returns_dict_or_none",
        "risk_control_summary_df_or_none",
        "risk_control_events_df_or_none",
        "cost_summary_df_or_none",
        "portfolio_orders_df_or_none",
        "portfolio_fills_df_or_none",
        "portfolio_daily_state_df_or_none",
    ):
        assert hasattr(PortfolioArtifacts, name)

    for legacy_name in (
        "backtest_summary_df",
        "signal_daily_summary_df",
        "all_trade_dates_df",
        "all_trade_dates_report_df",
        "topn_trade_segments_df",
        "topn_trade_segments_summary_df",
        "trade_segments_df",
        "trade_segments_summary_df",
        "return_date_with_returns_dict",
        "risk_control_summary_df",
        "risk_control_events_df",
        "cost_summary_df",
        "portfolio_orders_df",
        "portfolio_fills_df",
        "portfolio_daily_state_df",
    ):
        assert legacy_name not in PortfolioArtifacts.__dataclass_fields__

    assert hasattr(PortfolioRunResult, "require_artifacts")
    assert hasattr(PortfolioRunResult, "artifacts_or_none")
    assert hasattr(PortfolioRunResult, "summary_df_or_none")
    assert hasattr(PortfolioRunResult, "net_value_df_or_none")
    assert hasattr(PortfolioRunResult, "require_net_value_df")
    assert hasattr(PortfolioRunResult, "has_curve_summary_metrics")
    assert hasattr(PortfolioRunResult, "stage_timings_or_empty")
    assert "stage_timings_sec" in PortfolioRunResult.__dataclass_fields__


def test_app_web_boundaries_require_explicit_result_objects() -> None:
    assert "result" in _parameter_names(RunSummaryService.print_final_summary)
    assert "result_or_data" not in _parameter_names(RunSummaryService.print_final_summary)
    assert "run_result" in _parameter_names(web_exporter.export_run)


def test_source_tree_has_no_legacy_store_tokens() -> None:
    violations: list[str] = []
    for path in _iter_python_files():
        text = path.read_text(encoding="utf-8")
        for label, pattern in FORBIDDEN_PATTERNS.items():
            if pattern.search(text):
                violations.append(f"{path.relative_to(ROOT)} -> {label}")

    assert not (ROOT / "core" / "global_store.py").exists()
    assert violations == []


def test_source_tree_has_no_legacy_portfolio_artifact_flat_field_access() -> None:
    violations: list[str] = []
    for path in _iter_python_files():
        text = path.read_text(encoding="utf-8")
        for label, pattern in FORBIDDEN_ARTIFACT_ACCESS_PATTERNS.items():
            if pattern.search(text):
                violations.append(f"{path.relative_to(ROOT)} -> {label}")

    assert violations == []


def test_consumer_layers_use_result_accessors_instead_of_raw_result_fields() -> None:
    violations: list[str] = []
    for path in _iter_python_files_in(CONSUMER_RESULT_ACCESS_DIRS):
        text = path.read_text(encoding="utf-8")
        for label, pattern in FORBIDDEN_RUN_RESULT_FIELD_ACCESS_PATTERNS.items():
            if pattern.search(text):
                violations.append(f"{path.relative_to(ROOT)} -> {label}")

    assert violations == []
