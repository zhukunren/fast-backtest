from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrations.agent_runtime import cli as agent_cli
from integrations.agent_runtime import memory_store as agent_memory_store
from integrations.agent_runtime import mcp_server as agent_mcp
from integrations.agent_runtime import promote as agent_promote
from integrations.agent_runtime import result_pack as agent_result_pack
from integrations.agent_runtime import runtime as agent_runtime
from tests_support import offline_smoke_support


pytestmark = pytest.mark.unit


class _FakeOfflineSmokeResult:
    mode = "offline_fixture"
    final_net_value = 1.23
    max_drawdown = 0.08
    signal_stock_count = 4
    duration_sec = 1.5
    actual_segment_trade_count = 3
    actual_segment_avg_trade_return = 0.02
    actual_segment_win_rate = 0.67

    def net_value_df_or_none(self):
        return pd.DataFrame(
            [
                {"trade_date": "20250102", "net_value": 1.0},
                {"trade_date": "20250331", "net_value": 1.23},
            ]
        )

    def summary_df_or_none(self):
        return pd.DataFrame(
            [
                {"metric": "final_net_value", "value": 1.23},
                {"metric": "max_drawdown", "value": 0.08},
            ]
        )

    def stage_timings_or_empty(self):
        return {"load_data": 0.1, "portfolio": 0.2}


class _FakeOfflineSmokeRun:
    def __init__(self) -> None:
        self.result = _FakeOfflineSmokeResult()


def _write_run_pack(
    output_root: Path,
    *,
    run_id: str,
    final_net_value: float,
    max_drawdown: float,
    duration_sec: float,
    validation_decision: str | None = None,
    validation_summary: dict[str, object] | None = None,
    module: str = "strategy_library.generated.agent_demo_alpha",
    command: str = "backtest",
) -> dict[str, object]:
    return agent_result_pack.pack_run_result(
        backtest_result={
            "ok": True,
            "module": module,
            "run_id": run_id,
            "status": "completed",
            "reason": "",
            "final_net_value": final_net_value,
            "max_drawdown": max_drawdown,
            "signal_stock_count": 2,
            "duration_sec": duration_sec,
            "net_value_rows": 63,
            "trade_date_start": "2025-01-02",
            "trade_date_end": "2025-03-31",
            "log_path": f"output/logs/{run_id}.log",
            "run_meta_dir": f"output/run_meta/{run_id}",
        },
        validation_result={
            "ok": str(validation_decision or "").strip().lower() in {"pass", "promote", "approved"},
            "decision": validation_decision,
            "module": module,
            "summary": validation_summary or {},
        },
        request={
            "command": command,
            "module": module,
            "start_time": "20250102",
            "end_time": "20250331",
        },
        output_root=output_root,
    )


def test_build_generated_module_name_uses_agent_prefix() -> None:
    assert agent_runtime.build_generated_module_name("demo_alpha") == "strategy_library.generated.agent_demo_alpha"


def test_scaffold_strategy_module_creates_generated_file(tmp_path, monkeypatch) -> None:
    template_path = tmp_path / "template.py"
    template_path.write_text("# template\n", encoding="utf-8")

    monkeypatch.setitem(agent_runtime.TEMPLATE_PATHS, "basic", template_path)
    monkeypatch.setattr(agent_runtime, "ROOT", tmp_path)

    result = agent_runtime.scaffold_strategy_module("demo_alpha", template_name="basic")

    assert result["ok"] is True
    assert result["action"] == "created"
    assert result["module"] == "strategy_library.generated.agent_demo_alpha"
    assert Path(result["path"]).read_text(encoding="utf-8") == "# template\n"


def test_run_validation_adds_agent_runtime_metadata(monkeypatch) -> None:
    basic_template = agent_runtime.TEMPLATE_PATHS["basic"]
    monkeypatch.setattr(
        agent_runtime.openclaw_runtime,
        "run_validation",
        lambda module_name, protocol_path=None, output_root=None: {
            "ok": True,
            "module": module_name,
            "decision": "promote",
        },
    )

    monkeypatch.setattr(agent_runtime, "module_to_path", lambda module_name: basic_template)

    result = agent_runtime.run_validation("strategy_library.generated.agent_demo")

    assert result["ok"] is True
    assert result["adapter"] == "agent_runtime"
    assert result["backing_runtime"] == "integrations.openclaw.runtime"
    assert result["precheck"]["module_exists"] is True


def test_build_health_report_declares_transition_status() -> None:
    result = agent_runtime.build_health_report()

    assert result["ok"] is True
    assert result["adapter"] == "agent_runtime"
    assert result["status"] == "transition"
    assert result["backing_runtime"] == "integrations.openclaw.runtime"


def test_build_preflight_report_checks_templates_and_fixture(tmp_path, monkeypatch) -> None:
    basic_template = tmp_path / "template.py"
    generated_dir = tmp_path / "generated"
    protocol_path = tmp_path / "strategy_validation_protocol_template.json"
    fixture_root = tmp_path / "offline_fixture"
    basic_template.write_text("# basic\n", encoding="utf-8")
    generated_dir.mkdir()
    protocol_path.write_text("{}", encoding="utf-8")
    fixture_root.mkdir()

    monkeypatch.setattr(
        agent_runtime,
        "TEMPLATE_PATHS",
        {
            "basic": basic_template,
        },
    )
    monkeypatch.setattr(agent_runtime, "GENERATED_DIR", generated_dir)
    monkeypatch.setattr(agent_runtime, "DEFAULT_PROTOCOL_PATH", protocol_path)
    monkeypatch.setattr(offline_smoke_support, "FIXTURE_ROOT", fixture_root)

    result = agent_runtime.build_preflight_report()

    assert result["ok"] is True
    assert result["status"] == "preflight_ok"
    assert result["checks"]["offline_smoke_fixture_root"]["exists"] is True
    assert result["templates"]["basic"]["exists"] is True


def test_cli_health_prints_json(capsys) -> None:
    rc = agent_cli.main(["health"])
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["adapter"] == "agent_runtime"


def test_cli_preflight_prints_json(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        agent_cli,
        "build_preflight_report",
        lambda: {
            "ok": True,
            "status": "preflight_ok",
        },
    )

    rc = agent_cli.main(["preflight"])
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["status"] == "preflight_ok"


def test_cli_init_strategy_delegates_to_runtime(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        agent_cli,
        "scaffold_strategy_module",
        lambda name, template_name="basic", overwrite=False: {
            "ok": True,
            "name": name,
            "template": template_name,
            "overwrite": overwrite,
        },
    )

    rc = agent_cli.main(["init-strategy", "--name", "demo_alpha", "--template", "basic"])
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["name"] == "demo_alpha"


def test_cli_offline_smoke_can_pack_and_record_memory(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        agent_cli,
        "run_offline_smoke",
        lambda profile_timing=False, pack=False, request=None, record_memory=False: {
            "ok": True,
            "profile_timing": profile_timing,
            "pack": pack,
            "record_memory": record_memory,
            "request": request or {},
        },
    )

    rc = agent_cli.main(
        [
            "offline-smoke",
            "--profile-timing",
            "--pack",
            "--record-memory",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["profile_timing"] is True
    assert payload["pack"] is True
    assert payload["record_memory"] is True
    assert payload["request"]["command"] == "offline-smoke"


def test_pack_run_result_writes_expected_files(tmp_path) -> None:
    result = agent_result_pack.pack_run_result(
        backtest_result={
            "ok": True,
            "module": "strategy_library.generated.agent_demo_alpha",
            "run_id": "run-123",
            "status": "completed",
            "reason": "",
            "final_net_value": 1.23,
            "max_drawdown": 0.1,
            "signal_stock_count": 3,
            "log_path": "output/logs/backtest_run-123.log",
            "run_meta_dir": "output/run_meta",
        },
        validation_result={"ok": True, "decision": "promote"},
        request={"module": "strategy_library.generated.agent_demo_alpha"},
        output_root=tmp_path,
    )

    assert result["ok"] is True
    assert (tmp_path / "run-123" / "summary.json").exists()
    assert (tmp_path / "run-123" / "metrics.json").exists()
    assert (tmp_path / "run-123" / "diagnostics.json").exists()
    assert (tmp_path / "run-123" / "validation_summary.json").exists()
    assert (tmp_path / "run-123" / "artifacts_index.json").exists()


def test_record_experiment_writes_jsonl_and_best_candidates(tmp_path) -> None:
    result = agent_memory_store.record_experiment(
        backtest_result={
            "module": "strategy_library.generated.agent_demo_alpha",
            "run_id": "run-123",
            "status": "completed",
            "reason": "",
            "final_net_value": 1.23,
            "max_drawdown": 0.1,
            "signal_stock_count": 3,
            "duration_sec": 1.5,
        },
        validation_result={"ok": True, "decision": "promote"},
        request={"module": "strategy_library.generated.agent_demo_alpha"},
        pack_result={"run_dir": "output/agent_runs/run-123"},
        memory_root=tmp_path,
    )

    assert result["ok"] is True
    experiments_path = tmp_path / "experiments.jsonl"
    best_candidates_path = tmp_path / "best_candidates.json"
    assert experiments_path.exists()
    assert best_candidates_path.exists()
    assert "strategy_library.generated.agent_demo_alpha" in experiments_path.read_text(encoding="utf-8")


def test_cli_backtest_can_pack_and_record_memory(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        agent_cli,
        "run_backtest",
        lambda module, start_time, end_time, overrides=None, pack=False, request=None, record_memory=False: {
            "ok": True,
            "module": module,
            "pack": pack,
            "record_memory": record_memory,
            "request": request or {},
        },
    )

    rc = agent_cli.main(
        [
            "backtest",
            "--module",
            "strategy_library.generated.agent_demo_alpha",
            "--start-time",
            "20250102",
            "--end-time",
            "20250331",
            "--pack",
            "--record-memory",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["pack"] is True
    assert payload["record_memory"] is True


def test_runtime_run_backtest_can_pack_and_record_memory(monkeypatch, tmp_path) -> None:
    basic_template = agent_runtime.TEMPLATE_PATHS["basic"]
    monkeypatch.setattr(
        agent_runtime.openclaw_runtime,
        "run_backtest",
        lambda module_name, start_time, end_time, overrides=None: {
            "ok": True,
            "module": module_name,
            "run_id": "run-123",
            "status": "completed",
            "reason": "",
            "final_net_value": 1.11,
            "max_drawdown": 0.05,
            "signal_stock_count": 2,
            "log_path": "output/logs/backtest_run-123.log",
            "run_meta_dir": "output/run_meta",
        },
    )
    monkeypatch.setattr(agent_runtime, "module_to_path", lambda module_name: basic_template)

    result = agent_runtime.run_backtest(
        "strategy_library.generated.agent_demo_alpha",
        start_time="20250102",
        end_time="20250331",
        pack=True,
        record_memory=True,
        pack_output_root=tmp_path / "agent_runs",
        memory_root=tmp_path / "agent_memory",
        request={"module": "strategy_library.generated.agent_demo_alpha"},
    )

    assert result["ok"] is True
    assert "pack_result" in result
    assert "memory_result" in result
    assert (tmp_path / "agent_runs" / "run-123" / "summary.json").exists()
    assert (tmp_path / "agent_memory" / "experiments.jsonl").exists()
    assert result["precheck"]["date_range_valid"] is True


def test_runtime_run_offline_smoke_can_pack_and_record_memory(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(
        offline_smoke_support,
        "run_offline_smoke_backtest",
        lambda profile_timing=False: _FakeOfflineSmokeRun(),
    )

    result = agent_runtime.run_offline_smoke(
        profile_timing=True,
        pack=True,
        record_memory=True,
        pack_output_root=tmp_path / "agent_runs",
        memory_root=tmp_path / "agent_memory",
        request={"command": "offline-smoke"},
    )

    assert result["ok"] is True
    assert result["module"] == "strategy_library.builtin.offline_smoke"
    assert result["mode"] == "offline_fixture"
    assert result["trade_date_start"] == "20250102"
    assert result["trade_date_end"] == "20250331"
    assert result["stage_timings_sec"]["load_data"] == 0.1
    assert "pack_result" in result
    assert "memory_result" in result

    run_dir = Path(result["pack_result"]["run_dir"])
    assert (run_dir / "summary.json").exists()
    assert (tmp_path / "agent_memory" / "experiments.jsonl").exists()


def test_run_validation_fast_fails_when_module_is_missing(monkeypatch) -> None:
    monkeypatch.setattr(agent_runtime, "module_to_path", lambda module_name: Path("D:/missing/agent_demo.py"))
    monkeypatch.setattr(
        agent_runtime.openclaw_runtime,
        "run_validation",
        lambda *args, **kwargs: pytest.fail("run_validation should not be called after precheck failure"),
    )

    result = agent_runtime.run_validation("strategy_library.generated.agent_missing_demo")

    assert result["ok"] is False
    assert result["status"] == "validation_precheck_failed"
    assert result["error_stage"] == "precheck"
    assert result["error_code"] == "module_not_found"
    assert result["precheck"]["module_exists"] is False


def test_run_backtest_fast_fails_when_date_window_is_invalid(monkeypatch) -> None:
    basic_template = agent_runtime.TEMPLATE_PATHS["basic"]
    monkeypatch.setattr(agent_runtime, "module_to_path", lambda module_name: basic_template)
    monkeypatch.setattr(
        agent_runtime.openclaw_runtime,
        "run_backtest",
        lambda *args, **kwargs: pytest.fail("run_backtest should not be called after precheck failure"),
    )

    result = agent_runtime.run_backtest(
        "strategy_library.generated.agent_demo_alpha",
        start_time="20250331",
        end_time="20250102",
    )

    assert result["ok"] is False
    assert result["status"] == "backtest_precheck_failed"
    assert result["error_stage"] == "precheck"
    assert result["error_code"] == "invalid_date_window"
    assert result["precheck"]["date_range_valid"] is False


def test_run_validation_maps_runtime_load_failure(monkeypatch) -> None:
    basic_template = agent_runtime.TEMPLATE_PATHS["basic"]
    monkeypatch.setattr(agent_runtime, "module_to_path", lambda module_name: basic_template)
    monkeypatch.setattr(
        agent_runtime.openclaw_runtime,
        "run_validation",
        lambda module_name, protocol_path=None, output_root=None: {
            "ok": False,
            "module": module_name,
            "decision": "REJECT",
            "summary": {
                "decision": "REJECT",
                "required_case_failures": [
                    {
                        "case": "base_full",
                        "error": "load_strategy: invalid syntax (agent_demo.py, line 10)",
                        "status": "failed",
                    }
                ],
            },
        },
    )

    result = agent_runtime.run_validation("strategy_library.generated.agent_demo_alpha")

    assert result["ok"] is False
    assert result["status"] == "validation_runtime_failed"
    assert result["error_stage"] == "runtime"
    assert result["error_code"] == "module_load_failed"
    assert "invalid syntax" in result["reason"]


def test_run_validation_maps_gate_rejection(monkeypatch) -> None:
    basic_template = agent_runtime.TEMPLATE_PATHS["basic"]
    monkeypatch.setattr(agent_runtime, "module_to_path", lambda module_name: basic_template)
    monkeypatch.setattr(
        agent_runtime.openclaw_runtime,
        "run_validation",
        lambda module_name, protocol_path=None, output_root=None: {
            "ok": False,
            "module": module_name,
            "decision": "REJECT",
            "summary": {
                "decision": "REJECT",
                "required_case_failures": [],
                "hard_gate_count": 2,
            },
        },
    )

    result = agent_runtime.run_validation("strategy_library.generated.agent_demo_alpha")

    assert result["ok"] is False
    assert result["status"] == "validation_rejected"
    assert result["error_stage"] == "validation"
    assert result["error_code"] == "validation_rejected"


def test_run_backtest_maps_runtime_load_failure(monkeypatch) -> None:
    basic_template = agent_runtime.TEMPLATE_PATHS["basic"]
    monkeypatch.setattr(agent_runtime, "module_to_path", lambda module_name: basic_template)
    monkeypatch.setattr(
        agent_runtime.openclaw_runtime,
        "run_backtest",
        lambda module_name, start_time, end_time, overrides=None: {
            "ok": False,
            "module": module_name,
            "run_id": "run-failed",
            "status": "failed",
            "reason": "load_strategy: cannot import name 'foo' from 'bar'",
            "log_path": "output/logs/backtest_run-failed.log",
            "run_meta_dir": "output/run_meta",
        },
    )

    result = agent_runtime.run_backtest(
        "strategy_library.generated.agent_demo_alpha",
        start_time="20250102",
        end_time="20250331",
    )

    assert result["ok"] is False
    assert result["status"] == "failed"
    assert result["error_stage"] == "runtime"
    assert result["error_code"] == "module_load_failed"
    assert "cannot import name" in result["reason"]


def test_run_backtest_maps_execution_failure(monkeypatch) -> None:
    basic_template = agent_runtime.TEMPLATE_PATHS["basic"]
    monkeypatch.setattr(agent_runtime, "module_to_path", lambda module_name: basic_template)
    monkeypatch.setattr(
        agent_runtime.openclaw_runtime,
        "run_backtest",
        lambda module_name, start_time, end_time, overrides=None: {
            "ok": False,
            "module": module_name,
            "run_id": "run-failed",
            "status": "failed",
            "reason": "run_portfolio_backtest_result: division by zero",
            "log_path": "output/logs/backtest_run-failed.log",
            "run_meta_dir": "output/run_meta",
        },
    )

    result = agent_runtime.run_backtest(
        "strategy_library.generated.agent_demo_alpha",
        start_time="20250102",
        end_time="20250331",
    )

    assert result["ok"] is False
    assert result["error_stage"] == "runtime"
    assert result["error_code"] == "backtest_execution_failed"
    assert "division by zero" in result["reason"]


def test_runtime_compare_runs_returns_structured_winner(tmp_path) -> None:
    runs_root = tmp_path / "agent_runs"
    _write_run_pack(
        runs_root,
        run_id="run-001",
        final_net_value=1.10,
        max_drawdown=0.12,
        duration_sec=5.0,
        validation_decision="hold",
    )
    _write_run_pack(
        runs_root,
        run_id="run-002",
        final_net_value=1.25,
        max_drawdown=0.08,
        duration_sec=4.0,
        validation_decision="promote",
    )

    result = agent_runtime.compare_runs("run-001", "run-002", runs_root=runs_root)

    assert result["ok"] is True
    assert result["status"] == "compared"
    assert result["comparability"]["comparable_for_ranking"] is True
    assert result["preferred_run_id"] == "run-002"
    assert result["preferred_label"] == "candidate"
    assert result["deltas"]["final_net_value"]["better_run_id"] == "run-002"
    assert result["deltas"]["max_drawdown"]["better_run_id"] == "run-002"
    assert result["candidate"]["validation_decision"] == "promote"


def test_runtime_compare_runs_reports_missing_pack(tmp_path) -> None:
    result = agent_runtime.compare_runs("missing-a", "missing-b", runs_root=tmp_path / "agent_runs")

    assert result["ok"] is False
    assert result["status"] == "compare_failed"
    assert "artifact not found" in result["reason"]


def test_build_promotion_plan_ready_for_validated(tmp_path, monkeypatch) -> None:
    source_path = tmp_path / "strategy_library" / "generated" / "agent_demo_alpha.py"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "validated").mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "builtin").mkdir(parents=True, exist_ok=True)
    source_path.write_text("# demo\n", encoding="utf-8")

    monkeypatch.setattr(agent_runtime, "ROOT", tmp_path)
    monkeypatch.setattr(agent_promote, "ROOT", tmp_path)

    runs_root = tmp_path / "agent_runs"
    _write_run_pack(
        runs_root,
        run_id="run-001",
        final_net_value=1.20,
        max_drawdown=0.10,
        duration_sec=4.0,
        validation_decision="PASS",
        validation_summary={"decision": "PASS", "promotion_target": "strategy_library.validated"},
    )

    result = agent_promote.build_promotion_plan(
        "strategy_library.generated.agent_demo_alpha",
        run_ref="run-001",
        runs_root=runs_root,
        evidence={"smoke": "pass"},
    )

    assert result["ok"] is True
    assert result["status"] == "promotion_dry_run_ready"
    assert result["eligible"] is True
    assert result["source"]["scope"] == "generated"
    assert result["destination"]["module"] == "strategy_library.validated.agent_demo_alpha"
    assert result["validation"]["decision"] == "PASS"
    assert result["evidence"]["smoke"]["status"] == "pass"
    assert result["evidence"]["smoke"]["required"] is True


def test_build_promotion_plan_can_load_smoke_evidence_from_run_pack_ref(tmp_path, monkeypatch) -> None:
    source_path = tmp_path / "strategy_library" / "generated" / "agent_demo_alpha.py"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "validated").mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "builtin").mkdir(parents=True, exist_ok=True)
    source_path.write_text("# demo\n", encoding="utf-8")

    monkeypatch.setattr(agent_runtime, "ROOT", tmp_path)
    monkeypatch.setattr(agent_promote, "ROOT", tmp_path)

    runs_root = tmp_path / "agent_runs"
    _write_run_pack(
        runs_root,
        run_id="run-001",
        final_net_value=1.20,
        max_drawdown=0.10,
        duration_sec=4.0,
        validation_decision="PASS",
        validation_summary={"decision": "PASS", "promotion_target": "strategy_library.validated"},
    )
    _write_run_pack(
        runs_root,
        run_id="offline-smoke-001",
        final_net_value=1.05,
        max_drawdown=0.01,
        duration_sec=0.8,
        validation_decision=None,
        module="strategy_library.builtin.offline_smoke",
        command="offline-smoke",
    )

    result = agent_promote.build_promotion_plan(
        "strategy_library.generated.agent_demo_alpha",
        run_ref="run-001",
        runs_root=runs_root,
        evidence_refs={"smoke": "run:offline-smoke-001"},
    )

    assert result["ok"] is True
    assert result["evidence"]["smoke"]["status"] == "pass"
    assert result["evidence"]["smoke"]["source"].endswith("offline-smoke-001")
    assert result["evidence_refs"]["smoke"] == "run:offline-smoke-001"


def test_build_promotion_plan_auto_discovers_default_evidence_refs(tmp_path, monkeypatch) -> None:
    source_path = tmp_path / "strategy_library" / "generated" / "agent_demo_alpha.py"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "validated").mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "builtin").mkdir(parents=True, exist_ok=True)
    source_path.write_text("# demo\n", encoding="utf-8")

    monkeypatch.setattr(agent_runtime, "ROOT", tmp_path)
    monkeypatch.setattr(agent_promote, "ROOT", tmp_path)

    runs_root = tmp_path / "output" / "agent_runs"
    _write_run_pack(
        runs_root,
        run_id="run-001",
        final_net_value=1.20,
        max_drawdown=0.10,
        duration_sec=4.0,
        validation_decision="PASS",
        validation_summary={"decision": "PASS", "promotion_target": "strategy_library.validated"},
    )
    _write_run_pack(
        runs_root,
        run_id="offline_smoke_20260422_124547",
        final_net_value=1.05,
        max_drawdown=0.01,
        duration_sec=0.8,
        validation_decision=None,
        module="strategy_library.builtin.offline_smoke",
        command="offline-smoke",
    )

    evidence_root = tmp_path / "output" / "agent_evidence"
    evidence_root.mkdir(parents=True, exist_ok=True)
    topn_slice_json = evidence_root / "topn_slice_2025-05-16.json"
    topn_slice_json.write_text(
        json.dumps(
            {
                "ok": True,
                "status": "topn_slice_ok",
                "rows": 9,
            }
        ),
        encoding="utf-8",
    )
    regression_json = evidence_root / "curated_regression_integration_dry_run.json"
    regression_json.write_text(
        json.dumps(
            {
                "ok": True,
                "status": "completed",
                "groups": [{"name": "integration", "ok": True}],
            }
        ),
        encoding="utf-8",
    )

    result = agent_promote.build_promotion_plan(
        "strategy_library.generated.agent_demo_alpha",
        run_ref="run-001",
        runs_root=runs_root,
        required_evidence=["topn_slice", "regression"],
    )

    assert result["ok"] is True
    assert result["evidence"]["smoke"]["status"] == "pass"
    assert result["evidence"]["smoke"]["ref_origin"] == "auto_discovered"
    assert "auto-discovered from output/agent_runs/offline_smoke_20260422_124547" in result["evidence"]["smoke"]["note"]
    assert result["evidence"]["topn_slice"]["status"] == "pass"
    assert result["evidence"]["topn_slice"]["ref_origin"] == "auto_discovered"
    assert result["evidence"]["topn_slice"]["source"] == str(topn_slice_json.resolve())
    assert result["evidence"]["regression"]["status"] == "pass"
    assert result["evidence"]["regression"]["ref_origin"] == "auto_discovered"
    assert result["evidence"]["regression"]["source"] == str(regression_json.resolve())
    assert result["provided_evidence_refs"] == {}
    assert result["auto_discovered_evidence_refs"] == {
        "regression": "file:output/agent_evidence/curated_regression_integration_dry_run.json",
        "smoke": "run:offline_smoke_20260422_124547",
        "topn_slice": "file:output/agent_evidence/topn_slice_2025-05-16.json",
    }
    assert result["evidence_refs"] == result["auto_discovered_evidence_refs"]


def test_build_promotion_plan_keeps_explicit_evidence_refs_ahead_of_auto_discovery(tmp_path, monkeypatch) -> None:
    source_path = tmp_path / "strategy_library" / "generated" / "agent_demo_alpha.py"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "validated").mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "builtin").mkdir(parents=True, exist_ok=True)
    source_path.write_text("# demo\n", encoding="utf-8")

    monkeypatch.setattr(agent_runtime, "ROOT", tmp_path)
    monkeypatch.setattr(agent_promote, "ROOT", tmp_path)

    runs_root = tmp_path / "output" / "agent_runs"
    _write_run_pack(
        runs_root,
        run_id="run-001",
        final_net_value=1.20,
        max_drawdown=0.10,
        duration_sec=4.0,
        validation_decision="PASS",
        validation_summary={"decision": "PASS", "promotion_target": "strategy_library.validated"},
    )
    _write_run_pack(
        runs_root,
        run_id="offline_smoke_20260422_111111",
        final_net_value=1.02,
        max_drawdown=0.02,
        duration_sec=0.9,
        validation_decision=None,
        module="strategy_library.builtin.offline_smoke",
        command="offline-smoke",
    )
    _write_run_pack(
        runs_root,
        run_id="offline_smoke_20260422_124547",
        final_net_value=1.05,
        max_drawdown=0.01,
        duration_sec=0.8,
        validation_decision=None,
        module="strategy_library.builtin.offline_smoke",
        command="offline-smoke",
    )

    result = agent_promote.build_promotion_plan(
        "strategy_library.generated.agent_demo_alpha",
        run_ref="run-001",
        runs_root=runs_root,
        evidence_refs={"smoke": "run:offline_smoke_20260422_111111"},
    )

    assert result["ok"] is True
    assert result["evidence"]["smoke"]["status"] == "pass"
    assert result["evidence"]["smoke"]["ref_origin"] == "explicit"
    assert result["evidence"]["smoke"]["ref_target"] == "offline_smoke_20260422_111111"
    assert result["provided_evidence_refs"] == {"smoke": "run:offline_smoke_20260422_111111"}
    assert result["auto_discovered_evidence_refs"] == {}
    assert result["evidence_refs"]["smoke"] == "run:offline_smoke_20260422_111111"


def test_build_promotion_plan_can_disable_auto_discovery(tmp_path, monkeypatch) -> None:
    source_path = tmp_path / "strategy_library" / "generated" / "agent_demo_alpha.py"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "validated").mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "builtin").mkdir(parents=True, exist_ok=True)
    source_path.write_text("# demo\n", encoding="utf-8")

    monkeypatch.setattr(agent_runtime, "ROOT", tmp_path)
    monkeypatch.setattr(agent_promote, "ROOT", tmp_path)

    runs_root = tmp_path / "output" / "agent_runs"
    _write_run_pack(
        runs_root,
        run_id="run-001",
        final_net_value=1.20,
        max_drawdown=0.10,
        duration_sec=4.0,
        validation_decision="PASS",
        validation_summary={"decision": "PASS", "promotion_target": "strategy_library.validated"},
    )
    _write_run_pack(
        runs_root,
        run_id="offline_smoke_20260422_124547",
        final_net_value=1.05,
        max_drawdown=0.01,
        duration_sec=0.8,
        validation_decision=None,
        module="strategy_library.builtin.offline_smoke",
        command="offline-smoke",
    )

    evidence_root = tmp_path / "output" / "agent_evidence"
    evidence_root.mkdir(parents=True, exist_ok=True)
    (evidence_root / "topn_slice_2025-05-16.json").write_text(
        json.dumps({"ok": True, "status": "topn_slice_ok", "rows": 9}),
        encoding="utf-8",
    )

    result = agent_promote.build_promotion_plan(
        "strategy_library.generated.agent_demo_alpha",
        run_ref="run-001",
        runs_root=runs_root,
        auto_discover_evidence=False,
    )

    assert result["ok"] is False
    assert result["auto_discover_evidence"] is False
    assert result["provided_evidence_refs"] == {}
    assert result["auto_discovered_evidence_refs"] == {}
    assert result["evidence_refs"] == {}
    assert result["evidence"]["smoke"]["status"] == "not_provided"
    assert "evidence_missing:smoke" in result["unmet_requirements"]


def test_build_promotion_plan_reports_ambiguous_auto_discovery_for_required_smoke(tmp_path, monkeypatch) -> None:
    source_path = tmp_path / "strategy_library" / "generated" / "agent_demo_alpha.py"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "validated").mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "builtin").mkdir(parents=True, exist_ok=True)
    source_path.write_text("# demo\n", encoding="utf-8")

    monkeypatch.setattr(agent_runtime, "ROOT", tmp_path)
    monkeypatch.setattr(agent_promote, "ROOT", tmp_path)

    runs_root = tmp_path / "output" / "agent_runs"
    _write_run_pack(
        runs_root,
        run_id="run-001",
        final_net_value=1.20,
        max_drawdown=0.10,
        duration_sec=4.0,
        validation_decision="PASS",
        validation_summary={"decision": "PASS", "promotion_target": "strategy_library.validated"},
    )
    _write_run_pack(
        runs_root,
        run_id="offline_smoke_20260422_111111",
        final_net_value=1.02,
        max_drawdown=0.02,
        duration_sec=0.9,
        validation_decision=None,
        module="strategy_library.builtin.offline_smoke",
        command="offline-smoke",
    )
    _write_run_pack(
        runs_root,
        run_id="offline_smoke_20260422_124547",
        final_net_value=1.05,
        max_drawdown=0.01,
        duration_sec=0.8,
        validation_decision=None,
        module="strategy_library.builtin.offline_smoke",
        command="offline-smoke",
    )

    result = agent_promote.build_promotion_plan(
        "strategy_library.generated.agent_demo_alpha",
        run_ref="run-001",
        runs_root=runs_root,
    )

    assert result["ok"] is False
    assert result["evidence_refs"] == {}
    assert result["auto_discovered_evidence_refs"] == {}
    assert result["auto_discovery_issues"]["smoke"]["status"] == "ambiguous"
    assert result["auto_discovery_issues"]["smoke"]["candidate_count"] == 2
    assert result["auto_discovery_issues"]["smoke"]["candidate_refs"] == [
        "run:offline_smoke_20260422_124547",
        "run:offline_smoke_20260422_111111",
    ]
    assert "auto_discovery_ambiguous:smoke" in result["unmet_requirements"]
    assert any("multiple default smoke artifacts matched" in hint for hint in result["hints"])


def test_build_promotion_plan_blocks_without_required_smoke_evidence(tmp_path, monkeypatch) -> None:
    source_path = tmp_path / "strategy_library" / "generated" / "agent_demo_alpha.py"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "validated").mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "builtin").mkdir(parents=True, exist_ok=True)
    source_path.write_text("# demo\n", encoding="utf-8")

    monkeypatch.setattr(agent_runtime, "ROOT", tmp_path)
    monkeypatch.setattr(agent_promote, "ROOT", tmp_path)

    runs_root = tmp_path / "agent_runs"
    _write_run_pack(
        runs_root,
        run_id="run-001",
        final_net_value=1.20,
        max_drawdown=0.10,
        duration_sec=4.0,
        validation_decision="PASS",
        validation_summary={"decision": "PASS", "promotion_target": "strategy_library.validated"},
    )

    result = agent_promote.build_promotion_plan(
        "strategy_library.generated.agent_demo_alpha",
        run_ref="run-001",
        runs_root=runs_root,
    )

    assert result["ok"] is False
    assert result["status"] == "promotion_blocked"
    assert "evidence_missing:smoke" in result["unmet_requirements"]
    assert result["evidence"]["smoke"]["required"] is True
    assert result["evidence"]["smoke"]["blocking"] is True


def test_build_promotion_plan_can_load_file_based_evidence_refs(tmp_path, monkeypatch) -> None:
    source_path = tmp_path / "strategy_library" / "generated" / "agent_demo_alpha.py"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "validated").mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "builtin").mkdir(parents=True, exist_ok=True)
    source_path.write_text("# demo\n", encoding="utf-8")

    monkeypatch.setattr(agent_runtime, "ROOT", tmp_path)
    monkeypatch.setattr(agent_promote, "ROOT", tmp_path)

    runs_root = tmp_path / "agent_runs"
    _write_run_pack(
        runs_root,
        run_id="run-001",
        final_net_value=1.20,
        max_drawdown=0.10,
        duration_sec=4.0,
        validation_decision="PASS",
        validation_summary={"decision": "PASS", "promotion_target": "strategy_library.validated"},
    )

    topn_slice_json = tmp_path / "topn_slice.json"
    topn_slice_json.write_text(
        json.dumps(
            {
                "ok": True,
                "status": "topn_slice_ok",
                "rows": 9,
            }
        ),
        encoding="utf-8",
    )
    regression_json = tmp_path / "curated_regression.json"
    regression_json.write_text(
        json.dumps(
            {
                "ok": True,
                "status": "completed",
                "groups": [{"name": "integration", "ok": True}],
            }
        ),
        encoding="utf-8",
    )

    result = agent_promote.build_promotion_plan(
        "strategy_library.generated.agent_demo_alpha",
        run_ref="run-001",
        runs_root=runs_root,
        evidence={"smoke": "pass"},
        evidence_refs={
            "topn_slice": f"file:{topn_slice_json}",
            "regression": f"file:{regression_json}",
        },
        required_evidence=["topn_slice", "regression"],
    )

    assert result["ok"] is True
    assert result["evidence"]["topn_slice"]["status"] == "pass"
    assert result["evidence"]["regression"]["status"] == "pass"
    assert result["evidence"]["topn_slice"]["source"] == str(topn_slice_json.resolve())
    assert result["evidence"]["regression"]["source"] == str(regression_json.resolve())


def test_build_promotion_plan_marks_optional_evidence_required_when_requested(tmp_path, monkeypatch) -> None:
    source_path = tmp_path / "strategy_library" / "generated" / "agent_demo_alpha.py"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "validated").mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "builtin").mkdir(parents=True, exist_ok=True)
    source_path.write_text("# demo\n", encoding="utf-8")

    monkeypatch.setattr(agent_runtime, "ROOT", tmp_path)
    monkeypatch.setattr(agent_promote, "ROOT", tmp_path)

    runs_root = tmp_path / "agent_runs"
    _write_run_pack(
        runs_root,
        run_id="run-001",
        final_net_value=1.20,
        max_drawdown=0.10,
        duration_sec=4.0,
        validation_decision="PASS",
        validation_summary={"decision": "PASS", "promotion_target": "strategy_library.validated"},
    )

    result = agent_promote.build_promotion_plan(
        "strategy_library.generated.agent_demo_alpha",
        run_ref="run-001",
        runs_root=runs_root,
        evidence={"smoke": "pass", "topn_slice": "pass"},
        required_evidence=["topn_slice", "regression"],
    )

    assert result["ok"] is False
    assert "evidence_missing:regression" in result["unmet_requirements"]
    assert result["evidence"]["topn_slice"]["required"] is True
    assert result["evidence"]["topn_slice"]["passed"] is True
    assert result["evidence"]["regression"]["required"] is True
    assert result["evidence"]["regression"]["blocking"] is True


def test_build_promotion_plan_blocks_when_run_pack_module_mismatches(tmp_path, monkeypatch) -> None:
    source_path = tmp_path / "strategy_library" / "generated" / "agent_demo_alpha.py"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "validated").mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "builtin").mkdir(parents=True, exist_ok=True)
    source_path.write_text("# demo\n", encoding="utf-8")

    monkeypatch.setattr(agent_runtime, "ROOT", tmp_path)
    monkeypatch.setattr(agent_promote, "ROOT", tmp_path)

    runs_root = tmp_path / "agent_runs"
    _write_run_pack(
        runs_root,
        run_id="run-001",
        final_net_value=1.20,
        max_drawdown=0.10,
        duration_sec=4.0,
        validation_decision="PASS",
        validation_summary={"decision": "PASS", "promotion_target": "strategy_library.validated"},
        module="strategy_library.generated.agent_other_demo",
    )

    result = agent_promote.build_promotion_plan(
        "strategy_library.generated.agent_demo_alpha",
        run_ref="run-001",
        runs_root=runs_root,
        evidence={"smoke": "pass"},
    )

    assert result["ok"] is False
    assert "validation_module_mismatch" in result["unmet_requirements"]
    assert result["validation"]["module"] == "strategy_library.generated.agent_other_demo"


def test_promote_candidate_execute_requires_approval(tmp_path, monkeypatch) -> None:
    source_path = tmp_path / "strategy_library" / "generated" / "agent_demo_alpha.py"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "validated").mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "builtin").mkdir(parents=True, exist_ok=True)
    source_path.write_text("# demo\n", encoding="utf-8")

    monkeypatch.setattr(agent_runtime, "ROOT", tmp_path)
    monkeypatch.setattr(agent_promote, "ROOT", tmp_path)

    runs_root = tmp_path / "agent_runs"
    _write_run_pack(
        runs_root,
        run_id="run-001",
        final_net_value=1.20,
        max_drawdown=0.10,
        duration_sec=4.0,
        validation_decision="PASS",
        validation_summary={"decision": "PASS", "promotion_target": "strategy_library.validated"},
    )

    result = agent_promote.promote_candidate(
        "strategy_library.generated.agent_demo_alpha",
        run_ref="run-001",
        runs_root=runs_root,
        evidence={"smoke": "pass"},
        execute=True,
    )

    assert result["ok"] is False
    assert result["status"] == "promotion_blocked"
    assert "human_approval_required" in result["unmet_requirements"]
    assert not (tmp_path / "strategy_library" / "validated" / "agent_demo_alpha.py").exists()


def test_promote_candidate_execute_copies_into_validated(tmp_path, monkeypatch) -> None:
    source_path = tmp_path / "strategy_library" / "generated" / "agent_demo_alpha.py"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "validated").mkdir(parents=True, exist_ok=True)
    (tmp_path / "strategy_library" / "builtin").mkdir(parents=True, exist_ok=True)
    source_path.write_text("# demo\n", encoding="utf-8")

    monkeypatch.setattr(agent_runtime, "ROOT", tmp_path)
    monkeypatch.setattr(agent_promote, "ROOT", tmp_path)

    runs_root = tmp_path / "agent_runs"
    _write_run_pack(
        runs_root,
        run_id="run-001",
        final_net_value=1.20,
        max_drawdown=0.10,
        duration_sec=4.0,
        validation_decision="PASS",
        validation_summary={"decision": "PASS", "promotion_target": "strategy_library.validated"},
    )

    result = agent_promote.promote_candidate(
        "strategy_library.generated.agent_demo_alpha",
        run_ref="run-001",
        runs_root=runs_root,
        evidence={"smoke": "pass"},
        approved=True,
        execute=True,
    )

    target_path = tmp_path / "strategy_library" / "validated" / "agent_demo_alpha.py"
    assert result["ok"] is True
    assert result["status"] == "promotion_executed"
    assert result["action"] == "copied"
    assert target_path.exists()
    assert target_path.read_text(encoding="utf-8") == "# demo\n"


def test_cli_compare_runs_prints_json(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        agent_cli,
        "compare_runs",
        lambda baseline, candidate, runs_root=None: {
            "ok": True,
            "status": "compared",
            "baseline_run_id": baseline,
            "candidate_run_id": candidate,
            "runs_root": runs_root,
        },
    )

    rc = agent_cli.main(
        [
            "compare-runs",
            "--run-id",
            "run-001",
            "--run-id",
            "run-002",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["status"] == "compared"
    assert payload["baseline_run_id"] == "run-001"
    assert payload["candidate_run_id"] == "run-002"


def test_cli_promote_prints_json(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        agent_cli,
        "promote_candidate",
        lambda module, run_ref=None, runs_root=None, target="validated", evidence=None, evidence_refs=None, required_evidence=None, auto_discover_evidence=True, approved=False, execute=False, overwrite=False: {
            "ok": True,
            "module": module,
            "run_ref": run_ref,
            "target": target,
            "evidence": evidence or {},
            "evidence_refs": evidence_refs or {},
            "required_evidence": required_evidence or [],
            "auto_discover_evidence": auto_discover_evidence,
            "approved": approved,
            "execute": execute,
            "overwrite": overwrite,
        },
    )

    rc = agent_cli.main(
        [
            "promote",
            "--module",
            "strategy_library.generated.agent_demo_alpha",
            "--run-ref",
            "run-001",
            "--evidence",
            "smoke=pass",
            "--evidence-ref",
            "regression=file:output/regression.json",
            "--require-evidence",
            "regression",
            "--no-auto-evidence",
            "--approved",
            "--execute",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["module"] == "strategy_library.generated.agent_demo_alpha"
    assert payload["run_ref"] == "run-001"
    assert payload["evidence"]["smoke"] == "pass"
    assert payload["evidence_refs"]["regression"] == "file:output/regression.json"
    assert payload["required_evidence"] == ["regression"]
    assert payload["auto_discover_evidence"] is False
    assert payload["approved"] is True
    assert payload["execute"] is True


def test_mcp_tool_catalog_includes_compare_runs() -> None:
    response = agent_mcp.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/list",
            "params": {},
        }
    )

    assert response["result"]["tools"]
    tool_names = [tool["name"] for tool in response["result"]["tools"]]
    assert "health" in tool_names
    assert "compare_runs" in tool_names
    assert "promote_candidate" in tool_names


def test_mcp_handle_request_wraps_tool_result(monkeypatch) -> None:
    monkeypatch.setattr(
        agent_mcp,
        "dispatch_tool_call",
        lambda tool_name, arguments=None: {
            "ok": True,
            "tool_name": tool_name,
            "arguments": arguments or {},
        },
    )

    response = agent_mcp.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "health",
                "arguments": {},
            },
        }
    )

    assert response["result"]["isError"] is False
    assert response["result"]["structuredContent"]["tool_name"] == "health"
    assert response["result"]["content"][0]["type"] == "text"


def test_mcp_call_tool_prints_json(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        agent_mcp,
        "dispatch_tool_call",
        lambda tool_name, arguments=None: {
            "ok": True,
            "tool_name": tool_name,
            "arguments": arguments or {},
        },
    )

    rc = agent_mcp.main(["call-tool", "--tool", "health", "--arguments", "{}"])
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["tool_name"] == "health"


def test_mcp_dispatch_compare_runs_delegates(monkeypatch) -> None:
    monkeypatch.setattr(
        agent_mcp,
        "compare_runs",
        lambda baseline_run_ref, candidate_run_ref, runs_root=None: {
            "ok": True,
            "baseline_run_ref": baseline_run_ref,
            "candidate_run_ref": candidate_run_ref,
            "runs_root": runs_root,
        },
    )

    payload = agent_mcp.dispatch_tool_call(
        "compare_runs",
        {
            "baseline_run_ref": "run-a",
            "candidate_run_ref": "run-b",
            "runs_root": "tmp_runs",
        },
    )

    assert payload["ok"] is True
    assert payload["baseline_run_ref"] == "run-a"
    assert payload["candidate_run_ref"] == "run-b"


def test_mcp_dispatch_promote_candidate_delegates(monkeypatch) -> None:
    monkeypatch.setattr(
        agent_mcp,
        "promote_candidate",
        lambda module, run_ref=None, runs_root=None, target="validated", evidence=None, evidence_refs=None, required_evidence=None, auto_discover_evidence=True, approved=False, execute=False, overwrite=False: {
            "ok": True,
            "module": module,
            "run_ref": run_ref,
            "runs_root": runs_root,
            "target": target,
            "evidence": evidence or {},
            "evidence_refs": evidence_refs or {},
            "required_evidence": required_evidence or [],
            "auto_discover_evidence": auto_discover_evidence,
            "approved": approved,
            "execute": execute,
            "overwrite": overwrite,
        },
    )

    payload = agent_mcp.dispatch_tool_call(
        "promote_candidate",
        {
            "module": "strategy_library.generated.agent_demo_alpha",
            "run_ref": "run-001",
            "runs_root": "tmp_runs",
            "target": "validated",
            "evidence": {"smoke": "pass"},
            "evidence_refs": {"regression": "file:output/regression.json"},
            "required_evidence": ["topn_slice"],
            "auto_discover_evidence": False,
            "approved": True,
            "execute": True,
        },
    )

    assert payload["ok"] is True
    assert payload["module"] == "strategy_library.generated.agent_demo_alpha"
    assert payload["run_ref"] == "run-001"
    assert payload["runs_root"] == "tmp_runs"
    assert payload["evidence"]["smoke"] == "pass"
    assert payload["evidence_refs"]["regression"] == "file:output/regression.json"
    assert payload["required_evidence"] == ["topn_slice"]
    assert payload["auto_discover_evidence"] is False
    assert payload["approved"] is True
    assert payload["execute"] is True
