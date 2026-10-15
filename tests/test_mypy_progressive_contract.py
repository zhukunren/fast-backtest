from __future__ import annotations

import configparser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config/mypy-v1-progressive.ini"
PROGRESSIVE_GROUPS = {
    "contracts_result": ("backtest/result/contracts.py", "backtest/pipeline_result.py"),
    "metrics_slot_broker": (
        "backtest/metrics/engine_metrics_stats.py",
        "backtest/metrics/engine_metrics_trade_ops.py",
        "backtest/slot_broker_risk_fills.py",
    ),
    "broker_execution": (
        "backtest/broker/execution_contracts.py",
        "backtest/broker/entry_execution.py",
        "backtest/broker/exit_execution.py",
        "backtest/broker/result.py",
        "backtest/broker/risk_portfolio_overlay.py",
        "backtest/broker/runner.py",
    ),
    "batch_allocation": (
        "backtest/allocation/allocator.py",
        "backtest/allocation/state.py",
        "backtest/allocation/transition.py",
    ),
    "dynamic_target_weight": (
        "backtest/engines/target_weight.py",
        "backtest/portfolio_quotes.py",
        "backtest/target_weight/assessment.py",
        "backtest/target_weight/context.py",
        "backtest/target_weight/decision.py",
        "backtest/target_weight/orders.py",
        "backtest/target_weight/runner.py",
        "backtest/target_weight/schedule.py",
    ),
    "evaluation_assess": ("backtest/evaluation/assess_broker_projection.py",),
    "orchestration_modes": ("backtest/orchestration/mode_runners.py",),
    "orchestration_projection": (
        "backtest/orchestration/assessment_projection.py",
        "backtest/orchestration/result_projection.py",
    ),
    "reporting_diagnostics": (
        "backtest/reporting/diagnostic_projection.py",
        "backtest/reporting/iteration_observations.py",
    ),
    "web_library_runtime": (
        "web/library_metadata_contract.py",
        "web/library_runtime_batch.py",
        "web/library_worker_contract.py",
        "web/library_worker_process.py",
        "web/library_queue_runtime.py",
        "web/task_lease.py",
    ),
    "strategy_isolation": (
        "strategies/isolation/protocol.py",
        "strategies/isolation/client.py",
        "strategies/isolation/adapter.py",
        "strategies/isolation/graph_adapter.py",
        "strategies/isolation/financial_validation.py",
        "strategies/isolation/frame_codec.py",
        "strategies/isolation/target_context.py",
        "strategies/isolation/timing_adapter.py",
        "web/codex_isolation_lifecycle.py",
        "web/strategy_artifact_store.py",
        "web/strategy_execution_trust.py",
        "web/codex_sdk_config.py",
        "web/codex_sdk_native.py",
        "web/codex_sdk_process.py",
        "web/codex_sdk_events.py",
        "web/codex_tool_contract.py",
        "web/codex_tool_jobs.py",
        "web/codex_tools.py",
        "web/codex_research_runtime.py",
        "web/codex_runtime_port.py",
        "web/codex_experiment_process.py",
        "web/codex_conversation_service.py",
        "web/codex_task_submission.py",
        "web/codex_saved_strategies.py",
        "web/codex_result_projection.py",
    ),
    "data_readers": (
        "data/market_data_frames.py",
        "data/market_data_mysql.py",
        "data/panel_contract.py",
        "data/timing_readers.py",
    ),
    "web_backend": (
        "web/export_holdings.py",
        "web/holdings/common.py",
        "web/insights/metrics.py",
        "web/insights/health.py",
    ),
}


def _read_progressive_config() -> configparser.SectionProxy:
    parser = configparser.ConfigParser()
    assert parser.read(CONFIG_PATH, encoding="utf-8") == [str(CONFIG_PATH)]
    return parser["mypy"]


def test_progressive_mypy_settings_and_manifest_are_fixed() -> None:
    config = _read_progressive_config()
    listed_files = tuple(item.strip().replace("\\", "/") for item in config["files"].split(",") if item.strip())
    expected_files = tuple(path for group_paths in PROGRESSIVE_GROUPS.values() for path in group_paths)

    assert listed_files == expected_files
    assert config.getboolean("check_untyped_defs") is True
    assert config.getboolean("disallow_untyped_defs") is False
    assert config.getboolean("ignore_missing_imports") is True
    assert "ignore_errors" not in config
    assert "disable_error_code" not in config


def test_progressive_mypy_files_exist_without_type_ignore_escape_hatches() -> None:
    for group_paths in PROGRESSIVE_GROUPS.values():
        for relative_path in group_paths:
            source_path = ROOT / relative_path
            assert source_path.is_file(), relative_path
            assert "type: ignore" not in source_path.read_text(encoding="utf-8")
