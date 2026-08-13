from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from tools.benchmark_v1_financial_digest import (
    compare_financial_snapshots,
    write_financial_snapshot,
)
from tools.paper_experiments.common import load_protocol
from tools.paper_experiments.codex_cli_agent_workflow import (
    materialize_codex_protocol,
    parse_codex_jsonl,
)
from tools.paper_experiments.codex_cli_revalidation import (
    revalidate_codex_candidates,
)
from tools.paper_experiments.agent_workflow import (
    ARMS,
    build_agent_tasks,
    build_feedback,
    evaluate_candidate,
    normalized_trace_payload,
    run_agent_session,
)
from tools.paper_experiments.common import canonical_json_bytes, sha256_bytes
from tools.paper_experiments.contracts import (
    evaluate_contract_sample,
    run_contract_experiment,
)
from tools.paper_experiments.final_strategy_replay import normalized_summary
from tools.paper_experiments.performance import execute_case, prepare_case
from tools.paper_experiments.real_workflow_scaling import (
    _replace_option,
    count_valid_quote_rows,
    summarize_window_runs,
)
from tools.paper_experiments.replay import run_replay_series
from tools.paper_experiments.synthetic import build_synthetic_panel, generator_identity


def _tiny_case(kind: str) -> dict[str, object]:
    case: dict[str, object] = {
        "id": f"TEST_{kind.upper()}",
        "kind": kind,
        "stocks": 6,
        "dates": 8,
    }
    if kind == "selection":
        case.update({"top_n": 2, "candidate_factor": 2.0})
    if kind == "selection_end_to_end":
        case.update({"top_n": 2, "candidate_factor": 2.0})
    if kind == "quote":
        case.update({"query_stride": 3})
    return case


def test_frozen_protocol_and_synthetic_panel_are_deterministic() -> None:
    protocol, _path, digest = load_protocol()
    case = _tiny_case("index")
    first = build_synthetic_panel(case, protocol["synthetic_panel"])
    second = build_synthetic_panel(case, protocol["synthetic_panel"])

    pd.testing.assert_frame_equal(first, second, check_exact=True)
    assert len(digest) == 64
    assert generator_identity(case, protocol["synthetic_panel"]) == generator_identity(
        case,
        protocol["synthetic_panel"],
    )
    assert not first.duplicated(["stock_code", "trade_date"]).any()
    assert (first["low"] <= first[["open", "close"]].min(axis=1)).all()
    assert (first["high"] >= first[["open", "close"]].max(axis=1)).all()


def test_reference_and_panel_cases_have_exact_digest_parity(tmp_path: Path) -> None:
    protocol, _path, _digest = load_protocol()
    for kind in ("index", "selection", "quote"):
        case = _tiny_case(kind)
        frame = build_synthetic_panel(case, protocol["synthetic_panel"])
        reference = execute_case(
            prepare_case(frame, case, mode="reference"),
            case,
            mode="reference",
        )
        panel = execute_case(
            prepare_case(frame, case, mode="panel_native"),
            case,
            mode="panel_native",
        )
        left = write_financial_snapshot(reference, tmp_path / kind / "reference")
        right = write_financial_snapshot(panel, tmp_path / kind / "panel")
        comparison = compare_financial_snapshots(
            tmp_path / kind / "reference" / "manifest.json",
            tmp_path / kind / "panel" / "manifest.json",
        )

        assert left["digest"] == right["digest"]
        assert comparison["equal"] is True
    assert comparison["first_difference"] is None


def test_end_to_end_selection_has_exact_digest_parity(tmp_path: Path) -> None:
    protocol_path = Path("tools/paper_experiments/protocol_agent_study.json")
    protocol, _path, _digest = load_protocol(protocol_path)
    case = _tiny_case("selection_end_to_end")
    frame = build_synthetic_panel(case, protocol["synthetic_panel"])
    reference = execute_case(
        prepare_case(frame, case, mode="reference"), case, mode="reference"
    )
    panel = execute_case(
        prepare_case(frame, case, mode="panel_native"), case, mode="panel_native"
    )
    write_financial_snapshot(reference, tmp_path / "reference")
    write_financial_snapshot(panel, tmp_path / "panel")
    comparison = compare_financial_snapshots(
        tmp_path / "reference" / "manifest.json",
        tmp_path / "panel" / "manifest.json",
    )
    assert comparison["equal"] is True


def test_final_strategy_normalized_summary_excludes_runtime_noise() -> None:
    base = {
        "ok": True,
        "status": "completed",
        "objective": {"passed": True},
        "metrics": {
            "cum_return": 5.0,
            "duration_sec": 1.0,
            "stage_timings_sec": {"engine": 0.5},
        },
        "identity": {
            "strategy_module": "strategy_library.generated.example",
            "strategy_source_sha256": "source",
        },
        "compiled_plan": {
            "compiled_plan_hash": "plan",
            "config_hash": "config",
            "strategy_spec_hash": "spec",
            "path": "variable-path",
        },
        "universe": {
            "metadata": {"resolved_count": 2},
            "stock_code_hash": "universe",
            "stock_code_list": ["300001.SZ", "688001.SH"],
        },
        "contract_check": {"ok": True, "status": "warn"},
        "static_check": {"ok": True, "path": "variable-path"},
        "stages": {
            name: {"status": "pass"}
            for name in (
                "compile",
                "framework",
                "precheck",
                "security",
                "static_diagnostics",
            )
        },
    }
    changed = json.loads(json.dumps(base))
    changed["metrics"]["duration_sec"] = 999.0
    changed["metrics"]["stage_timings_sec"] = {"engine": 888.0}
    changed["compiled_plan"]["path"] = "other-path"
    changed["compiled_plan"]["compiled_plan_hash"] = "other-plan"
    changed["compiled_plan"]["config_hash"] = "other-config"
    changed["static_check"]["path"] = "other-path"

    assert normalized_summary(base) == normalized_summary(changed)
    changed["compiled_plan"]["strategy_spec_hash"] = "other-spec"
    assert normalized_summary(base) != normalized_summary(changed)


def test_real_workflow_scaling_helpers_preserve_measurement_contract(
    tmp_path: Path,
) -> None:
    arguments = [
        "tool.py",
        "--start-time",
        "20210101",
        "--end-time",
        "20251231",
    ]
    replaced = _replace_option(arguments, "--start-time", "20250101")
    assert replaced == [
        "tool.py",
        "--start-time",
        "20250101",
        "--end-time",
        "20251231",
    ]
    assert arguments[2] == "20210101"

    frame = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                ["2024-12-31", "2025-01-02", "2025-01-03", "2025-01-03"]
            ),
            "stock_code": ["300001.SZ", "300001.SZ", "300001.SZ", "688001.SH"],
            "open": [1.0, 1.0, float("nan"), 1.0],
            "high": [1.0, 1.0, 1.0, 1.0],
            "low": [1.0, 1.0, 1.0, 1.0],
            "close": [1.0, 1.0, 1.0, 1.0],
            "volume": [1.0, 1.0, 1.0, 1.0],
        }
    )
    panel_path = tmp_path / "panel.parquet"
    frame.to_parquet(panel_path, index=False)
    target_rows = count_valid_quote_rows(
        panel_path,
        stock_codes=["300001.SZ"],
        start_time="20250101",
        end_time="20251231",
    )
    context_rows = count_valid_quote_rows(
        panel_path,
        stock_codes=["300001.SZ", "688001.SH"],
        start_time="20240101",
        end_time="20251231",
    )
    assert target_rows == 1
    assert context_rows == 3

    runs = [
        {
            "wall_sec": 2.0,
            "process_tree_peak_rss_bytes": 100.0,
            "summary_duration_sec": 1.5,
            "target_trade_days": 240,
            "normalized_digest": "same",
            "stage_timings_sec": {"panel_load": 0.5},
        },
        {
            "wall_sec": 4.0,
            "process_tree_peak_rss_bytes": 200.0,
            "summary_duration_sec": 3.5,
            "target_trade_days": 240,
            "normalized_digest": "same",
            "stage_timings_sec": {"panel_load": 1.5},
        },
        {
            "wall_sec": 3.0,
            "process_tree_peak_rss_bytes": 150.0,
            "summary_duration_sec": 2.5,
            "target_trade_days": 240,
            "normalized_digest": "same",
            "stage_timings_sec": {"panel_load": 1.0},
        },
    ]
    summary = summarize_window_runs(
        runs,
        target_quote_rows=900,
        context_quote_rows=1200,
    )
    assert summary["exact_digest_count"] == 1
    assert summary["wall_sec"]["median"] == 3.0
    assert summary["target_quote_rows_per_wall_sec"]["median"] == 300.0
    assert summary["stage_timings_sec"]["panel_load"]["median"] == 1.0


def test_each_contract_family_detects_fault_and_accepts_clean_control() -> None:
    protocol, _path, _digest = load_protocol()
    for family in protocol["contracts"]["families"]:
        fault = evaluate_contract_sample(str(family), is_fault=True, index=0)
        clean = evaluate_contract_sample(str(family), is_fault=False, index=0)

        assert fault["baseline"]["detected"] is False, fault
        assert fault["treatment"]["detected"] is True, fault
        assert clean["baseline"]["detected"] is False, clean
        assert clean["treatment"]["detected"] is False, clean


def test_full_contract_matrix_is_complete(tmp_path: Path) -> None:
    report = run_contract_experiment(
        protocol_path=None,
        output_dir=tmp_path / "contracts",
    )

    assert report["valid"] is True, report["failures"]
    assert report["completed_sample_count"] == 162
    assert report["summary"]["overall"]["treatment"]["true_positive"] == 108
    assert report["summary"]["overall"]["treatment"]["false_positive"] == 0


def test_replay_digest_is_exact_across_two_pilot_repeats(tmp_path: Path) -> None:
    report = run_replay_series(
        protocol_path=None,
        output_dir=tmp_path / "replay",
        environment_label="pytest",
        repeats_override=2,
        case_ids=("K3_SELECTION_MEDIUM",),
    )

    assert report["valid"] is True
    assert report["mode"] == "pilot"
    assert report["exact_digest_count"] == 1
    assert len(str(report["normalized_digest"])) == 64


def test_agent_workflow_tasks_have_hidden_oracles_and_equivalent_feedback() -> None:
    tasks = build_agent_tasks()
    assert len(tasks) == 18
    assert len({task.identity for task in tasks}) == len(tasks)
    assert all(not evaluate_candidate(task, task.initial_source)["passed"] for task in tasks)
    assert all(evaluate_candidate(task, task.reference_source)["passed"] for task in tasks)
    for task in tasks:
        structured = build_feedback(task.initial_source, arm="contract_json")
        rendered = build_feedback(task.initial_source, arm="contract_text")
        assert structured["status"] == "fail"
        assert rendered["status"] == "fail"
        structured_codes = [item["code"] for item in structured["issues"]]
        assert all(code in task.expected_issue_codes for code in structured_codes)
        assert "Issue code=" in str(rendered["rendered_text"])
    assert ARMS == ("contract_json", "contract_text", "compile_only")


def test_agent_trace_digest_excludes_timing_but_binds_model_output() -> None:
    task = build_agent_tasks()[0]

    class FixedGenerator:
        def __init__(self, wall_sec: float) -> None:
            self.wall_sec = wall_sec

        def generate(self, *, system_prompt: str, user_prompt: str) -> dict[str, object]:
            assert system_prompt
            assert task.task_id in user_prompt
            return {
                "raw_output": f"```python\n{task.reference_source}```",
                "input_tokens": 101,
                "output_tokens": 202,
                "wall_sec": self.wall_sec,
            }

    left = run_agent_session(
        task=task,
        arm="contract_json",
        generator=FixedGenerator(1.0),
        max_iterations=2,
    )
    right = run_agent_session(
        task=task,
        arm="contract_json",
        generator=FixedGenerator(999.0),
        max_iterations=2,
    )
    left_trace = normalized_trace_payload([left])
    right_trace = normalized_trace_payload([right])
    assert sha256_bytes(canonical_json_bytes(left_trace)) == sha256_bytes(
        canonical_json_bytes(right_trace)
    )
    assert left_trace["sessions"][0]["iterations"][0]["raw_output_sha256"]
    assert "wall_sec" not in canonical_json_bytes(left_trace).decode("utf-8")


def test_agent_study_protocol_declares_primary_endpoint() -> None:
    protocol, _path, digest = load_protocol(
        Path("tools/paper_experiments/protocol_agent_study.json")
    )
    assert len(digest) == 64
    config = protocol["agent_workflow"]
    assert config["task_count"] == 18
    assert config["primary_comparison"] == "contract_json versus compile_only paired by task"
    assert "K6_SELECTION_END_TO_END_MEDIUM" in {
        str(case["id"]) for case in protocol["performance"]["cases"]
    }


def test_codex_cli_overlay_materializes_a_separate_protocol(tmp_path: Path) -> None:
    protocol, digest = materialize_codex_protocol(
        base_protocol_path=Path("tools/paper_experiments/protocol_agent_study.json"),
        overlay_path=Path(
            "tools/paper_experiments/protocol_codex_cli_agent_study_overlay.json"
        ),
        output_path=tmp_path / "derived_protocol.json",
        provider_base_url="https://relay.example.test/v1",
    )

    assert len(digest) == 64
    assert protocol["experiment_id"].endswith("20260812")
    assert protocol["agent_workflow"]["task_count"] == 18
    runtime = protocol["codex_cli_runtime"]
    assert runtime["model"] == "gpt-5.6-sol"
    assert runtime["reasoning_effort"] == "none"
    assert runtime["provider_transport"] == "https"
    assert len(runtime["provider_base_url_sha256"]) == 64
    assert "relay.example.test" not in (tmp_path / "derived_protocol.json").read_text(
        encoding="utf-8"
    )


def test_codex_jsonl_parser_extracts_usage_and_completed_items() -> None:
    payload = "\n".join(
        [
            '{"type":"thread.started","thread_id":"thread-1"}',
            '{"type":"item.completed","item":{"type":"agent_message"}}',
            (
                '{"type":"turn.completed","usage":{"input_tokens":101,'
                '"cached_input_tokens":7,"output_tokens":23,'
                '"reasoning_output_tokens":0}}'
            ),
        ]
    )

    parsed = parse_codex_jsonl(payload)

    assert parsed["thread_id"] == "thread-1"
    assert parsed["completed_item_types"] == ["agent_message"]
    assert parsed["usage"]["input_tokens"] == 101


def test_codex_candidate_revalidation_uses_hidden_oracle(
    tmp_path: Path, monkeypatch
) -> None:
    task = build_agent_tasks()[0]
    report_path = tmp_path / "report.json"
    report_path.write_text(
        __import__("json").dumps(
            {
                "task_manifest_sha256": "manifest",
                "sessions": [
                    {
                        "task_id": task.task_id,
                        "task_sha256": task.identity,
                        "arm": "contract_json",
                        "final_source": task.reference_source,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "tools.paper_experiments.codex_cli_revalidation.git_identity",
        lambda: {"dirty": False, "commit": "test", "tree": "test"},
    )

    result = revalidate_codex_candidates(
        report_path=report_path,
        output_path=tmp_path / "revalidation.json",
    )

    assert result["valid"] is True
    assert result["all_oracles_passed"] is True
    assert result["all_feedback_passed"] is True
