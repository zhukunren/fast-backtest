from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.research import experiments as memory_store
from tools.experiments import compare_experiments, list_experiments, main

pytestmark = pytest.mark.unit


def _record(
    memory_root: Path,
    *,
    run_id: str,
    final_net_value: float,
    max_drawdown: float,
    compiled_plan_hash: str,
    decision: str,
) -> dict[str, object]:
    return memory_store.record_experiment(
        backtest_result={
            "module": "strategy_library.generated.agent_demo_alpha",
            "run_id": run_id,
            "status": "completed",
            "reason": "",
            "final_net_value": final_net_value,
            "max_drawdown": max_drawdown,
            "signal_stock_count": 3,
            "duration_sec": 1.5,
        },
        validation_result={
            "ok": decision != "reject",
            "decision": decision,
            "summary": {"audit_status": "warn", "robustness_status": "not_run"},
        },
        request={"module": "strategy_library.generated.agent_demo_alpha"},
        pack_result={"run_dir": f"output/agent_runs/{run_id}"},
        protocol={
            "strategy_spec_hash": "spec_hash_1",
            "compiled_plan_hash": compiled_plan_hash,
            "config_hash": "config_hash_1",
            "data_manifest_hash": "data_hash_1",
            "audit_status": "warn",
            "audit_issue_count": 2,
            "robustness_status": "not_run",
            "decision": decision,
            "decision_reason": "test",
        },
        memory_root=memory_root,
    )


def test_record_experiment_writes_standard_protocol_fields(tmp_path: Path) -> None:
    result = _record(
        tmp_path,
        run_id="run-001",
        final_net_value=1.2,
        max_drawdown=0.1,
        compiled_plan_hash="plan_hash_1",
        decision="watch",
    )

    record = result["record"]
    assert record["experiment_id"]
    assert record["strategy_module"] == "strategy_library.generated.agent_demo_alpha"
    assert record["strategy_spec_hash"] == "spec_hash_1"
    assert record["compiled_plan_hash"] == "plan_hash_1"
    assert record["audit_status"] == "warn"
    assert record["robustness_status"] == "not_run"
    assert record["decision"] == "watch"
    assert record["protocol"]["audit_issue_count"] == 2

    lines = (tmp_path / "experiments.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["experiment_id"] == record["experiment_id"]


def test_list_and_compare_experiment_registry_records(tmp_path: Path) -> None:
    _record(
        tmp_path,
        run_id="run-001",
        final_net_value=1.1,
        max_drawdown=0.12,
        compiled_plan_hash="plan_hash_1",
        decision="watch",
    )
    _record(
        tmp_path,
        run_id="run-002",
        final_net_value=1.3,
        max_drawdown=0.2,
        compiled_plan_hash="plan_hash_2",
        decision="promote_candidate",
    )

    listed = list_experiments(memory_root=tmp_path, decision="promote_candidate")

    assert listed["ok"] is True
    assert listed["filtered_count"] == 1
    assert listed["rows"][0]["run_id"] == "run-002"
    assert listed["rows"][0]["compiled_plan_hash"] == "plan_hash_2"

    compared = compare_experiments("run-001", "run-002", memory_root=tmp_path)

    assert compared["ok"] is True
    assert compared["delta"]["final_net_value"] == pytest.approx(0.2)
    assert compared["winner"] == "candidate"
    assert compared["same_strategy_spec"] is True
    assert compared["same_compiled_plan"] is False


def test_unified_experiment_cli_preserves_json_and_missing_record_exit_code(tmp_path, capsys):
    _record(tmp_path, run_id="one", final_net_value=1.1, max_drawdown=0.1, compiled_plan_hash="plan", decision="watch")
    assert main(["list", "--memory-root", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["rows"][0]["run_id"] == "one"
    report = tmp_path / "compare.json"
    assert main(["compare", "one", "missing", "--memory-root", str(tmp_path), "--json-out", str(report)]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["missing"] == {"baseline": "", "candidate": "missing"}
    assert json.loads(report.read_text(encoding="utf-8")) == payload
