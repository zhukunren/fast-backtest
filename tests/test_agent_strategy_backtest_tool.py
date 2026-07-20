from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.agent_strategy_backtest as agent_strategy_backtest
from core.research_campaign import get_campaign, initialize_campaign
from tools.agent_strategy_evidence import archive_candidate_source


pytestmark = pytest.mark.unit


GOOD_STRATEGY_SOURCE = '''
STRATEGY_META = {
    "name": "agent_demo",
    "hypothesis": "Positive close-open momentum can rank short-term continuation.",
    "sort_spec": ["-score"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "required_fields": ["trade_date", "stock_code", "open", "close"],
    "universe_assumption": {"source": "runtime", "filters": {"exclude_bj": True}},
    "validation": {
        "train_period": ["2020-01-01", "2023-12-31"],
        "test_period": ["2024-01-01", "2025-12-31"],
    },
    "expected_market_regimes": ["trend"],
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = (df["close"] > df["open"]).fillna(False)
    sell_cond = (df["close"] < df["open"]).fillna(False)
    return df
'''


def _patch_roots(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(agent_strategy_backtest, "ROOT", tmp_path)
    monkeypatch.setattr(agent_strategy_backtest, "GENERATED_DIR", tmp_path / "strategy_library" / "generated")
    monkeypatch.setattr(agent_strategy_backtest, "DEFAULT_OUTPUT_ROOT", tmp_path / "output" / "agent_strategy_runs")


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


def test_agent_strategy_backtest_static_failure_skips_runtime(tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "generated" / "bad.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(
        "from config import get_config\n\ndef trade_function(df):\n    get_config()\n    return df\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        agent_strategy_backtest,
        "_load_runtime_deps",
        lambda: pytest.fail("runtime should not run after static check failure"),
    )

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.bad",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
    )

    assert result["ok"] is False
    assert result["status"] == "static_check_failed"
    assert any(
        issue["code"] == "forbidden_global_config"
        for report in result["static_check"]["reports"]
        for issue in report["issues"]
    )
    assert (tmp_path / "run" / "summary.json").exists()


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
            "validation": {
                "train_period": ["2020-01-01", "2023-12-31"],
                "test_period": ["2024-01-01", "2025-12-31"],
            },
            "expected_market_regimes": ["trend"],
        }

    class _FakeResult:
        mode = "curve"
        final_net_value = 5.25
        max_drawdown = 0.30
        signal_stock_count = 12
        duration_sec = 1.5
        actual_segment_trade_count = 20
        actual_segment_avg_trade_return = 0.08
        actual_segment_win_rate = 0.60

        def stage_timings_or_empty(self):
            return {"portfolio": 0.2}

    def _fake_get_config(*, reload=False):
        seen["reload"] = reload
        return SimpleNamespace()

    def _fake_run(base_cfg, overrides, raw_print, print_summary):
        seen["base_cfg"] = base_cfg
        seen["overrides"] = dict(overrides)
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
                        {
                            "name": "pre_run",
                            "status": "warn",
                            "issue_count": 1,
                            "warning_count": 1,
                            "error_count": 0,
                        }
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
                    "experiment_registry": {
                        "ok": True,
                        "experiments_jsonl": str(run_meta_dir / "experiments.jsonl"),
                    },
                },
            ),
            strategy=_FakeStrategy(),
            result=_FakeResult(),
        )

    monkeypatch.setattr(agent_strategy_backtest, "_load_runtime_deps", lambda: (_fake_get_config, _fake_run))

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.agent_demo",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
        panel_source="parquet",
        n_jobs="2",
        mysql_stock_db="stock_week_data",
        mysql_daily_fields="amount, pct_chg,amount",
        min_return=4.0,
        max_drawdown=0.35,
        min_win_rate=0.55,
        min_slots=(2, 2),
        agent_run_manifest={
            "schema_version": 1,
            "agent": "codex",
            "model": "test-model",
            "session_id": "session-001",
            "prompt_sha256": "a" * 64,
            "transcript_sha256": "b" * 64,
        },
    )

    assert result["ok"] is True
    assert result["run_id"] == "run-001"
    assert result["metrics"]["cum_return"] == pytest.approx(4.25)
    assert result["objective"]["passed"] is True
    assert result["contract_check"]["status"] == "pass"
    assert result["audit"]["status"] == "warn"
    assert result["audit"]["issues"][0]["code"] == "data_manifest_missing"
    assert result["robustness"]["status"] == "pass"
    assert result["robustness"]["robust_score"] == pytest.approx(0.91)
    assert result["universe"]["stock_count"] == 2
    assert result["compiled_plan"]["compiled_plan_hash"] == "plan-hash"
    assert result["experiment_registry"]["ok"] is True
    assert result["suggested_decision"] == "watch"
    assert "decision" not in result
    assert "next_action" not in result
    assert result["suggested_next_action"] == "inspect_protocol_evidence"
    assert result["suggested_decision_reason"] == "audit=warn"
    assert result["decision_authority"] == "advisory"
    assert result["codex_override_allowed"] is True
    assert result["evidence_policy"]["json_artifacts_role"] == "stable_index"
    assert "source_code" in result["evidence_policy"]["first_class_evidence"]
    assert result["evidence_policy"]["codex_may_inspect_full_workspace"] is True
    assert seen["overrides"]["panel.source"] == "parquet"
    assert seen["overrides"]["joblib.n_jobs"] == 2
    assert seen["overrides"]["mysql.stock_db"] == "stock_week_data"
    assert seen["overrides"]["mysql.daily_fields"] == ("amount", "pct_chg")
    assert seen["overrides"]["paths.signal_data"] == "signal_data"
    assert result["request"]["mysql_stock_db"] == "stock_week_data"
    assert result["request"]["mysql_daily_fields"] == "amount, pct_chg,amount"
    assert result["candidate_evidence"]["source"]["sha256"]
    assert result["candidate_evidence"]["agent_run"]["model"] == "test-model"
    assert (tmp_path / "run" / "candidate_source.py").read_text(encoding="utf-8") == GOOD_STRATEGY_SOURCE
    assert (tmp_path / "run" / "agent_run_manifest.json").exists()
    assert json.loads((tmp_path / "run" / "summary.json").read_text(encoding="utf-8"))["ok"] is True
    assert (tmp_path / "run" / "overrides.json").exists()
    assert (tmp_path / "run" / "metrics.json").exists()
    assert (tmp_path / "run" / "contract_check.json").exists()
    assert (tmp_path / "run" / "protocol.json").exists()
    assert (tmp_path / "run" / "objective.json").exists()


def test_agent_strategy_backtest_archives_source_before_static_failure(tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "generated" / "bad_archive.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text("from config import get_config\n", encoding="utf-8")

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.bad_archive",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
    )

    assert result["status"] == "static_check_failed"
    assert (tmp_path / "run" / "candidate_source.py").read_text(encoding="utf-8") == "from config import get_config\n"


def test_archive_candidate_source_hash_is_content_deterministic(tmp_path) -> None:
    source_path = tmp_path / "generated" / "candidate.py"
    source_path.parent.mkdir(parents=True)
    source_bytes = b'def trade_function(df):\r\n    return df.copy()\r\n'
    source_path.write_bytes(source_bytes)

    first = archive_candidate_source(source_path, output_dir=tmp_path / "run-a")
    second = archive_candidate_source(source_path, output_dir=tmp_path / "run-b")
    expected_sha256 = hashlib.sha256(source_bytes).hexdigest()

    assert first["sha256"] == expected_sha256
    assert second["sha256"] == expected_sha256
    assert first["size_bytes"] == len(source_bytes)
    for payload in (first, second):
        archive_path = Path(payload["archive_path"])
        assert archive_path.read_bytes() == source_bytes
        assert hashlib.sha256(archive_path.read_bytes()).hexdigest() == payload["sha256"]


def test_campaign_contract_mismatch_stops_before_agent_run(tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "generated" / "campaign_candidate.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(GOOD_STRATEGY_SOURCE, encoding="utf-8")
    campaign_db = tmp_path / "campaigns.sqlite3"
    registered_contract = agent_strategy_backtest._build_research_contract(
        start_time="20240101",
        end_time="20241231",
        panel_source="parquet",
        panel_path="",
        mysql_stock_db=None,
        mysql_daily_fields=None,
        min_return=1.0,
        max_drawdown=0.30,
        min_win_rate=None,
        min_slots=None,
        extra_overrides=None,
    )
    initialize_campaign(
        campaign_db,
        campaign_id="paper-campaign",
        max_candidates=2,
        sealed_protocol_sha256="a" * 64,
        research_contract=registered_contract,
    )
    monkeypatch.setattr(
        agent_strategy_backtest,
        "_run_agent_strategy_backtest_once",
        lambda **kwargs: pytest.fail("agent run must not start after campaign contract mismatch"),
    )

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.campaign_candidate",
        start_time="20240101",
        end_time="20251231",
        output_dir=tmp_path / "run",
        min_return=1.0,
        max_drawdown=0.30,
        campaign_id="paper-campaign",
        candidate_id="candidate-a",
        campaign_db=campaign_db,
    )

    assert result["ok"] is False
    assert result["status"] == "campaign_precheck_failed"
    assert "does not match" in result["reason"]
    assert get_campaign(campaign_db, campaign_id="paper-campaign")["candidate_count"] == 0
    assert not (tmp_path / "run").exists()


def test_agent_run_manifest_rejects_sensitive_keys(tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "generated" / "manifest.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(GOOD_STRATEGY_SOURCE, encoding="utf-8")

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.manifest",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
        agent_run_manifest={"model": "test-model", "api_token": "must-not-persist"},
    )

    assert result["status"] == "evidence_failed"
    assert "sensitive key" in result["reason"]
    assert not (tmp_path / "run" / "agent_run_manifest.json").exists()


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


def test_agent_strategy_backtest_strict_contract_rejects_legacy_meta() -> None:
    strategy = SimpleNamespace(
        STRATEGY_META={
            "sort_spec": ["-score"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }
    )

    contract_check = agent_strategy_backtest._contract_check_from_strategy(strategy, strict=True)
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
            "mysql.password=secret",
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
        "joblib.n_jobs=16",
        "paths.output=outside",
        "mysql.stock_db=stock_week_data",
        "mysql.daily_fields=amount,pct_chg",
    ],
)
def test_agent_strategy_backtest_rejects_identity_and_storage_overrides(item) -> None:
    with pytest.raises(ValueError, match="identity or storage override"):
        agent_strategy_backtest.parse_override_items([item])
