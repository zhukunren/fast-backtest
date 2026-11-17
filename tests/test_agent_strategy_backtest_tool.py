from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.agent_strategy_backtest as agent_strategy_backtest
from backtest.result import CurveMetrics, RunDiagnostics
from config import get_config
from tests_support.run_result_factory import assess_result, curve_result, single_result

pytestmark = pytest.mark.unit


def test_attempt_sources_survive_edits_and_reused_output_directory(tmp_path, monkeypatch):
    import hashlib

    _patch_roots(monkeypatch, tmp_path)
    candidate = tmp_path / "strategy_library/generated/preserved.py"
    candidate.parent.mkdir(parents=True)
    candidate.write_text(GOOD_STRATEGY_SOURCE, encoding="utf-8")
    original = candidate.read_bytes()
    monkeypatch.setattr(
        agent_strategy_backtest, "_load_runtime_deps", lambda: (_ for _ in ()).throw(RuntimeError("offline"))
    )
    arguments = dict(
        module_or_path="strategy_library.generated.preserved",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
    )
    first = agent_strategy_backtest.run_agent_strategy_backtest(**arguments)
    saved = Path(first["source_snapshot"]["path"])
    assert saved.read_bytes() == original
    assert first["identity"]["strategy_source_sha256"] == hashlib.sha256(original).hexdigest()
    candidate.write_text("def invalid(:\n", encoding="utf-8")
    second = agent_strategy_backtest.run_agent_strategy_backtest(**arguments)
    assert second["status"] == "compile_failed"
    assert saved.read_bytes() == original
    assert Path(second["source_snapshot"]["path"]).read_bytes() == candidate.read_bytes()
    assert saved != Path(second["source_snapshot"]["path"])


def test_source_changed_during_run_cannot_be_a_qualified_result(tmp_path, monkeypatch):
    _patch_roots(monkeypatch, tmp_path)
    candidate = tmp_path / "strategy_library/generated/changing.py"
    candidate.parent.mkdir(parents=True)
    candidate.write_text(GOOD_STRATEGY_SOURCE, encoding="utf-8")
    original = candidate.read_bytes()

    def execute(**kwargs):
        candidate.write_text("# edited while running\n" + GOOD_STRATEGY_SOURCE, encoding="utf-8")
        return {
            "ok": True,
            "status": "completed",
            "output_dir": str(tmp_path / "run"),
            "audit": {"status": "pass"},
            "contract_check": {"ok": True},
            "objective": {"passed": True},
        }

    monkeypatch.setattr(agent_strategy_backtest, "_run_agent_strategy_backtest_once", execute)
    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.changing",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
    )
    assert result["status"] == "source_changed_during_run"
    assert result["stages"]["source_identity"]["status"] == "fail"
    assert result["run_valid"] is False
    assert result["targets_met"] is None
    assert Path(result["source_snapshot"]["path"]).read_bytes() == original


def test_corrupted_saved_source_cannot_certify_a_completed_run(tmp_path, monkeypatch):
    _patch_roots(monkeypatch, tmp_path)
    candidate = tmp_path / "strategy_library/generated/corrupt.py"
    candidate.parent.mkdir(parents=True)
    candidate.write_text(GOOD_STRATEGY_SOURCE, encoding="utf-8")

    def execute(**kwargs):
        next((tmp_path / "run/strategy_source").glob("*.py")).write_bytes(b"corrupted")
        return {
            "ok": True,
            "status": "completed",
            "output_dir": str(tmp_path / "run"),
            "audit": {"status": "pass"},
            "contract_check": {"ok": True},
            "objective": {"passed": True},
        }

    monkeypatch.setattr(agent_strategy_backtest, "_run_agent_strategy_backtest_once", execute)
    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.corrupt",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
    )
    assert result["run_valid"] is False
    assert result["source_snapshot"]["matches_original_after_run"] is True
    assert result["source_snapshot"]["matches_saved_content_after_run"] is False


GOOD_STRATEGY_SOURCE = """
import numpy as np
from strategies.api import BaseStrategy, FeatureBatch, SignalBatch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "agent_demo",
    "hypothesis": "Positive close-open momentum can rank short-term continuation.",
    "sort_spec": ["-score"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "universe_assumption": {"source": "runtime", "filters": {"exclude_bj": True}},
    "validation": {
        "train_period": ["2020-01-01", "2023-12-31"],
        "test_period": ["2024-01-01", "2025-12-31"],
    },
    "expected_market_regimes": ["trend"],
}

class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def compute_features(self, panel):
        return FeatureBatch(columns={"score": np.ones(panel.row_count)})

    def compute_signals(self, panel):
        buy = panel.column("close") > panel.column("open")
        sell = panel.column("close") < panel.column("open")
        return SignalBatch(buy_raw=buy, sell_raw=sell, columns={})
"""

MISSING_STRATEGY_EXPORT_SOURCE = GOOD_STRATEGY_SOURCE.split("\nclass Strategy(", maxsplit=1)[0]


def _patch_roots(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(agent_strategy_backtest, "ROOT", tmp_path)
    monkeypatch.setattr(agent_strategy_backtest, "GENERATED_DIR", tmp_path / "strategy_library" / "generated")
    monkeypatch.setattr(agent_strategy_backtest, "DEFAULT_OUTPUT_ROOT", tmp_path / "output" / "agent_strategy_runs")


def test_dynamic_target_weight_requests_full_execution_artifacts(monkeypatch) -> None:
    from backtest.engines.contracts import resolve_execution

    executions = [resolve_execution(engine, "curve") for engine in ("target_weight", "TARGET_WEIGHT", "broker")]
    monkeypatch.setattr(
        "backtest.engines.contracts.engine_definition",
        lambda *_args, **_kwargs: pytest.fail("artifact policy re-queried the catalog"),
    )
    assert [agent_strategy_backtest._dynamic_execution_artifact_policy(execution) for execution in executions] == [
        "full",
        "full",
        None,
    ]


def test_iteration_diagnostics_read_only_current_result_and_preserve_missing_values(monkeypatch) -> None:
    def reject_path_read(*args, **kwargs):
        raise AssertionError("diagnostic projection must not open paths from metadata")

    monkeypatch.setattr(agent_strategy_backtest, "_read_json_file", reject_path_read)
    result = agent_strategy_backtest._iteration_diagnostics_from_result(
        None, {"actual_segment_trade_count": 0}, {"use_index_timing": False}
    )
    assert result["selection"]["observations"]["trade_count"] == 0
    assert result["holding"]["status"] == "not_collected"
    assert result["cost"]["observations"]["total_cost"] is None
    assert result["timing"]["observations"]["index_timing_enabled"] is False
    assert result["timing"]["observations"]["blocked_candidate_count"] is None


def test_fixed_allocation_contract_checks_actual_execution_and_refuses_promotion():
    import pandas as pd

    from backtest.decisions.contracts import TargetWeightDecisionArtifacts
    from backtest.engines.contracts import resolve_execution
    from backtest.result import CurvePayload, RebalanceExecutionArtifacts

    weights = {"300001.SZ": 1.0}
    execution = RebalanceExecutionArtifacts(
        equity_curve=pd.DataFrame(),
        orders_df=pd.DataFrame(),
        fills_df=pd.DataFrame(),
        daily_state_df=pd.DataFrame(),
        positions_df=pd.DataFrame(),
        diagnostics={"target_weights": weights},
    )
    result = SimpleNamespace(
        payload=CurvePayload("fixed_rebalance", TargetWeightDecisionArtifacts(weights), None, None, execution)
    )
    policy = resolve_execution("fixed_rebalance", "curve")
    assert agent_strategy_backtest._fixed_allocation_contract(result, strict=False, execution=policy)["ok"] is True
    assert agent_strategy_backtest._fixed_allocation_contract(result, strict=True, execution=policy)["ok"] is False
    execution.diagnostics["target_weights"] = {"300002.SZ": 1.0}
    assert agent_strategy_backtest._fixed_allocation_contract(result, strict=False, execution=policy)["ok"] is False


def test_single_metrics_come_from_result_curve_and_remain_missing_without_output():
    import pandas as pd

    result = single_result(frame=pd.DataFrame({"sum_net_value": [1.0, 0.9, 1.2]}))
    metrics = agent_strategy_backtest._metrics_from_result(result)
    assert metrics["mode"] == "single"
    assert metrics["final_net_value"] == 1.2
    assert metrics["cum_return"] == pytest.approx(0.2)
    assert metrics["max_drawdown"] == pytest.approx(0.1)
    empty_metrics = agent_strategy_backtest._metrics_from_result(single_result())
    assert empty_metrics["final_net_value"] is None
    assert empty_metrics["cum_return"] is None
    assert empty_metrics["max_drawdown"] is None


@pytest.mark.parametrize("factory", [curve_result, assess_result])
def test_metrics_without_output_preserve_existing_feedback_defaults(factory):
    result = replace(factory(signal_stock_count=3), duration_sec=1.5, timings_sec={"portfolio": 0.2})
    assert agent_strategy_backtest._metrics_from_result(result) == {
        "mode": "",
        "final_net_value": None,
        "cum_return": None,
        "max_drawdown": None,
        "signal_stock_count": 0,
        "duration_sec": 1.5,
        "actual_segment_trade_count": 0,
        "actual_segment_avg_trade_return": 0.0,
        "actual_segment_win_rate": 0.0,
        "stage_timings_sec": {},
    }


def test_target_weight_curve_overrides_lock_the_supported_execution_contract() -> None:
    overrides = agent_strategy_backtest.target_weight_curve_overrides({"portfolio.max_single_position_pct": 0.3})

    assert overrides["portfolio.engine"] == "target_weight"
    assert overrides["run.run_mode"] == "curve"
    assert overrides["run.signal_available_at"] == "after_close"
    assert overrides["run.exec_buy_timing"] == "next_open"
    assert overrides["run.exec_sell_timing"] == "next_open"
    assert overrides["run.exec_shift_t1"] is True
    assert overrides["trade_constraints.enable_volume_limit"] is False
    assert overrides["portfolio.max_single_position_pct"] == 0.3

    with pytest.raises(ValueError, match="conflicts with --override"):
        agent_strategy_backtest.target_weight_curve_overrides({"run.exec_sell_timing": "signal_close"})


def test_target_weight_assess_overrides_lock_the_same_execution_contract() -> None:
    overrides = agent_strategy_backtest.target_weight_assess_overrides({"portfolio.max_single_position_pct": 0.3})

    assert overrides["portfolio.engine"] == "target_weight"
    assert overrides["run.run_mode"] == "assess"
    assert overrides["run.signal_available_at"] == "after_close"
    assert overrides["run.exec_buy_timing"] == "next_open"
    assert overrides["run.exec_sell_timing"] == "next_open"
    assert overrides["run.exec_shift_t1"] is True
    assert overrides["trade_constraints.enable_volume_limit"] is False
    with pytest.raises(ValueError, match="target_weight run_mode"):
        agent_strategy_backtest.target_weight_execution_overrides(run_mode="single")


def test_agent_cli_forwards_target_weight_curve_contract(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    captured: dict[str, object] = {}

    def fake_run(**kwargs):
        captured.update(kwargs)
        return {"ok": True, "status": "completed"}

    monkeypatch.setattr(agent_strategy_backtest, "run_agent_strategy_backtest", fake_run)

    rc = agent_strategy_backtest.main(
        [
            "--module",
            "strategy_library.builtin.target_weight_smoke",
            "--start-time",
            "20250102",
            "--end-time",
            "20250331",
            "--target-weight-curve",
            "--override",
            "portfolio.max_single_position_pct=0.3",
        ]
    )

    assert rc == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    overrides = captured["extra_overrides"]
    assert overrides["portfolio.engine"] == "target_weight"
    assert overrides["run.run_mode"] == "curve"
    assert overrides["portfolio.max_single_position_pct"] == 0.3


def test_agent_cli_forwards_target_weight_assess_contract(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    captured: dict[str, object] = {}

    def fake_run(**kwargs):
        captured.update(kwargs)
        return {"ok": True, "status": "completed"}

    monkeypatch.setattr(agent_strategy_backtest, "run_agent_strategy_backtest", fake_run)

    rc = agent_strategy_backtest.main(
        [
            "--module",
            "strategy_library.builtin.target_weight_smoke",
            "--start-time",
            "20250102",
            "--end-time",
            "20250331",
            "--target-weight-assess",
        ]
    )

    assert rc == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    overrides = captured["extra_overrides"]
    assert overrides["portfolio.engine"] == "target_weight"
    assert overrides["run.run_mode"] == "assess"


def _descriptor_for(strategy):
    from strategies.api import get_strategy_risk_config, get_strategy_spec

    return SimpleNamespace(
        strategy=strategy,
        spec=get_strategy_spec(module=strategy),
        risk_control=get_strategy_risk_config(module=strategy),
    )


def test_agent_strategy_backtest_rejects_non_generated_strategy_by_default(tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    custom_path = tmp_path / "strategy_library" / "custom" / "demo.py"
    custom_path.parent.mkdir(parents=True)
    custom_path.write_text(GOOD_STRATEGY_SOURCE, encoding="utf-8")

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.custom.demo",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
    )

    assert result["ok"] is False
    assert result["status"] == "precheck_failed"
    assert result["precheck"]["in_generated"] is False
    assert result["precheck"]["issues"][0]["code"] == "strategy_scope_violation"
    assert result["suggested_decision"] == "reject"
    assert result["decision_authority"] == "advisory"
    assert result["codex_override_allowed"] is True


def test_draft_static_diagnostics_do_not_block_framework(tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "generated" / "bad.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(
        "from config import get_config\n\ndef build_panel_features(panel):\n    get_config()\n    return panel.copy()\n\ndef build_panel_signals(panel):\n    return panel.copy()\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        agent_strategy_backtest,
        "_load_runtime_deps",
        lambda: (_ for _ in ()).throw(RuntimeError("draft reached framework")),
    )

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.bad",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
    )

    assert result["ok"] is False
    assert result["status"] == "framework_import_failed"
    assert result["request"]["static_check_profile"] == "draft"
    assert result["static_check"]["ok"] is True
    assert result["static_check"]["diagnostics_ok"] is False
    assert any(
        issue["code"] == "forbidden_global_config"
        for report in result["static_check"]["reports"]
        for issue in report["issues"]
    )
    assert (tmp_path / "run" / "summary.json").exists()


def test_incomplete_candidate_reaches_draft_framework_but_promotion_blocks(tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "generated" / "missing_export.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(MISSING_STRATEGY_EXPORT_SOURCE, encoding="utf-8")

    monkeypatch.setattr(
        agent_strategy_backtest,
        "_load_runtime_deps",
        lambda: (_ for _ in ()).throw(RuntimeError("draft reached framework")),
    )

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.missing_export",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
    )

    assert result["ok"] is False
    assert result["status"] == "framework_import_failed"
    assert result["request"]["static_check_profile"] == "draft"
    assert result["static_check"]["profile"] == "draft"
    assert result["static_check"]["strict_authoring"] is False

    promotion_result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.missing_export",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "promotion_run",
        promotion_check=True,
    )

    request = json.loads((tmp_path / "promotion_run" / "request.json").read_text(encoding="utf-8"))
    static_artifact = json.loads((tmp_path / "promotion_run" / "static_check.json").read_text(encoding="utf-8"))
    assert promotion_result["status"] == "promotion_check_failed"
    assert promotion_result["failure_stage"] == "promotion_check"
    assert any(
        issue["code"] == "missing_strategy_export"
        for report in promotion_result["static_check"]["reports"]
        for issue in report["issues"]
    )
    assert request["static_check_profile"] == "promotion"
    assert static_artifact["profile"] == "promotion"
    assert static_artifact["skipped"] is False


def test_allow_outside_generated_keeps_draft_profile(tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "custom" / "outside_candidate.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(MISSING_STRATEGY_EXPORT_SOURCE, encoding="utf-8")

    monkeypatch.setattr(
        agent_strategy_backtest,
        "_load_runtime_deps",
        lambda: (_ for _ in ()).throw(RuntimeError("outside draft reached framework")),
    )

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.custom.outside_candidate",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
        allow_outside_generated=True,
    )

    assert result["status"] == "framework_import_failed"
    assert result["precheck"]["allow_outside_generated"] is True
    assert result["request"]["static_check_profile"] == "draft"
    assert result["static_check"]["profile"] == "draft"


def test_skip_static_check_is_a_distinct_recorded_debug_profile(tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "generated" / "debug_candidate.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(MISSING_STRATEGY_EXPORT_SOURCE, encoding="utf-8")

    def _fake_get_config(*, reload=False):
        return get_config(reload=reload)

    def _fake_run(*args, **kwargs):
        raise RuntimeError("debug profile reached runtime")

    monkeypatch.setattr(agent_strategy_backtest, "_load_runtime_deps", lambda: (_fake_get_config, _fake_run))

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.debug_candidate",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
        skip_static_check=True,
    )

    static_artifact = json.loads((tmp_path / "run" / "static_check.json").read_text(encoding="utf-8"))
    assert result["status"] == "runtime_exception"
    assert result["request"]["static_check_profile"] == "skipped"
    assert result["static_check"] == static_artifact
    assert static_artifact["profile"] == "skipped"
    assert static_artifact["skipped"] is True


def test_skip_static_check_cannot_bypass_source_security(tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "generated" / "unsafe_debug.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text("import pathlib\n", encoding="utf-8")
    monkeypatch.setattr(
        agent_strategy_backtest, "_load_runtime_deps", lambda: pytest.fail("unsafe source must not reach framework")
    )

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.unsafe_debug",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
        skip_static_check=True,
    )

    assert result["status"] == "security_check_failed"
    assert result["failure_stage"] == "security"
    assert result["static_check"]["profile"] == "skipped"
    assert result["static_check"]["security"]["status"] == "fail"


def test_compile_failure_is_recorded_before_framework(tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "generated" / "compile_bad.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text("def build_panel_signals(panel):\n    return dict(value=1, value=2)\n", encoding="utf-8")
    monkeypatch.setattr(
        agent_strategy_backtest, "_load_runtime_deps", lambda: pytest.fail("compile failure must not reach framework")
    )

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.compile_bad",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
    )

    assert result["status"] == "compile_failed"
    assert result["failure_stage"] == "compile"
    assert result["error_type"] == "SyntaxError"
    assert (tmp_path / "run" / "summary.json").is_file()
    assert (tmp_path / "run" / "static_check.json").is_file()


@pytest.mark.parametrize(
    ("reason", "expected_status", "expected_stage"),
    [
        ("load_strategy.import: top-level boom", "import_failed", "import"),
        ("load_strategy.loader: Strategy is invalid", "loader_failed", "loader"),
    ],
)
def test_framework_load_failures_preserve_stage(reason, expected_status, expected_stage, tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "generated" / "load_bad.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(MISSING_STRATEGY_EXPORT_SOURCE, encoding="utf-8")

    def _fake_get_config(*, reload=False):
        return get_config(reload=reload)

    def _fake_run(*args, **kwargs):
        return SimpleNamespace(
            ctx=SimpleNamespace(
                run_id="load-failed",
                tag_log_path="",
                run_meta_dir=tmp_path / "run" / "runtime" / "run_meta",
                meta={"extra": {"status": "failed", "reason": reason}},
            ),
            strategy=None,
            result=None,
        )

    monkeypatch.setattr(agent_strategy_backtest, "_load_runtime_deps", lambda: (_fake_get_config, _fake_run))

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.load_bad",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
    )

    assert result["status"] == expected_status
    assert result["failure_stage"] == expected_stage
    assert result["reason"] == reason
    assert result["stages"]["framework"]["status"] == "fail"


def test_agent_strategy_backtest_success_writes_artifacts_and_evaluates_objective(tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "generated" / "agent_demo.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(GOOD_STRATEGY_SOURCE, encoding="utf-8")

    seen: dict[str, object] = {}

    class _FakeStrategy:
        STRATEGY_META = {
            "name": "agent_demo",
            "hypothesis": "Positive close-open momentum can rank short-term continuation.",
            "sort_spec": ["-score"],
            "portfolio_num_j": 2,
            "portfolio_num_i": 2,
            "required_fields": ["trade_date", "stock_code", "open", "close"],
            "universe_assumption": {"source": "runtime", "filters": {"exclude_bj": True}},
            "validation": {"train_period": ["2020-01-01", "2023-12-31"], "test_period": ["2024-01-01", "2025-12-31"]},
            "expected_market_regimes": ["trend"],
        }

    run_result = replace(
        curve_result(
            metrics=CurveMetrics(5.25, 0.30, 20, 0.08, 0.60),
            signal_stock_count=12,
            duration_sec=1.5,
            timings_sec={"portfolio": 0.2},
        ),
        diagnostics=RunDiagnostics(
            values={
                "iteration_observations": {
                    "selection": {"fill_count": 30},
                    "cost": {"commission": 12.0},
                    "concentration": {"slot_count": 4, "top1_slot_profit_share": 0.9},
                },
                "signal_pipeline": {
                    "finalization": {
                        "candidates_before_timing": 5,
                        "candidates_after_timing": 2,
                        "blocked_candidate_count": 3,
                    }
                },
            }
        ),
    )

    def _fake_get_config(*, reload=False):
        seen["reload"] = reload
        return get_config(reload=reload)

    def _fake_run(request, *, raw_print, print_summary, runtime_host):
        strategy = _FakeStrategy()
        descriptor = _descriptor_for(strategy)
        seen["request"] = request
        assert print_summary is False
        raw_print("suppressed")
        run_meta_dir = tmp_path / "run" / "runtime" / "run_meta"
        run_meta_dir.mkdir(parents=True)
        audit_path = run_meta_dir / "run-001_audit_research.json"
        robustness_path = run_meta_dir / "run-001_robustness.json"
        compiled_plan_path = run_meta_dir / "run-001_compiled_plan.json"
        audit_path.write_text(
            json.dumps(
                {
                    "status": "warn",
                    "issue_count": 1,
                    "warning_count": 1,
                    "error_count": 0,
                    "issues": [
                        {
                            "severity": "warning",
                            "code": "data_manifest_missing",
                            "message": "demo warning",
                            "phase": "pre_run",
                            "source": "run_protocol",
                        }
                    ],
                    "section_summary": [
                        {"name": "pre_run", "status": "warn", "issue_count": 1, "warning_count": 1, "error_count": 0}
                    ],
                }
            ),
            encoding="utf-8",
        )
        robustness_path.write_text(
            json.dumps(
                {
                    "status": "pass",
                    "multi_start_enabled": True,
                    "multi_start": {"robust_score": 0.91},
                    "result": {"final_net_value": 5.25},
                    "config": {"multi_start_max_starts": 3},
                }
            ),
            encoding="utf-8",
        )
        compiled_plan_path.write_text(
            json.dumps(
                {
                    "strategy_spec_hash": "spec-hash",
                    "compiled_plan_hash": "plan-hash",
                    "config_hash": "config-hash",
                    "universe": {"stock_count": 2, "stock_code_list": ["000001.SZ", "000002.SZ"]},
                }
            ),
            encoding="utf-8",
        )
        return SimpleNamespace(
            ctx=SimpleNamespace(
                run_id="run-001",
                diagnostic_report={
                    "trade_diagnostics": {"trade_count": 999, "fill_count": 30},
                    "concentration": {"slot_count": 4, "top1_slot_profit_share": 999.0},
                    "iteration_observations": {"selection": {"fill_count": 999}, "cost": {"commission": 999.0}},
                },
                tag_log_path=tmp_path / "run" / "runtime" / "logs" / "backtest_run-001.log",
                run_meta_dir=run_meta_dir,
                meta={
                    "universe": {"stock_count": 2, "stock_code_list": ["000001.SZ", "000002.SZ"]},
                    "audit": {"status": "warn", "issue_count": 1, "warning_count": 1, "error_count": 0},
                    "robustness": {"status": "pass", "multi_start_enabled": True, "robust_score": 0.91},
                    "artifacts": {
                        "audit_research_path": str(audit_path),
                        "robustness_path": str(robustness_path),
                        "compiled_plan_path": str(compiled_plan_path),
                    },
                    "experiment_registry": {"ok": True, "experiments_jsonl": str(run_meta_dir / "experiments.jsonl")},
                },
                strategy_descriptor=descriptor,
            ),
            strategy=strategy,
            result=run_result,
        )

    monkeypatch.setattr(agent_strategy_backtest, "_load_runtime_deps", lambda: (_fake_get_config, _fake_run))

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.agent_demo",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
        panel_source="parquet",
        min_return=4.0,
        max_drawdown=0.35,
        min_win_rate=0.55,
        min_slots=(2, 2),
    )

    assert result["ok"] is True
    assert result["run_id"] == "run-001"
    assert result["request"]["static_check_profile"] == "draft"
    assert result["static_check"]["profile"] == "draft"
    assert result["static_check"]["strict_authoring"] is False
    assert result["promotion_ready"] is False
    assert result["metrics"]["cum_return"] == pytest.approx(4.25)
    diagnostics = result["diagnostics_summary"]
    assert diagnostics["selection"]["observations"]["trade_count"] == 20
    assert diagnostics["selection"]["observations"]["fill_count"] == 30
    assert diagnostics["selection"]["observations"]["top1_slot_profit_share"] == 0.9
    assert diagnostics["cost"]["observations"]["commission"] == 12.0
    assert diagnostics["cost"]["observations"]["total_cost"] is None
    assert diagnostics["timing"]["observations"]["candidates_before_timing"] == 5
    assert diagnostics["timing"]["observations"]["candidates_after_timing"] == 2
    assert diagnostics["timing"]["observations"]["blocked_candidate_count"] == 3
    assert result["objective"]["passed"] is True
    assert result["contract_check"]["status"] == "pass"
    assert result["audit"]["status"] == "warn"
    assert result["audit"]["issues"][0]["code"] == "data_manifest_missing"
    assert result["robustness"]["status"] == "pass"
    assert result["robustness"]["robust_score"] == pytest.approx(0.91)
    assert result["universe"]["stock_count"] == 2
    assert result["compiled_plan"]["compiled_plan_hash"] == "plan-hash"
    assert result["experiment_registry"]["ok"] is True
    assert result["suggested_decision"] == "stop"
    assert "decision" not in result
    assert "next_action" not in result
    assert result["suggested_next_action"] == "stop_and_preserve"
    assert result["suggested_decision_reason"] == "first_valid_target_pass"
    assert result["decision_authority"] == "advisory"
    assert result["codex_override_allowed"] is True
    assert result["evidence_policy"]["json_artifacts_role"] == "stable_index"
    assert "source_code" in result["evidence_policy"]["first_class_evidence"]
    assert result["evidence_policy"]["codex_may_inspect_full_workspace"] is True
    assert seen["request"].config.panel.source == "parquet"
    assert seen["request"].config.paths.signal_data.name == "signal_data"
    assert json.loads((tmp_path / "run" / "summary.json").read_text(encoding="utf-8"))["ok"] is True
    assert (tmp_path / "run" / "overrides.json").exists()
    assert (tmp_path / "run" / "metrics.json").exists()
    assert (tmp_path / "run" / "contract_check.json").exists()
    assert (tmp_path / "run" / "protocol.json").exists()
    assert (tmp_path / "run" / "objective.json").exists()


@pytest.mark.parametrize(
    ("contract_ok", "expected_status", "expected_promotion_ready"),
    [(True, "completed", True), (False, "promotion_contract_failed", False)],
)
def test_promotion_runtime_contract_controls_result_and_artifacts(
    contract_ok, expected_status, expected_promotion_ready, tmp_path, monkeypatch
) -> None:
    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "generated" / "promotion_demo.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text("Strategy = object()\n", encoding="utf-8")

    def _promotion_static_check(path, *, profile):
        assert Path(path) == strategy_path
        assert profile == "promotion"
        return {
            "ok": True,
            "blocking_ok": True,
            "diagnostics_ok": True,
            "profile": "promotion",
            "strict_authoring": True,
            "static_diagnostics_blocking": True,
            "skipped": False,
            "reports": [],
            "compile": {"ok": True, "status": "pass"},
            "security": {"ok": True, "status": "pass"},
            "blocking_issues": [],
            "promotion_ready": True,
        }

    def _contract_check(strategy, *, strict):
        assert strict is True
        return {
            "ok": contract_ok,
            "status": "pass" if contract_ok else "fail",
            "strict": True,
            "issues": (
                []
                if contract_ok
                else [
                    {"severity": "error", "code": "missing_hypothesis", "message": "promotion hypothesis is required"}
                ]
            ),
        }

    result_payload = curve_result(
        metrics=CurveMetrics(1.25, 0.10, 4, 0.02, 0.5), signal_stock_count=3, duration_sec=0.1
    )

    def _fake_get_config(*, reload=False):
        return get_config(reload=reload)

    def _fake_run(*args, **kwargs):
        descriptor = SimpleNamespace(
            spec=SimpleNamespace(to_dict=lambda: {}), risk_control=SimpleNamespace(to_dict=lambda: {})
        )
        return SimpleNamespace(
            ctx=SimpleNamespace(
                run_id="promotion-run",
                tag_log_path="",
                run_meta_dir=tmp_path / "run" / "runtime" / "run_meta",
                meta={"audit": {"status": "pass"}, "robustness": {"status": "pass"}},
                strategy_descriptor=descriptor,
            ),
            strategy=object(),
            result=result_payload,
        )

    monkeypatch.setattr(agent_strategy_backtest, "run_static_check", _promotion_static_check)
    monkeypatch.setattr(agent_strategy_backtest, "_contract_check_from_descriptor", _contract_check)
    monkeypatch.setattr(agent_strategy_backtest, "_load_runtime_deps", lambda: (_fake_get_config, _fake_run))

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.promotion_demo",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
        promotion_check=True,
        min_return=0.0,
    )

    summary = json.loads((tmp_path / "run" / "summary.json").read_text(encoding="utf-8"))
    stages = json.loads((tmp_path / "run" / "execution_stages.json").read_text(encoding="utf-8"))
    assert result["status"] == expected_status
    assert result["ok"] is contract_ok
    assert result["promotion_ready"] is expected_promotion_ready
    assert result["contract_check"]["ok"] is contract_ok
    assert stages["promotion_contract"]["status"] == ("pass" if contract_ok else "fail")
    assert summary["status"] == expected_status
    assert summary["promotion_ready"] is expected_promotion_ready
    if contract_ok:
        assert result["failure_stage"] == ""
        assert result["failure_code"] == ""
    else:
        assert result["failure_stage"] == "promotion_contract"
        assert result["failure_code"] == "promotion_contract_failed"


def test_agent_strategy_backtest_suggestion_iterates_when_objective_fails() -> None:
    suggestion = agent_strategy_backtest._derive_iteration_suggestion(
        runtime_ok=True,
        objective={"passed": False, "unmet": ["cum_return"]},
        contract_check={"ok": True, "status": "pass", "issues": []},
        audit={"status": "pass"},
        robustness={"status": "pass"},
    )

    assert suggestion["suggested_decision"] == "iterate"
    assert suggestion["suggested_next_action"] == "revise_strategy"
    assert "cum_return" in suggestion["suggested_decision_reason"]
    assert "decision" not in suggestion
    assert "next_action" not in suggestion


def test_agent_strategy_backtest_promotion_contract_rejects_minimal_meta() -> None:
    strategy = SimpleNamespace(STRATEGY_META={"sort_spec": ["-score"], "portfolio_num_j": 1, "portfolio_num_i": 1})

    descriptor = _descriptor_for(strategy)
    contract_check = agent_strategy_backtest._contract_check_from_descriptor(descriptor, strict=True)
    suggestion = agent_strategy_backtest._derive_iteration_suggestion(
        runtime_ok=True,
        objective={"passed": True, "unmet": []},
        contract_check=contract_check,
        audit={"status": "pass"},
        robustness={"status": "pass"},
    )

    assert contract_check["status"] == "fail"
    assert suggestion["suggested_decision"] == "reject"
    assert suggestion["suggested_next_action"] == "fix_contract"
    assert "decision" not in suggestion
    assert "next_action" not in suggestion


def test_agent_strategy_backtest_cli_exposes_current_static_profiles() -> None:
    parser = agent_strategy_backtest.build_arg_parser()
    required = [
        "--module",
        "strategy_library.generated.legacy_candidate",
        "--start-time",
        "20240101",
        "--end-time",
        "20240131",
    ]

    promotion_args = parser.parse_args([*required, "--promotion"])
    assert promotion_args.promotion is True
    with pytest.raises(SystemExit) as exc_info:
        parser.parse_args([*required, "--promotion", "--skip-static-check"])
    assert exc_info.value.code == 2


def test_agent_strategy_backtest_cli_rejects_sensitive_overrides(tmp_path, capsys) -> None:
    json_out = tmp_path / "summary.json"

    rc = agent_strategy_backtest.main(
        [
            "--module",
            "strategy_library.generated.agent_demo",
            "--start-time",
            "20240101",
            "--end-time",
            "20240131",
            "--override",
            "tushare.token=secret",
            "--json-out",
            str(json_out),
        ]
    )

    stdout_payload = json.loads(capsys.readouterr().out)
    file_payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert rc == 1
    assert stdout_payload["status"] == "argument_failed"
    assert "sensitive override" in stdout_payload["reason"]
    assert stdout_payload["decision_authority"] == "advisory"
    assert stdout_payload["suggested_decision"] == "reject"
    assert "decision" not in stdout_payload
    assert "next_action" not in stdout_payload
    assert file_payload == stdout_payload


@pytest.mark.parametrize(
    "item",
    [
        "strategy.module=strategy_library.generated.other",
        "backtest.start_time=19900101",
        "panel.source=mysql",
        "panel.path=outside.parquet",
        "paths.output=outside",
    ],
)
def test_agent_strategy_backtest_rejects_identity_and_storage_overrides(item) -> None:
    with pytest.raises(ValueError, match="identity or storage override"):
        agent_strategy_backtest.parse_override_items([item])


@pytest.mark.parametrize("candidate_count", [0, 7])
def test_iteration_timing_counts_use_current_result_without_report(candidate_count) -> None:
    counts = {
        "candidates_before_timing": candidate_count,
        "candidates_after_timing": 0,
        "blocked_candidate_count": candidate_count,
        "private_path": "not-public",
    }
    current_result = SimpleNamespace(diagnostics=SimpleNamespace(values={"signal_pipeline": {"finalization": counts}}))
    summary = agent_strategy_backtest._iteration_diagnostics_from_result(
        current_result, {}, {"use_index_timing": True, "use_board_timing": False, "cross_section_specs": []}
    )
    timing = summary["timing"]
    assert timing["status"] == "available"
    for field in ("candidates_before_timing", "candidates_after_timing", "blocked_candidate_count"):
        assert timing["observations"][field] == counts[field]
    assert "not-public" not in str(summary)


@pytest.mark.parametrize("enabled", [False, True])
def test_memory_stage_sampler_is_optional_and_stops_on_exception(tmp_path, monkeypatch, enabled):
    import threading

    monkeypatch.setenv("CODEX_BACKTEST_MEMORY_DIAGNOSTICS", "1" if enabled else "0")
    sampled = threading.Event()
    original = agent_strategy_backtest._write_json

    def write(path, payload):
        original(path, payload)
        sampled.set()

    monkeypatch.setattr(agent_strategy_backtest, "_write_json", write)
    with pytest.raises(ValueError, match="backtest failed"):
        with agent_strategy_backtest._memory_stage_diagnostics(tmp_path):
            if enabled:
                assert sampled.wait(2)
            raise ValueError("backtest failed")
    assert not any(t.name == "backtest-memory-stage" for t in threading.enumerate())
    if enabled:
        stage = json.loads((tmp_path / "memory_stage.json").read_text())
        assert stage["stage"] == stage["stack"][0]
        assert 1 <= len(stage["stack"]) <= 12
        assert all(not s.startswith((".venv/", ".local_tools/")) for s in stage["stack"])
    else:
        assert not (tmp_path / "memory_stage.json").exists()
