from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "tools" / "v2_real_acceptance_matrix.py"
SUPPORT_MODULE_PATH = ROOT / "tools" / "v2_acceptance_support.py"


def _load_tool_module():
    spec = importlib.util.spec_from_file_location("v2_real_acceptance_matrix", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _load_support_module():
    spec = importlib.util.spec_from_file_location("v2_acceptance_support", SUPPORT_MODULE_PATH)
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


def test_classify_engine_pair_reads_native_v2_price_skip_count() -> None:
    tool = _load_tool_module()

    comparison = tool.classify_engine_pair(
        v2={
            "status": "completed",
            "metrics": {
                "final_net_value": 1.0,
                "max_drawdown": 0.0,
                "diagnostic_trade_count": 1,
                "diagnostic_fill_count": 1,
            },
            "stage_diagnostics": {"v2_native_price_frame_skipped_count": 3},
        },
        v1={
            "status": "completed",
            "metrics": {
                "final_net_value": 1.0,
                "max_drawdown": 0.0,
                "diagnostic_trade_count": 1,
                "diagnostic_fill_count": 1,
            },
        },
    )

    assert comparison["classification"] == "completed_within_tolerance"
    assert comparison["v2_price_frame_skipped_count"] == 3
    assert "v2_io_skip_diagnostics" in comparison["flags"]


def test_classify_engine_pair_marks_v2_blocker() -> None:
    tool = _load_tool_module()

    comparison = tool.classify_engine_pair(
        v2={"status": "failed", "error_type": "PriceDataError"},
        v1={"status": "completed", "metrics": {"final_net_value": 1.0}},
    )

    assert comparison["classification"] == "v2_blocker"


def test_classify_engine_runs_accepts_v2_only_completed() -> None:
    tool = _load_tool_module()

    comparison = tool.classify_engine_runs(
        runs={
            "v2": {
                "status": "completed",
                "stage_diagnostics": {"v2_native_price_frame_skipped_count": 1},
            }
        },
        engines=("v2",),
    )
    summary = tool._summarize_cases([{"comparison": comparison}])

    assert comparison["classification"] == "v2_only_completed"
    assert comparison["v1_status"] == "not_requested"
    assert "v2_io_skip_diagnostics" in comparison["flags"]
    assert summary["v2_only_completed"] == 1
    assert tool.matrix_exit_code(summary) == 0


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


def test_acceptance_support_applies_v2_rule_module_only_to_v2() -> None:
    support = _load_support_module()
    case = support.AcceptanceCase(
        strategy="strategies.generated.demo",
        start_time="20250101",
        end_time="20250131",
    )
    case_root = ROOT / "output" / "unit"

    v2_overrides = support.run_overrides(
        case=case,
        engine="v2",
        case_root=case_root,
        v2_rule_module="strategies.templates.v2_rule_template",
    )
    v1_overrides = support.run_overrides(
        case=case,
        engine="v1",
        case_root=case_root,
        v2_rule_module="strategies.templates.v2_rule_template",
    )

    assert v2_overrides["run.v2_rule_module"] == "strategies.templates.v2_rule_template"
    assert "run.v2_rule_module" not in v1_overrides


def test_real_matrix_records_v2_rule_module(monkeypatch, tmp_path: Path) -> None:
    tool = _load_tool_module()

    def _fake_run_case_engine(*, case, engine, output_dir, verbose, v2_rule_module="", keep_outcome=False):
        del output_dir, verbose, keep_outcome
        record = {
            "engine": engine,
            "status": "completed",
            "strategy": case.strategy,
            "start_time": case.start_time,
            "end_time": case.end_time,
            "metrics": {
                "final_net_value": 1.0,
                "max_drawdown": 0.0,
                "diagnostic_trade_count": 1,
                "diagnostic_fill_count": 1,
            },
            "stage_diagnostics": {},
        }
        if engine == "v2":
            record["v2_rule_module"] = v2_rule_module
        return SimpleNamespace(record=record)

    monkeypatch.setattr(tool, "run_case_engine", _fake_run_case_engine)

    payload = tool.run_matrix(
        strategy="strategies.generated.demo",
        windows=(("20250101", "20250131"),),
        engines=("v2", "v1"),
        output_dir=tmp_path,
        verbose=False,
        net_value_tolerance=1e-6,
        max_drawdown_tolerance=1e-6,
        trade_count_tolerance=0.0,
        v2_rule_module="strategies.templates.v2_rule_template",
    )

    runs = payload["cases"][0]["runs"]
    assert payload["v2_rule_module"] == "strategies.templates.v2_rule_template"
    assert payload["summary"]["v2_only_completed"] == 0
    assert runs["v2"]["v2_rule_module"] == "strategies.templates.v2_rule_template"
    assert "v2_rule_module" not in runs["v1"]


def test_acceptance_support_reads_native_v2_session_result() -> None:
    support = _load_support_module()
    run_result = SimpleNamespace(
        request=SimpleNamespace(run_spec=SimpleNamespace(initial_cash=1000.0, universe=("300001.SZ",))),
        intents=(object(), object()),
        orders=(object(),),
        fills=(object(),),
        events=(),
        rejections=(),
        ledger=(
            SimpleNamespace(trade_date="2025-01-02", equity=1000.0),
            SimpleNamespace(trade_date="2025-01-03", equity=1015.0),
        ),
        diagnostics={
            "assess": {"max_drawdown": -0.02},
            "engine_v2_session_mode": "native",
            "root_v2_runner_mode": "interleaved",
            "v2_native_price_frame_skipped_count": 0,
        },
    )
    session_result = SimpleNamespace(
        run_result=run_result,
        duration_sec=0.5,
        diagnostics=run_result.diagnostics,
        max_drawdown=-0.02,
        stage_timings_or_empty=lambda: {"v2_native_total_sec": 0.5},
    )

    record = support.result_record_from_result(session_result, diagnostic_report={})
    stage = support.stage_diagnostics(session_result)

    assert record["rows"] == 2
    assert record["first_trade_date"] == "2025-01-02"
    assert record["last_trade_date"] == "2025-01-03"
    assert record["final_net_value"] == 1.015
    assert record["max_drawdown"] == -0.02
    assert record["intent_count"] == 2
    assert record["order_count"] == 1
    assert record["fill_count"] == 1
    assert record["rejection_count"] == 0
    assert record["ledger_rows"] == 2
    assert record["diagnostic_trade_count"] == 1
    assert record["diagnostic_fill_count"] == 1
    assert stage["engine"] == "v2"
    assert stage["engine_v2_session_mode"] == "native"
    assert stage["root_v2_runner_mode"] == "interleaved"
    assert stage["v2_native_price_frame_skipped_count"] == 0
    assert stage["stage_timings_sec"]["v2_native_total_sec"] == 0.5
