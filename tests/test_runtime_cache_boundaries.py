from __future__ import annotations

from collections.abc import Mapping, Sequence
import inspect
import re
from pathlib import Path

import pytest

import backtest
import backtest.netvalue as backtest_netvalue
import backtest.netvalue.merge as backtest_netvalue_merge
import web.exporter as web_exporter
from app.run_summary_service import RunSummaryService
from app.runtime import RuntimeContext
from backtest.allocation.allocator import build_trade_segments
from backtest.context import BacktestContext, create_backtest_context
from backtest.decisions import SignalDecisionArtifacts
from backtest.evaluation.assess import load_assess_broker_fills
from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
from backtest.orchestration import run_backtest
from backtest.pipeline_result import (
    AllocationBuildResult,
    BatchBacktestResult,
    SignalPipelineResult,
    SignalSelectionResult,
)
from backtest.result import (
    AssessPayload,
    CurvePayload,
    LedgerExecutionArtifacts,
    RunResult,
    SinglePayload,
    VectorizedExecutionArtifacts,
)
from core.caching.price_data_cache import PriceDataCache
from core.output_utils import clear_output_files


ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = (
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "integrations",
    "runtime_lifecycle",
    "src",
    "strategies",
    "tests_support",
    "tools",
    "trading",
    "web",
)
CONSUMER_RESULT_ACCESS_DIRS = (
    "app",
    "integrations",
    "src",
    "tests_support",
    "tools",
    "web",
)
FORBIDDEN_STORE_PATTERNS = {
    "MemoryStore": re.compile(r"\bMemoryStore\b"),
    "global_store": re.compile(r"\bglobal_store\b"),
    "create_store": re.compile(r"\bcreate_store\b"),
    "clear_memory_outputs": re.compile(r"\bclear_memory_outputs\b"),
    "store": re.compile(r"\bstore\b"),
}
FORBIDDEN_LEGACY_RESULT_PATTERNS = {
    name: re.compile(rf"\b{re.escape(name)}\b")
    for name in (
        "PortfolioRunResult",
        "PortfolioArtifacts",
        "PortfolioStageResult",
        "run_portfolio_backtest_result",
        "merged_df_or_none",
        "artifacts_or_none",
        "portfolio_fills_df_or_none",
        "write_portfolio_artifact_outputs",
        "write_portfolio_stage_outputs",
    )
}
# These two adapters execute inside the frozen old-release worktree; production
# and all other tooling remain subject to the zero-legacy-token boundary.
CROSS_RELEASE_EVIDENCE_ADAPTERS = {
    ROOT / "tools" / "v1_d4_probe.py",
    ROOT / "tools" / "v1_d4_protocol.py",
}
LOW_LEVEL_OUTPUT_MODULES = (
    ROOT / "backtest" / "engine_batch.py",
    ROOT / "backtest" / "signal" / "processor.py",
    ROOT / "backtest" / "allocation" / "trade_extraction.py",
    ROOT / "backtest" / "evaluation" / "topn_signal_segments.py",
)


pytestmark = pytest.mark.integration


def _iter_python_files(directories: tuple[str, ...] = SOURCE_DIRS) -> list[Path]:
    files: list[Path] = []
    for dirname in directories:
        base = ROOT / dirname
        if not base.exists():
            continue
        files.extend(
            path
            for path in base.rglob("*.py")
            if not any(part.startswith(".") for part in path.relative_to(ROOT).parts)
        )
    return sorted(files, key=lambda path: str(path.relative_to(ROOT)).casefold())


def _iter_legacy_result_scan_files(
    directories: tuple[str, ...] = SOURCE_DIRS,
) -> list[Path]:
    return [
        path
        for path in _iter_python_files(directories)
        if path not in CROSS_RELEASE_EVIDENCE_ADAPTERS
    ]


def _parameter_names(obj) -> list[str]:
    return list(inspect.signature(obj).parameters)


def test_runtime_context_contract_uses_runtime_cache_without_projection_contexts() -> None:
    backtest_fields = set(BacktestContext.__dataclass_fields__)
    runtime_fields = set(RuntimeContext.__dataclass_fields__)

    assert "runtime_cache" in backtest_fields
    assert "runtime_cache" in runtime_fields
    assert "io_context" not in dir(RuntimeContext)
    assert "strategy_context" not in dir(RuntimeContext)
    assert "diagnostics_context" not in dir(RuntimeContext)
    assert "store" not in backtest_fields
    assert "store" not in runtime_fields


def test_public_runtime_cache_apis_do_not_expose_store_parameters() -> None:
    assert "runtime_cache" in _parameter_names(create_backtest_context)
    assert "runtime_cache" in _parameter_names(run_backtest)
    assert "output_sink" in _parameter_names(clear_output_files)
    assert "runtime_cache" in _parameter_names(PriceDataCache.__init__)
    assert "use_runtime_cache" in _parameter_names(PriceDataCache.__init__)

    assert "store" not in _parameter_names(create_backtest_context)
    assert "store" not in _parameter_names(run_backtest)
    assert "store" not in _parameter_names(clear_output_files)
    assert "store" not in _parameter_names(PriceDataCache.__init__)
    assert "use_store" not in _parameter_names(PriceDataCache.__init__)


def test_stage_compute_apis_do_not_expose_output_side_effect_parameters() -> None:
    assert "clear_outputs" not in _parameter_names(build_trade_segments)
    assert "output_folder" not in _parameter_names(merge_net_value_result_from_trading_dfs)
    assert "detail_output_folder" not in _parameter_names(merge_net_value_result_from_trading_dfs)
    assert "ctx" not in _parameter_names(load_assess_broker_fills)


def test_low_level_signal_and_evaluation_modules_do_not_write_csv_directly() -> None:
    violations = [
        str(path.relative_to(ROOT))
        for path in LOW_LEVEL_OUTPUT_MODULES
        if "to_csv(" in path.read_text(encoding="utf-8")
    ]
    assert violations == []


def test_public_surface_removes_legacy_runner_and_result_modules() -> None:
    assert not (ROOT / "backtest" / "portfolio_runner.py").exists()
    assert not (ROOT / "backtest" / "results.py").exists()
    assert not hasattr(backtest, "run_portfolio_backtest")
    assert not hasattr(backtest, "backtest_one_stock")
    assert not hasattr(backtest, "backtest_all_stocks")
    assert not hasattr(backtest, "build_trades_from_signals")
    assert not hasattr(backtest, "build_daily_equity_curve")
    assert not hasattr(backtest, "backtest_results")
    assert not hasattr(backtest, "compute_max_drawdown")
    assert not hasattr(backtest_netvalue, "merge_net_value_from_trading_dfs")
    assert not hasattr(backtest_netvalue_merge, "merge_net_value_from_trading_dfs")
    assert not hasattr(web_exporter, "resolve_artifacts")
    assert not issubclass(BatchBacktestResult, Sequence)
    assert not issubclass(AllocationBuildResult, Mapping)
    assert "__iter__" not in SignalSelectionResult.__dict__
    assert SignalPipelineResult.__module__ == "backtest.pipeline_result"


def test_schema_v2_result_contract_is_discriminated_and_explicit() -> None:
    assert set(RunResult.__dataclass_fields__) == {
        "schema_version",
        "identity",
        "request",
        "payload",
        "diagnostics",
        "timings_sec",
        "provenance",
        "duration_sec",
    }
    assert set(CurvePayload.__dataclass_fields__) == {
        "engine_id",
        "decision_artifacts",
        "equity_curve",
        "metrics",
        "execution",
    }
    assert set(AssessPayload.__dataclass_fields__) == {
        "engine_id",
        "summary_df",
        "decision_artifacts",
        "execution",
    }
    assert set(SinglePayload.__dataclass_fields__) == {"frame"}
    assert set(SignalDecisionArtifacts.__dataclass_fields__) == {
        "backtest_summary_df",
        "input_report_df",
        "selected_df",
        "candidate_df",
        "daily_summary_df",
        "topn_segments",
    }
    assert {
        "equity_curve",
        "trading_frames",
        "processed_frames",
        "trade_segments_df",
        "cost_summary_df",
        "diagnostics",
    }.issubset(VectorizedExecutionArtifacts.__dataclass_fields__)
    assert {
        "equity_curve",
        "orders_df",
        "fills_df",
        "risk_orders_df",
        "risk_fills_df",
        "rejections_df",
        "daily_state_df",
        "daily_position_snapshots",
    }.issubset(LedgerExecutionArtifacts.__dataclass_fields__)
    for legacy_accessor in (
        "artifacts_or_none",
        "merged_df_or_none",
        "net_value_df_or_none",
        "portfolio_fills_df_or_none",
    ):
        assert not hasattr(RunResult, legacy_accessor)


def test_app_web_boundaries_require_explicit_result_objects() -> None:
    assert "result" in _parameter_names(RunSummaryService.print_final_summary)
    assert "result_or_data" not in _parameter_names(RunSummaryService.print_final_summary)
    assert "run_result" in _parameter_names(web_exporter.export_run)
    assert "artifacts" not in _parameter_names(web_exporter.export_run)


def test_source_tree_has_no_legacy_store_tokens() -> None:
    violations: list[str] = []
    for path in _iter_python_files():
        text = path.read_text(encoding="utf-8")
        for label, pattern in FORBIDDEN_STORE_PATTERNS.items():
            if pattern.search(text):
                violations.append(f"{path.relative_to(ROOT)} -> {label}")

    assert not (ROOT / "core" / "global_store.py").exists()
    assert violations == []


def test_source_tree_has_no_legacy_result_contract_tokens() -> None:
    violations: list[str] = []
    for path in _iter_legacy_result_scan_files():
        text = path.read_text(encoding="utf-8")
        for label, pattern in FORBIDDEN_LEGACY_RESULT_PATTERNS.items():
            if pattern.search(text):
                violations.append(f"{path.relative_to(ROOT)} -> {label}")
    assert violations == []


def test_consumer_layers_do_not_probe_legacy_result_contracts() -> None:
    violations: list[str] = []
    for path in _iter_legacy_result_scan_files(CONSUMER_RESULT_ACCESS_DIRS):
        text = path.read_text(encoding="utf-8")
        for label, pattern in FORBIDDEN_LEGACY_RESULT_PATTERNS.items():
            if pattern.search(text):
                violations.append(f"{path.relative_to(ROOT)} -> {label}")
    assert violations == []
