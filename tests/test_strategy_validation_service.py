from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests_support.run_result_factory import curve_result  # noqa: E402
from app.strategy_validation.models import StrategyValidationCase, StrategyValidationProtocol  # noqa: E402
from app.strategy_validation.runner import run_validation_case  # noqa: E402
from app.strategy_validation.gates import build_verdict, evaluate_gates  # noqa: E402
from app.strategy_validation.protocol import load_protocol, protocol_to_dict  # noqa: E402
from app.strategy_validation_service import StrategyValidationService  # noqa: E402
from config import apply_config_overrides, get_config  # noqa: E402
from core.research_campaign import (  # noqa: E402
    freeze_shortlist,
    get_campaign,
    initialize_campaign,
    register_candidate,
)
from core.research_identity import sha256_file, stable_hash, strategy_source_identity  # noqa: E402
from tests_support.offline_smoke_support import OFFLINE_SMOKE_STOCK_CODE  # noqa: E402
from tests_support.offline_smoke_support import prepare_sample_data, with_test_env  # noqa: E402


pytestmark = pytest.mark.integration


def test_load_protocol_parses_cases_and_gates(tmp_path):
    protocol_path = tmp_path / "protocol.json"
    protocol_path.write_text(
        json.dumps(
            {
                "version": "test-v1",
                "description": "test protocol",
                "promotion_target": "strategy_library.validated",
                "defaults": {
                    "overrides": {
                        "run.fast_pipeline": True,
                    }
                },
                "cases": [
                    {
                        "name": "base_full",
                        "description": "base",
                        "start_time": "20240101",
                        "end_time": "20241231",
                        "gate_required": True,
                        "overrides": {
                            "diagnostics.multi_start_enabled": True,
                        },
                    },
                    {
                        "name": "cost_stress_full",
                        "description": "cost",
                        "start_time": "20240101",
                        "end_time": "20241231",
                        "gate_required": True,
                        "overrides": {
                            "transaction_cost.enable": True,
                        },
                    },
                ],
                "gates": [
                    {
                        "name": "base_trade_count",
                        "kind": "threshold",
                        "case": "base_full",
                        "path": "result.actual_segment_trade_count",
                        "op": ">=",
                        "value": 30,
                        "level": "hard",
                    },
                    {
                        "name": "cost_drop_cap",
                        "kind": "max_relative_drop",
                        "case": "cost_stress_full",
                        "base_case": "base_full",
                        "path": "result.final_net_value",
                        "value": 0.2,
                        "level": "hard",
                    },
                    {
                        "name": "wf_pass_fraction",
                        "kind": "min_fraction_pass",
                        "case": "wf_*",
                        "path": "result.cum_return",
                        "op": ">=",
                        "value": 0.0,
                        "min_fraction": 0.7,
                        "level": "hard",
                    },
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    protocol = load_protocol(protocol_path)

    assert protocol.version == "test-v1"
    assert protocol.promotion_target == "strategy_library.validated"
    assert len(protocol.cases) == 2
    assert protocol.cases[0].name == "base_full"
    assert protocol.cases[0].overrides["diagnostics.multi_start_enabled"] is True
    assert len(protocol.gates) == 3
    assert protocol.gates[1].kind == "max_relative_drop"
    assert protocol.gates[1].base_case == "base_full"
    assert protocol.gates[2].kind == "min_fraction_pass"
    assert protocol.gates[2].min_fraction == 0.7


def test_default_protocol_full_windows_start_on_available_trading_day() -> None:
    protocol = load_protocol(ROOT / "docs" / "validation" / "strategy_validation_protocol_template.json")
    starts = {case.name: case.start_time for case in protocol.cases}

    assert starts["base_full"] == "20240102"
    assert starts["cost_stress_full"] == "20240102"
    assert starts["broker_replay_full"] == "20240102"


def test_evaluate_gates_and_build_verdict_support_threshold_and_relative_drop():
    case_results = {
        "base_full": {
            "name": "base_full",
            "gate_required": True,
            "status": "completed",
            "error": "",
            "result": {
                "final_net_value": 1.50,
                "cum_return": 0.50,
                "actual_segment_trade_count": 40,
            },
            "diagnostics": {
                "concentration": {
                    "top1_slot_profit_share": 0.84,
                }
            },
            "meta": {"audit": {"status": "pass"}},
        },
        "cost_stress_full": {
            "name": "cost_stress_full",
            "gate_required": True,
            "status": "completed",
            "error": "",
            "result": {
                "final_net_value": 1.32,
                "cum_return": 0.32,
                "actual_segment_trade_count": 33,
            },
            "diagnostics": {},
            "meta": {"audit": {"status": "pass"}},
        },
        "broker_replay_full": {
            "name": "broker_replay_full",
            "gate_required": False,
            "status": "failed",
            "error": "broker replay failed",
            "result": {},
            "diagnostics": {},
        },
    }
    protocol = load_protocol(
        ROOT / "docs" / "validation" / "strategy_validation_protocol_template.json"
    )
    gates = (
        next(item for item in protocol.gates if item.name == "base_trade_count"),
        next(item for item in protocol.gates if item.name == "base_top1_concentration_cap"),
        next(item for item in protocol.gates if item.name == "cost_final_net_value_drop_cap"),
        next(item for item in protocol.gates if item.name == "broker_replay_observation"),
    )

    gate_results = evaluate_gates(case_results, gates)
    verdict = build_verdict(case_results, gate_results, protocol)

    gate_status = {item["name"]: item for item in gate_results}
    assert gate_status["base_trade_count"]["passed"] is True
    assert gate_status["base_top1_concentration_cap"]["passed"] is True
    assert gate_status["cost_final_net_value_drop_cap"]["passed"] is True
    assert abs(float(gate_status["cost_final_net_value_drop_cap"]["relative_drop"]) - 0.12) < 1e-12
    assert gate_status["broker_replay_observation"]["passed"] is False
    assert verdict["passed"] is True
    assert verdict["required_case_failures"] == []
    assert len(verdict["warn_gate_failures"]) == 1


@pytest.mark.parametrize(
    "audit_meta",
    [{"audit": {"status": "fail"}}, {"audit": {"status": "error"}}, {}],
)
def test_build_verdict_rejects_failed_or_missing_required_audit(audit_meta) -> None:
    protocol = StrategyValidationProtocol(
        version="v1",
        description="",
        promotion_target="strategy_library.validated",
        defaults={},
        cases=(),
        gates=(),
    )
    case_results = {
        "required": {
            "status": "completed",
            "gate_required": True,
            "error": "",
            "meta": audit_meta,
        }
    }

    verdict = build_verdict(case_results, [], protocol)

    assert verdict["passed"] is False
    assert verdict["decision"] == "REJECT"
    assert verdict["trust_failures"][0]["kind"] == "research_audit"


def test_evaluate_gates_supports_walk_forward_group_gates():
    case_results = {
        "wf_001": {
            "status": "completed",
            "gate_required": True,
            "result": {"cum_return": 0.10, "max_drawdown": 0.08},
            "diagnostics": {},
            "meta": {"audit": {"status": "pass"}},
        },
        "wf_002": {
            "status": "completed",
            "gate_required": True,
            "result": {"cum_return": -0.02, "max_drawdown": 0.18},
            "diagnostics": {},
            "meta": {"audit": {"status": "fail"}},
        },
        "wf_003": {
            "status": "completed",
            "gate_required": True,
            "result": {"cum_return": 0.03, "max_drawdown": 0.12},
            "diagnostics": {},
        },
    }
    gates = load_protocol(
        ROOT / "docs" / "validation" / "strategy_validation_protocol_template.json"
    ).gates
    group_gates = (
        type(gates[0])(
            name="wf_return_fraction",
            kind="min_fraction_pass",
            case="wf_*",
            path="result.cum_return",
            value=0.0,
            op=">=",
            level="hard",
            min_fraction=0.6,
        ),
        type(gates[0])(
            name="wf_worst_drawdown",
            kind="worst_case_threshold",
            case="wf_*",
            path="result.max_drawdown",
            value=0.20,
            op="<=",
            level="hard",
        ),
    )

    results = evaluate_gates(case_results, group_gates)
    by_name = {item["name"]: item for item in results}

    assert by_name["wf_return_fraction"]["passed"] is True
    assert by_name["wf_return_fraction"]["actual"] == pytest.approx(2 / 3)
    assert by_name["wf_worst_drawdown"]["actual"] == pytest.approx(0.18)
    assert by_name["wf_worst_drawdown"]["passed"] is True


def test_run_validation_case_reads_failed_reason_from_session_meta(monkeypatch, tmp_path: Path) -> None:
    protocol = StrategyValidationProtocol(
        version="v1",
        description="",
        promotion_target="strategy_library.validated",
        defaults={"overrides": {"run.fast_pipeline": True}},
        cases=(),
        gates=(),
    )
    case = StrategyValidationCase(
        name="base_case",
        description="base",
        start_time="20240101",
        end_time="20240131",
        gate_required=True,
        overrides={},
    )
    cfg = SimpleNamespace(
        backtest=SimpleNamespace(start_time="20240101", end_time="20240131"),
        paths=SimpleNamespace(repo_root=tmp_path),
    )
    outcome = SimpleNamespace(
        result=None,
        ctx=SimpleNamespace(
            run_id="validation_run",
            run_meta_dir=tmp_path / "run_meta",
            diagnostic_path=None,
            diagnostic_report={},
            meta={"extra": {"reason": "config_validation: missing strategy.module"}},
            tag_log_path=tmp_path / "validation.log",
        ),
    )

    monkeypatch.setattr(
        "app.strategy_validation.runner.apply_config_overrides",
        lambda base_cfg, overrides: SimpleNamespace(
            backtest=SimpleNamespace(
                start_time=overrides["backtest.start_time"],
                end_time=overrides["backtest.end_time"],
            ),
            paths=base_cfg.paths,
        ),
    )

    result = run_validation_case(
        session=lambda *args, **kwargs: outcome,
        base_cfg=cfg,
        module="strategies.demo",
        protocol=protocol,
        case=case,
        root_dir=tmp_path,
    )

    assert result["status"] == "failed"
    assert result["error"] == "config_validation: missing strategy.module"


def test_run_validation_case_reaches_v1_session_with_case_overrides(tmp_path: Path) -> None:
    protocol = StrategyValidationProtocol(
        version="v1",
        description="",
        promotion_target="strategy_library.validated",
        defaults={"overrides": {"run.fast_pipeline": True}},
        cases=(),
        gates=(),
    )
    case = StrategyValidationCase(
        name="base_case",
        description="base",
        start_time="20240101",
        end_time="20240131",
        gate_required=True,
        overrides={"diagnostics.enabled": False},
    )
    cfg = apply_config_overrides(
        get_config(reload=True),
        {
            "diagnostics.enabled": "1",
            "diagnostics.multi_start_enabled": "1",
        },
    )
    run_result = curve_result(
        equity_curve=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "sum_net_value": [1.0, 1.1],
            }
        )
    )
    captured: dict[str, object] = {}

    def _session(session_cfg, **kwargs):
        captured["strategy_module"] = session_cfg.strategy.module
        captured["start_time"] = session_cfg.backtest.start_time
        captured["end_time"] = session_cfg.backtest.end_time
        captured["diagnostics_enabled"] = session_cfg.diagnostics.enabled
        captured["print_summary"] = kwargs["print_summary"]
        return SimpleNamespace(
            result=run_result,
            ctx=SimpleNamespace(
                run_id="validation_v2",
                run_meta_dir=tmp_path / "run_meta",
                diagnostic_path=None,
                diagnostic_report={},
                meta={"extra": {"status": "completed"}},
                tag_log_path=tmp_path / "validation.log",
            ),
        )

    result = run_validation_case(
        session=_session,
        base_cfg=cfg,
        module="strategies.demo",
        protocol=protocol,
        case=case,
        root_dir=tmp_path,
    )

    assert result["status"] == "completed"
    assert captured["strategy_module"] == "strategies.demo"
    assert captured["start_time"] == "20240101"
    assert captured["end_time"] == "20240131"
    assert captured["diagnostics_enabled"] is False
    assert captured["print_summary"] is False


def test_validation_report_binds_each_case_effective_data_identity(monkeypatch, tmp_path: Path) -> None:
    base_panel = tmp_path / "base.parquet"
    alpha_panel = tmp_path / "alpha.parquet"
    beta_panel = tmp_path / "beta.parquet"
    base_panel.write_bytes(b"base-panel")
    alpha_panel.write_bytes(b"alpha-panel")
    beta_panel.write_bytes(b"beta-panel")
    base_cfg = SimpleNamespace(
        backtest=SimpleNamespace(start_time="20240101", end_time="20241231"),
        panel=SimpleNamespace(source="parquet", path=str(base_panel)),
        paths=SimpleNamespace(repo_root=tmp_path),
    )
    protocol = StrategyValidationProtocol(
        version="identity-v1",
        description="case-specific data identity",
        promotion_target="strategy_library.validated",
        defaults={"overrides": {}},
        cases=(
            StrategyValidationCase(
                name="beta_case",
                description="beta panel",
                start_time="20240101",
                end_time="20240630",
                gate_required=True,
                overrides={"panel.path": str(beta_panel)},
            ),
            StrategyValidationCase(
                name="alpha_case",
                description="alpha panel",
                start_time="20240701",
                end_time="20241231",
                gate_required=True,
                overrides={"panel.path": str(alpha_panel)},
            ),
        ),
        gates=(),
    )

    def _effective_config(cfg, overrides):
        return SimpleNamespace(
            backtest=SimpleNamespace(
                start_time=overrides.get("backtest.start_time", cfg.backtest.start_time),
                end_time=overrides.get("backtest.end_time", cfg.backtest.end_time),
            ),
            panel=SimpleNamespace(
                source=overrides.get("panel.source", cfg.panel.source),
                path=overrides.get("panel.path", cfg.panel.path),
            ),
            paths=cfg.paths,
        )

    def _session(cfg, **kwargs):
        run_id = f"identity-{Path(cfg.panel.path).stem}"
        return SimpleNamespace(
            result=None,
            ctx=SimpleNamespace(
                run_id=run_id,
                run_meta_dir=tmp_path / "run_meta",
                diagnostic_path=None,
                diagnostic_report={},
                meta={"extra": {"reason": "identity-only test"}},
                tag_log_path=tmp_path / f"{run_id}.log",
            ),
        )

    monkeypatch.setattr("app.strategy_validation.runner.apply_config_overrides", _effective_config)
    monkeypatch.setattr(
        "app.strategy_validation_service.build_validation_preflight",
        lambda *args, **kwargs: {"ok": True, "status": "pass", "issues": [], "source_path": "fixture.py"},
    )
    monkeypatch.setattr(
        "app.strategy_validation_service.strategy_source_identity",
        lambda *args, **kwargs: {
            "module": "strategy_library.generated.fixture",
            "path": "fixture.py",
            "exists": True,
            "sha256": "f" * 64,
            "size_bytes": 1,
        },
    )

    report = StrategyValidationService(session=_session).run(
        base_cfg=base_cfg,
        module="strategy_library.generated.fixture",
        protocol=protocol,
        output_root=tmp_path / "validation",
    )

    case_identities = report["identity"]["case_data_identities"]
    assert list(case_identities) == ["alpha_case", "beta_case"]
    assert case_identities["alpha_case"]["path"] == str(alpha_panel.resolve())
    assert case_identities["beta_case"]["path"] == str(beta_panel.resolve())
    assert case_identities["alpha_case"]["content_sha256"] == sha256_file(alpha_panel)
    assert case_identities["beta_case"]["content_sha256"] == sha256_file(beta_panel)
    assert report["identity"]["data"] == case_identities["alpha_case"]


def test_strategy_validation_service_v1_runtime_smoke_uses_offline_fixture(tmp_path: Path) -> None:
    protocol = StrategyValidationProtocol(
        version="v1",
        description="runtime smoke",
        promotion_target="strategy_library.validated",
        defaults={"overrides": {}},
        cases=(
            StrategyValidationCase(
                name="offline_v1",
                description="offline fixture v1 runtime smoke",
                start_time="20250102",
                end_time="20250331",
                gate_required=True,
                overrides={"mysql.daily_fields": ()},
                stock_code_list=(OFFLINE_SMOKE_STOCK_CODE,),
            ),
        ),
        gates=(),
    )

    sample_dir = tmp_path / "offline_smoke"
    prepare_sample_data(sample_dir)
    with with_test_env(sample_dir):
        cfg = get_config(reload=True)
        report = StrategyValidationService().run(
            base_cfg=cfg,
            module="strategy_library.builtin.offline_smoke",
            protocol=protocol,
            output_root=tmp_path / "validation_out",
        )

    assert report["summary"]["passed"] is True
    assert report["cases"][0]["status"] == "completed"
    assert "engine" not in report["cases"][0]["meta"]["config"]["run"]
    assert "v2_runner_mode" not in report["cases"][0]["meta"]["config"]["run"]
    assert report["cases"][0]["result"]["final_net_value"] is not None


def test_validation_security_preflight_skips_strategy_execution(tmp_path: Path) -> None:
    strategy_path = tmp_path / "strategy_library" / "generated" / "unsafe.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(
        "import os\n\ndef trade_function(df):\n    return df.sort_values('trade_date').copy()\n",
        encoding="utf-8",
    )
    protocol = StrategyValidationProtocol(
        version="v1",
        description="security preflight",
        promotion_target="strategy_library.validated",
        defaults={"overrides": {}},
        cases=(
            StrategyValidationCase(
                name="required",
                description="must not execute",
                start_time="20250102",
                end_time="20250131",
                gate_required=True,
                overrides={},
            ),
        ),
        gates=(),
    )
    cfg = SimpleNamespace(
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(source="off", path=""),
    )

    report = StrategyValidationService(
        session=lambda *args, **kwargs: pytest.fail("unsafe strategy must not execute"),
    ).run(
        base_cfg=cfg,
        module="strategy_library.generated.unsafe",
        protocol=protocol,
        output_root=tmp_path / "validation",
    )

    assert report["summary"]["passed"] is False
    assert report["preflight"]["security_check"]["status"] == "fail"
    assert report["cases"][0]["status"] == "skipped"


def test_validation_preflight_rejects_strategy_source_outside_repo(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    external_path = tmp_path / "external.py"
    external_path.write_text(
        "def trade_function(df):\n    return df.sort_values('trade_date').copy()\n",
        encoding="utf-8",
    )
    protocol = StrategyValidationProtocol(
        version="v1",
        description="source scope",
        promotion_target="strategy_library.validated",
        defaults={"overrides": {}},
        cases=(),
        gates=(),
    )
    cfg = SimpleNamespace(
        paths=SimpleNamespace(repo_root=repo_root),
        panel=SimpleNamespace(source="off", path=""),
    )

    report = StrategyValidationService(
        session=lambda *args, **kwargs: pytest.fail("external strategy must not execute"),
    ).run(
        base_cfg=cfg,
        module=str(external_path),
        protocol=protocol,
        output_root=repo_root / "output" / "validation",
    )

    codes = {item["code"] for item in report["summary"]["preflight_failures"]}
    assert report["summary"]["passed"] is False
    assert "strategy_source_outside_repo" in codes


def test_sealed_holdout_uses_preregistered_bonferroni_budget(monkeypatch, tmp_path: Path) -> None:
    strategy_path = tmp_path / "strategy_library" / "generated" / "sealed.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(
        '''
STRATEGY_META = {"sort_spec": ["-score"]}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = (df["close"] > df["open"]).fillna(False)
    sell_cond = (df["close"] < df["open"]).fillna(False)
    return df
''',
        encoding="utf-8",
    )
    module = "strategy_library.generated.sealed"
    source_sha = strategy_source_identity(module, repo_root=tmp_path)["sha256"]
    protocol = StrategyValidationProtocol(
        version="sealed-v1",
        description="sealed confirmation",
        promotion_target="strategy_library.validated",
        defaults={"overrides": {}},
        cases=(
            StrategyValidationCase(
                name="sealed_window",
                description="one-time holdout",
                start_time="20260102",
                end_time="20260331",
                gate_required=True,
                overrides={},
            ),
        ),
        gates=(),
        research_governance={"role": "sealed_holdout"},
    )
    campaign_db = tmp_path / "campaigns.sqlite3"
    initialize_campaign(
        campaign_db,
        campaign_id="sealed-campaign",
        max_candidates=10,
        sealed_protocol_sha256=stable_hash(protocol_to_dict(protocol)),
        familywise_alpha=0.05,
    )
    register_candidate(
        campaign_db,
        campaign_id="sealed-campaign",
        candidate_id="candidate-a",
        source_sha256=source_sha,
        module=module,
    )
    freeze_shortlist(
        campaign_db,
        campaign_id="sealed-campaign",
        candidate_ids=["candidate-a"],
    )
    cfg = SimpleNamespace(
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(source="off", path=""),
    )

    monkeypatch.setattr(
        "app.strategy_validation_service.run_validation_case",
        lambda **kwargs: {
            "name": "sealed_window",
            "description": "one-time holdout",
            "gate_required": True,
            "status": "completed",
            "error": "",
            "result": {"positive_mean_p_value": 0.004},
            "diagnostics": {},
            "diagnostics_snapshot": {},
            "meta": {
                "audit": {"status": "pass"},
                "config": {"portfolio": {"engine": "legacy"}},
                "git": {"commit": "d" * 40, "dirty": False},
            },
            "artifacts": {},
        },
    )

    report = StrategyValidationService().run(
        base_cfg=cfg,
        module=module,
        protocol=protocol,
        output_root=tmp_path / "validation",
        campaign_id="sealed-campaign",
        candidate_id="candidate-a",
        campaign_db=campaign_db,
    )

    multiplicity = report["research_governance"]["multiplicity_gate"]
    assert multiplicity["expected"] == pytest.approx(0.005)
    assert multiplicity["passed"] is True
    assert report["research_governance"]["sealed_protocol_sha256"] == report["identity"]["protocol_sha256"]
    assert report["summary"]["passed"] is True
    campaign = get_campaign(campaign_db, campaign_id="sealed-campaign")
    assert campaign["holdout_evaluations"][0]["status"] == "completed"
    with pytest.raises(ValueError, match="only once"):
        StrategyValidationService().run(
            base_cfg=cfg,
            module=module,
            protocol=protocol,
            output_root=tmp_path / "validation-again",
            campaign_id="sealed-campaign",
            candidate_id="candidate-a",
            campaign_db=campaign_db,
        )


def test_sealed_holdout_without_frozen_candidate_does_not_execute(tmp_path: Path) -> None:
    strategy_path = tmp_path / "strategy_library" / "generated" / "sealed.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(
        '''
STRATEGY_META = {"sort_spec": ["-score"]}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    return df
''',
        encoding="utf-8",
    )
    protocol = StrategyValidationProtocol(
        version="sealed-v1",
        description="must be claimed",
        promotion_target="strategy_library.validated",
        defaults={"overrides": {}},
        cases=(
            StrategyValidationCase(
                name="sealed_window",
                description="must not leak",
                start_time="20260102",
                end_time="20260331",
                gate_required=True,
                overrides={},
            ),
        ),
        gates=(),
        research_governance={"role": "sealed_holdout"},
    )
    cfg = SimpleNamespace(
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(source="off", path=""),
    )

    report = StrategyValidationService(
        session=lambda *args, **kwargs: pytest.fail("unclaimed sealed holdout must not execute"),
    ).run(
        base_cfg=cfg,
        module="strategy_library.generated.sealed",
        protocol=protocol,
        output_root=tmp_path / "validation",
    )

    assert report["summary"]["passed"] is False
    assert report["cases"][0]["status"] == "skipped"
    assert {
        item["code"] for item in report["summary"]["preflight_failures"]
    } == {"sealed_holdout_identity_required"}
