from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "tools" / "v2_real_acceptance_matrix.py"


def _load_tool_module():
    spec = importlib.util.spec_from_file_location("v2_real_acceptance_matrix", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_classify_engine_pair_flags_semantic_gap_and_io_skip() -> None:
    tool = _load_tool_module()

    comparison = tool.classify_engine_pair(
        v2={
            "status": "completed",
            "metrics": {
                "final_net_value": 1.03,
                "max_drawdown": 0.0,
                "diagnostic_trade_count": 2,
                "diagnostic_fill_count": 2,
            },
            "stage_diagnostics": {"v2_price_frame_skipped_count": 2},
        },
        v1={
            "status": "completed",
            "metrics": {
                "final_net_value": 1.02,
                "max_drawdown": 0.04,
                "actual_segment_trade_count": 7,
            },
        },
    )

    assert comparison["classification"] == "completed_with_semantic_gap"
    assert comparison["v2_price_frame_skipped_count"] == 2
    assert "v2_io_skip_diagnostics" in comparison["flags"]
    assert "final_net_value_gap" in comparison["flags"]
    assert "max_drawdown_gap" in comparison["flags"]
    assert "trade_count_gap" in comparison["flags"]


def test_classify_engine_pair_marks_v2_blocker() -> None:
    tool = _load_tool_module()

    comparison = tool.classify_engine_pair(
        v2={"status": "failed", "error_type": "PriceDataError"},
        v1={"status": "completed", "metrics": {"final_net_value": 1.0}},
    )

    assert comparison["classification"] == "v2_blocker"


def test_parse_windows_accepts_documented_forms() -> None:
    tool = _load_tool_module()

    assert tool.parse_windows(["20250301:20250331", "20250401-20250430"]) == (
        ("20250301", "20250331"),
        ("20250401", "20250430"),
    )


def test_matrix_exit_code_fails_on_any_blocking_summary() -> None:
    tool = _load_tool_module()

    assert tool.matrix_exit_code({"v2_blockers": 0, "engine_failures": 0}) == 0
    assert tool.matrix_exit_code({"v2_blockers": 0, "engine_failures": 1}) == 1
