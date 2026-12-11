from __future__ import annotations

import ast
import json
import random
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from tools.eswa_experiments import freeze as freeze_module
from tools.eswa_experiments.analysis import extract_results
from tools.eswa_experiments.dsl import DEFAULT_GRAMMAR, DslError, StrategyDslSpec, compile_strategy, sample_strategy
from tools.eswa_experiments.objectives import (
    ObjectiveSpec,
    evaluate_objectives,
    summarize_metrics,
    turnover_from_execution,
)
from tools.eswa_experiments.operators import IterativeOperator
from tools.eswa_experiments.protocol import ProtocolError, load_protocol, stable_hash
from tools.eswa_experiments.runner import build_execution_plan, run_experiment
from tools.eswa_experiments.statistics import (
    benjamini_hochberg_adjust,
    bonferroni_adjust,
    holm_adjust,
    mcnemar_exact,
    paired_bootstrap,
    summarize_paired_budget_rows,
)
from tools.eswa_experiments.trajectory import TrajectoryEvent, TrajectoryWriter

ROOT = Path(__file__).resolve().parents[2]
PILOT_PROTOCOL = ROOT / "research" / "papers" / "paper_submission" / "eswa_experiment_protocol_pilot.json"


def test_pilot_protocol_has_explicit_budget_accounting() -> None:
    protocol = load_protocol(PILOT_PROTOCOL)
    plan = build_execution_plan(protocol)

    assert protocol.budgets == (1, 3, 5, 10, 20)
    assert plan["search_runs"] == 18
    assert plan["candidate_evaluations_at_max_budget"] == 360
    assert plan["accounting_unit"] == "candidate_evaluations"
    assert len(protocol.protocol_sha256) == 64


def test_formal_protocol_requires_a_pit_snapshot(tmp_path: Path) -> None:
    payload = json.loads(PILOT_PROTOCOL.read_text(encoding="utf-8"))
    payload["role"] = "formal"
    payload["engine"]["resolved_config_sha256"] = "0" * 64
    payload["data"]["pit_required"] = True
    path = tmp_path / "formal.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ProtocolError, match="pit_snapshot"):
        load_protocol(path)


def test_formal_freeze_binds_input_identity_and_allows_one_oos_claim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    candidate = ROOT / "strategy_library" / "generated" / "codex_post_burst_quiet_reclaim.py"
    assert candidate.is_file()
    payload = json.loads(PILOT_PROTOCOL.read_text(encoding="utf-8"))
    payload.update({"role": "formal", "replicates": 3})
    payload["engine"]["resolved_config_sha256"] = "1" * 64
    payload["llm"].update({"max_output_tokens": 512})
    payload["conditions"][0]["operator"] = "external_llm"
    payload["conditions"][0]["command"] = ["external-operator"]
    payload["conditions"][1]["operator"] = "external_llm"
    payload["conditions"][1]["command"] = ["external-operator"]
    payload["data"]["pit_required"] = True
    payload["data"]["pit_snapshot"] = {
        "root": "fake-pit",
        "snapshot_id": "fake",
        "version": "v1",
        "manifest_sha256": "2" * 64,
    }
    payload["objectives"] = [
        {
            "id": f"objective_{index:02d}",
            "category": "return",
            "metric": "cum_return",
            "operator": ">=",
            "target": 0.0,
            "gap_scale": 0.1,
            "difficulty": 1.0,
            "primary": index == 0,
        }
        for index in range(30)
    ]
    protocol_path = tmp_path / "formal.json"
    protocol_path.write_text(json.dumps(payload), encoding="utf-8")
    stable_identity = {
        "dataset_id": "dataset",
        "manifest_sha256": "manifest",
        "panel": {"sha256": "panel"},
        "universe": {"sha256": "universe"},
    }
    monkeypatch.setattr(
        freeze_module,
        "_input_identity",
        lambda _protocol, _path: (
            {"stable_identity": stable_identity, "stable_identity_sha256": stable_hash(stable_identity)},
            ("000001.SZ",),
        ),
    )
    protocol = load_protocol(protocol_path)
    candidate_hash = __import__("hashlib").sha256(candidate.read_bytes()).hexdigest()
    evidence_dir = ROOT / ".tmp" / f"eswa_freeze_test_{tmp_path.name}"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    evidence_path = evidence_dir / "selection.jsonl"
    evidence_path.write_text(
        json.dumps(
            {
                "protocol_sha256": protocol.protocol_sha256,
                "best_candidate_source_sha256": candidate_hash,
                "validation_status": "completed",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    freeze_path = tmp_path / "freeze.json"
    frozen = freeze_module.freeze_candidate(
        protocol_path,
        candidate,
        freeze_path,
        candidate_id="c001",
        selection_rule="primary_gap",
        selection_evidence=str(evidence_path),
    )
    assert frozen["data_identity"] == stable_identity

    import tools.agent_strategy_backtest as agent_runner

    monkeypatch.setattr(
        agent_runner,
        "run_agent_strategy_backtest",
        lambda **_kwargs: {"ok": True, "status": "completed", "metrics": {"cum_return": 0.1}},
    )
    result = freeze_module.run_frozen_oos(protocol_path, freeze_path, tmp_path / "oos")
    assert result["status"] == "completed"
    with pytest.raises(ProtocolError, match="already exists"):
        freeze_module.run_frozen_oos(protocol_path, freeze_path, tmp_path / "oos")
    evidence_path.unlink()
    evidence_dir.rmdir()


def test_strategy_dsl_sampling_and_compilation_are_deterministic(tmp_path: Path) -> None:
    first = sample_strategy(random.Random(17), DEFAULT_GRAMMAR)
    second = sample_strategy(random.Random(17), DEFAULT_GRAMMAR)
    assert first == second

    path = compile_strategy(first, tmp_path / "candidate.py", name="candidate")
    source = path.read_text(encoding="utf-8")
    ast.parse(source)
    compile(source, str(path), "exec")
    assert "STRATEGY_DSL_SPEC" in source


def test_strategy_dsl_rejects_out_of_grammar_values() -> None:
    candidate = StrategyDslSpec.from_mapping(
        {
            "signal": "momentum",
            "lookback": 7,
            "entry_threshold": 0.01,
            "exit_threshold": 0.005,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "volume_filter": False,
        }
    )
    with pytest.raises(DslError, match="lookback"):
        from tools.eswa_experiments.dsl import validate_candidate

        validate_candidate(candidate, DEFAULT_GRAMMAR)


def test_iterative_operator_uses_parent_and_feedback() -> None:
    operator = IterativeOperator(random.Random(3), DEFAULT_GRAMMAR)
    first = operator.next_candidate(iteration=0)
    second = operator.next_candidate(iteration=1, feedback={"weakest_metric": "max_drawdown"})

    assert first.parent_strategy == "ROOT"
    assert second.parent_strategy == first.spec.sha256
    assert second.spec != first.spec


def test_objective_gap_and_common_metrics() -> None:
    curve = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]),
            "sum_net_value": [1.0, 1.10, 1.0, 1.20],
        }
    )
    metrics = summarize_metrics(curve, base_metrics={"actual_segment_win_rate": 0.6, "trade_count": 4})
    assert metrics["cum_return"] == pytest.approx(0.2)
    assert metrics["max_drawdown"] == pytest.approx(10 / 110)
    assert metrics["sharpe"] is not None

    objective = ObjectiveSpec.from_mapping(
        {
            "id": "return_1",
            "category": "return",
            "metric": "cum_return",
            "operator": ">=",
            "target": 0.3,
            "gap_scale": 0.1,
            "difficulty": 1,
            "primary": True,
        }
    )
    result = evaluate_objectives([objective], metrics)
    assert result["passed"] is False
    assert result["objectives"][0]["gap"] == pytest.approx(1.0)

    execution = SimpleNamespace(
        fills_df=pd.DataFrame({"qty": [10, 20], "price": [10.0, 5.0]}),
        risk_fills_df=pd.DataFrame({"qty": [5], "price": [10.0]}),
    )
    assert turnover_from_execution(execution, pd.DataFrame({"equity": [100.0, 110.0]})) == pytest.approx(250.0 / 105.0)
    assert turnover_from_execution(execution, pd.DataFrame({"sum_net_value": [1.0, 1.1]})) is None


def test_trajectory_event_is_append_only_and_normalized(tmp_path: Path) -> None:
    event = TrajectoryEvent.from_mapping(
        {
            "experiment_id": "exp",
            "objective_id": "obj",
            "run_id": "run",
            "iteration": 1,
            "condition": "iterative",
            "budget": 1,
            "strategy_version": "strategy",
            "parent_strategy": "ROOT",
            "dataset_version": "dataset",
            "universe_version": "universe",
            "llm_model": "deterministic-dsl-v1",
            "llm_version": "v1",
            "prompt_version": "prompt",
            "metrics": {"cum_return": 0.1},
            "constraint_status": "unmet",
            "modification_type": "PARAMETER",
            "execution_time_sec": 0.2,
            "token_cost": None,
            "status": "evaluated",
            "seed": 3,
        }
    )
    path = tmp_path / "trajectory.jsonl"
    writer = TrajectoryWriter(path)
    writer.append(event)
    writer.append(event)
    assert len(path.read_text(encoding="utf-8").splitlines()) == 2
    assert json.loads(path.read_text(encoding="utf-8").splitlines()[0])["modification_type"] == "PARAMETER"


def test_runner_plan_only_writes_protocol_and_plan(tmp_path: Path) -> None:
    result = run_experiment(PILOT_PROTOCOL, tmp_path / "run", plan_only=True)
    assert result["status"] == "planned"
    assert (tmp_path / "run" / "resolved_protocol.json").is_file()
    assert (tmp_path / "run" / "execution_plan.json").is_file()


def test_cli_entrypoints_load_when_run_as_scripts() -> None:
    import subprocess
    import sys

    for script in (
        "tools/eswa_experiment_runner.py",
        "tools/eswa_protocol_audit.py",
        "tools/eswa_freeze.py",
        "tools/eswa_result_extract.py",
    ):
        completed = subprocess.run(
            [sys.executable, script, "--help"], cwd=ROOT, capture_output=True, text=True, check=False
        )
        assert completed.returncode == 0, (script, completed.stdout, completed.stderr)


def test_runner_records_budget_curve_and_trajectory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import hashlib

    panel = tmp_path / "panel.bin"
    manifest = tmp_path / "manifest.json"
    codes = tmp_path / "codes.txt"
    panel.write_bytes(b"panel-fixture")
    manifest.write_text(json.dumps({"dataset_id": "fixture-dataset"}), encoding="utf-8")
    codes.write_text("000001.SZ\n", encoding="utf-8")

    def digest(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    payload = json.loads(PILOT_PROTOCOL.read_text(encoding="utf-8"))
    payload.update({"role": "pilot", "replicates": 1, "budgets": [1, 3]})
    payload["statistics"]["primary_budget"] = 1
    payload["data"] = {
        "panel": {"path": "panel.bin", "sha256": digest(panel)},
        "manifest": {"path": "manifest.json", "sha256": digest(manifest)},
        "pit_required": False,
    }
    payload["universe"]["codes"] = {"path": "codes.txt", "sha256": digest(codes)}
    payload["objectives"] = [payload["objectives"][0]]
    protocol_path = tmp_path / "protocol.json"
    protocol_path.write_text(json.dumps(payload), encoding="utf-8")

    def fake_backtest(**_kwargs):
        return {
            "ok": True,
            "status": "completed",
            "metrics": {
                "cum_return": 0.1,
                "max_drawdown": 0.2,
                "actual_segment_win_rate": 0.6,
                "actual_segment_trade_count": 10,
                "duration_sec": 0.01,
            },
        }

    import tools.agent_strategy_backtest as agent_runner

    monkeypatch.setattr(agent_runner, "run_agent_strategy_backtest", fake_backtest)
    output = tmp_path / "experiment"
    result = run_experiment(protocol_path, output)

    assert result["status"] == "completed"
    assert result["counts"]["candidate_evaluations"] == 9
    assert len((output / "trajectory.jsonl").read_text(encoding="utf-8").splitlines()) == 9
    assert len((output / "budget_results.jsonl").read_text(encoding="utf-8").splitlines()) == 6
    assert len((output / "run_summaries.jsonl").read_text(encoding="utf-8").splitlines()) == 3
    extracted = extract_results(output)
    assert extracted["status"] == "extracted"
    assert extracted["budget_row_count"] == 6
    assert extracted["paired_comparisons"]


def test_paired_statistics_are_deterministic_and_corrected() -> None:
    result = mcnemar_exact([True, True, False, False], [True, False, True, False])
    assert result["discordant_left_only"] == 1
    assert result["discordant_right_only"] == 1
    assert result["p_value"] == pytest.approx(1.0)

    bootstrap = paired_bootstrap([1.0, 2.0, 3.0], [2.0, 3.0, 4.0], seed=5, repetitions=100)
    assert bootstrap["estimate"] == pytest.approx(1.0)
    assert bootstrap["ci_low"] <= bootstrap["estimate"] <= bootstrap["ci_high"]

    adjusted = holm_adjust({"a": 0.01, "b": 0.04, "c": 0.2})
    assert adjusted["a"] == pytest.approx(0.03)
    assert adjusted["b"] == pytest.approx(0.08)
    assert adjusted["c"] == pytest.approx(0.2)
    assert bonferroni_adjust({"a": 0.01, "b": 0.04})["a"] == pytest.approx(0.02)
    assert benjamini_hochberg_adjust({"a": 0.01, "b": 0.04})["a"] == pytest.approx(0.02)


def test_paired_budget_summary_requires_complete_pairs() -> None:
    rows = [
        {"objective_id": "o1", "replicate": 1, "condition": "one_shot", "budget": 20, "success": False},
        {"objective_id": "o1", "replicate": 1, "condition": "iterative", "budget": 20, "success": True},
    ]
    summary = summarize_paired_budget_rows(rows, left_condition="one_shot", right_condition="iterative", budget=20)
    assert summary["pair_count"] == 1
    assert summary["mcnemar"]["risk_difference"] == pytest.approx(1.0)
