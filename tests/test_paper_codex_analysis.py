from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.paper_codex_analysis import (
    DEFAULT_PROTOCOL,
    DEFAULT_TASKS,
    ExperimentIntegrityError,
    _integrity_payload,
    analyze_complete_experiment,
    load_complete_results,
    load_experiment_plan,
)
from tools.paper_codex_conformance import build_prompt, evaluate_code
from tools.paper_codex_statistics import exact_mcnemar, holm_adjust, wilson_interval


PASS_CODE = """\
def trade_function(df):
    df = df.copy()
    return df
"""

FAIL_CODE = """\
def trade_function(df):
    df = df.copy()
    df["score"] = df["close"].shift(-1)
    return df
"""


def _write_design(tmp_path: Path, *, task_count: int = 2, replicates: int = 1) -> tuple[Path, Path, list[dict[str, str]]]:
    tasks = [
        {"id": f"t{index:02d}", "category": f"c{index}", "request": f"request {index}"}
        for index in range(1, task_count + 1)
    ]
    task_path = tmp_path / "tasks.json"
    protocol_path = tmp_path / "protocol.json"
    task_path.write_text(json.dumps({"tasks": tasks}), encoding="utf-8")
    protocol_path.write_text(
        json.dumps(
            {
                "llm_conformance": {
                    "conditions": ["minimal_interface", "control_plane_contract"],
                    "task_count": task_count,
                    "replicates_per_task_condition": replicates,
                    "planned_runs": task_count * replicates * 2,
                },
                "statistics": {"confidence_level": 0.95},
            }
        ),
        encoding="utf-8",
    )
    return protocol_path, task_path, tasks


def _write_run(
    root: Path,
    *,
    task: dict[str, str],
    condition: str,
    replicate: int,
    code: str,
    thread_id: str,
    returncode: int = 0,
) -> Path:
    run_dir = root / condition / task["id"] / f"r{replicate:02d}"
    run_dir.mkdir(parents=True, exist_ok=True)
    response = {"strategy_name": "test", "hypothesis": "test", "code": code}
    result = {
        "task_id": task["id"],
        "category": task["category"],
        "condition": condition,
        "replicate": replicate,
        "returncode": returncode,
        "timed_out": False,
        "elapsed_sec": float(replicate + (condition == "control_plane_contract")),
        "parse_error": "",
        "response": response,
        "evaluation": evaluate_code(code),
        "codex_cli_version": "codex-cli test",
        "requested_model": "test-model",
        "command": [
            "codex",
            "--output-last-message",
            str((run_dir / "last_message.json").resolve()),
            "--model",
            "test-model",
        ],
    }
    (run_dir / "result.json").write_text(json.dumps(result), encoding="utf-8")
    (run_dir / "last_message.json").write_text(json.dumps(response), encoding="utf-8")
    (run_dir / "prompt.txt").write_text(build_prompt(task, condition=condition), encoding="utf-8")
    events = [
        {"type": "thread.started", "thread_id": thread_id},
        {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(response)}},
        {"type": "turn.completed", "usage": {"input_tokens": 1, "output_tokens": 1}},
    ]
    (run_dir / "events.jsonl").write_text(
        "\n".join(json.dumps(event) for event in events) + "\n",
        encoding="utf-8",
    )
    (run_dir / "stderr.txt").write_text("", encoding="utf-8")
    return run_dir


def test_frozen_plan_enumerates_exactly_120_unique_cells() -> None:
    plan = load_experiment_plan(protocol_path=DEFAULT_PROTOCOL, tasks_path=DEFAULT_TASKS)

    ids = [cell.cell_id for cell in plan["cells"]]

    assert len(ids) == 120
    assert len(set(ids)) == 120
    assert "t01|minimal_interface|r01" in ids
    assert "t20|control_plane_contract|r03" in ids


def test_exact_binary_statistics_use_two_sided_binomial_tail_and_holm() -> None:
    assert exact_mcnemar(0, 5) == 0.0625
    assert exact_mcnemar(1, 5) == 0.21875
    assert holm_adjust({"a": 0.01, "b": 0.03, "c": 0.5}) == {
        "a": 0.03,
        "b": 0.06,
        "c": 0.5,
    }
    lower, upper = wilson_interval(0, 60, 0.95)
    assert lower == 0.0
    assert upper == pytest.approx(0.0601718521)


def test_analysis_is_deterministic_and_task_clustered(tmp_path) -> None:
    protocol, task_path, tasks = _write_design(tmp_path)
    output_root = tmp_path / "output"
    outcomes = {
        ("t01", "minimal_interface"): FAIL_CODE,
        ("t01", "control_plane_contract"): PASS_CODE,
        ("t02", "minimal_interface"): FAIL_CODE,
        ("t02", "control_plane_contract"): FAIL_CODE,
    }
    for task in tasks:
        for condition in ("minimal_interface", "control_plane_contract"):
            _write_run(
                output_root,
                task=task,
                condition=condition,
                replicate=1,
                code=outcomes[(task["id"], condition)],
                thread_id=f"thread-{task['id']}-{condition}",
            )
    plan, rows = load_complete_results(
        output_root=output_root,
        protocol_path=protocol,
        tasks_path=task_path,
    )

    first = analyze_complete_experiment(plan, rows, bootstrap_replicates=200, bootstrap_seed=7)
    second = analyze_complete_experiment(plan, rows, bootstrap_replicates=200, bootstrap_seed=7)
    metric = first["binary_endpoints"]["full_conformance"]

    assert first == second
    assert first["planned_cell_count"] == 4
    assert first["analyzed_cell_count"] == 4
    assert metric["by_condition"]["minimal_interface"]["rate"] == 0.0
    assert metric["by_condition"]["control_plane_contract"]["rate"] == 0.5
    assert metric["paired_rate_difference_controlled_minus_minimal"] == 0.5
    assert metric["run_pair_table"]["controlled_only"] == 1
    assert metric["run_pair_table"]["both_fail"] == 1
    assert metric["exact_mcnemar_run_pair_two_sided_p"] == 1.0
    assert len({item["thread_id"] for item in first["cell_manifest"]}) == 4


def test_integrity_audit_classifies_missing_technical_and_polluted_runs(tmp_path) -> None:
    protocol, task_path, tasks = _write_design(tmp_path)
    output_root = tmp_path / "output"
    run_dirs = {}
    for task in tasks:
        for condition in ("minimal_interface", "control_plane_contract"):
            run_dirs[(task["id"], condition)] = _write_run(
                output_root,
                task=task,
                condition=condition,
                replicate=1,
                code=PASS_CODE,
                thread_id="duplicate-thread" if task["id"] == "t01" else f"thread-{condition}",
                returncode=124 if (task["id"], condition) == ("t02", "minimal_interface") else 0,
            )
    (run_dirs[("t02", "control_plane_contract")] / "result.json").unlink()
    polluted = run_dirs[("t01", "control_plane_contract")]
    with (polluted / "events.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"type": "turn.completed"}) + "\n")
    (polluted / "last_message.json").write_text(json.dumps({"code": "different"}), encoding="utf-8")

    with pytest.raises(ExperimentIntegrityError) as caught:
        load_complete_results(output_root=output_root, protocol_path=protocol, tasks_path=task_path)

    payload = _integrity_payload(caught.value, planned=4)
    missing_codes = {item["code"] for item in payload["missing"]}
    technical_codes = {item["code"] for item in payload["technical_failure"]}
    integrity_codes = {item["code"] for item in payload["integrity_failure"]}
    assert "missing_result" in missing_codes
    assert "nonzero_returncode" in technical_codes
    assert "duplicate_thread_id" in integrity_codes
    assert "turn_completed_cardinality" in integrity_codes
    assert "last_message_mismatch" in integrity_codes
