from __future__ import annotations

import hashlib
import json
import runpy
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
from core.research_identity import stable_hash, strategy_source_identity  # noqa: E402
from core.panel_identity import (
    canonical_manifest_hash,
    dataset_id_for_manifest,
    semantic_fingerprint,
    source_config_hash,
)
from app.offline_smoke_service import (
    OFFLINE_SMOKE_STOCK_CODE,
    materialize_offline_smoke_data,
    offline_smoke_environment,
)  # noqa: E402
from tests_support import stub_tushare_trade_calendar  # noqa: E402


pytestmark = pytest.mark.integration


def _strict_generated_strategy_source(name: str = "sealed") -> str:
    return f'''
from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import BaseStrategy, compute_feature_batch, compute_signal_batch

STRATEGY_META = {{
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "name": {name!r},
    "hypothesis": "A causal score can rank eligible daily TopN candidates.",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "universe_assumption": {{"source": "runtime", "locked": False}},
    "validation": {{
        "train_period": ["2020-01-01", "2023-12-31"],
        "test_period": ["2024-01-01", "2025-12-31"],
    }},
    "expected_market_regimes": ["mixed"],
    "sort_spec": ["-score"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
}}

def _compute_features(panel):
    return panel.copy()

def _compute_signals(panel):
    out = panel.copy()
    out["score"] = 1.0
    buy_cond = out["close"].notna().fillna(False)
    sell_cond = out["close"].isna().fillna(False)
    return buy_cond, sell_cond, out

class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel,
            _compute_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_signals)
'''


def _write_identity_panel(tmp_path: Path) -> Path:
    """Create a small real Parquet input for promotion identity checks."""

    panel_path = tmp_path / "identity_panel.parquet"
    frame = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2025-01-02"]),
            "stock_code": ["000001.SZ"],
            "open": [10.0],
            "high": [10.2],
            "low": [9.8],
            "close": [10.1],
            "volume": [1000.0],
        }
    )
    frame.to_parquet(panel_path, index=False)
    content_sha256 = hashlib.sha256(panel_path.read_bytes()).hexdigest()
    manifest = {
        "format": "parquet",
        "schema_version": 3,
        "created_at_utc": "2026-08-19T00:00:00+00:00",
        "dataset_type": "daily_a_share_price_panel",
        "source": "test_fixture",
        "source_table": "fixture",
        "source_db": "fixture",
        "source_config": {
            "source": "test_fixture",
            "source_table": "fixture",
            "source_db": "fixture",
            "columns": list(frame.columns),
        },
        "output": str(panel_path),
        "file_sha256": content_sha256,
        "rows": 1,
        "stocks": 1,
        "min_trade_date": "2025-01-02",
        "max_trade_date": "2025-01-02",
        "duplicate_keys": 0,
        "columns": list(frame.columns),
    }
    manifest["source_config_hash"] = source_config_hash(manifest)
    manifest["semantic_fingerprint"] = semantic_fingerprint(manifest)
    manifest["dataset_id"] = dataset_id_for_manifest(manifest)
    manifest["canonical_manifest_sha256"] = canonical_manifest_hash(manifest)
    panel_path.with_suffix(".manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=True),
        encoding="utf-8",
    )
    return panel_path


def _promotion_protocol() -> StrategyValidationProtocol:
    return StrategyValidationProtocol(
        version="promotion-v1",
        description="runtime contract promotion",
        promotion_target="strategy_library.validated",
        defaults={"overrides": {}},
        cases=(
            StrategyValidationCase(
                name="promotion_case",
                description="runtime contract evidence",
                start_time="20250102",
                end_time="20250131",
                gate_required=True,
                overrides={},
            ),
        ),
        gates=(),
    )


def _promotion_session(*, strategy, tmp_path: Path):
    from strategies.api import get_strategy_risk_config, get_strategy_spec

    descriptor = SimpleNamespace(
        strategy=strategy,
        spec=get_strategy_spec(module=strategy),
        risk_control=get_strategy_risk_config(module=strategy),
    )
    result = curve_result(
        equity_curve=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2025-01-02", "2025-01-03"]),
                "sum_net_value": [1.0, 1.01],
            }
        )
    )

    def _session(*args, **kwargs):
        return SimpleNamespace(
            result=result,
            strategy=strategy,
            ctx=SimpleNamespace(
                run_id="promotion-runtime",
                run_meta_dir=tmp_path / "run_meta",
                diagnostic_path=None,
                diagnostic_report={},
                meta={
                    "audit": {"status": "pass"},
                    "config": {"portfolio": {"engine": "legacy"}},
                    "git": {"commit": "d" * 40, "dirty": False},
                },
                tag_log_path=tmp_path / "promotion.log",
                strategy_descriptor=descriptor,
            ),
        )

    return _session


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
                        "run.compute_metrics": False,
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
        defaults={"overrides": {"run.compute_metrics": False}},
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
        defaults={"overrides": {"run.compute_metrics": False}},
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


def test_strategy_validation_service_v1_runtime_smoke_uses_offline_fixture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TUSHARE_TOKEN", "test-tushare-token")
    stub_tushare_trade_calendar(
        monkeypatch,
        pd.bdate_range("2025-01-02", "2025-03-31"),
    )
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
    materialize_offline_smoke_data(sample_dir)
    with offline_smoke_environment(sample_dir, panel_path=sample_dir / "panel.parquet"):
        cfg = get_config(reload=True)
        report = StrategyValidationService().run(
            base_cfg=cfg,
            module="strategy_library.builtin.offline_smoke",
            protocol=protocol,
            output_root=tmp_path / "validation_out",
        )

    assert report["summary"]["passed"] is True
    assert report["summary"]["runtime_contract_failures"] == []
    assert report["cases"][0]["status"] == "completed"
    assert report["cases"][0]["contract_check"]["evaluated"] is True
    assert report["cases"][0]["contract_check"]["strict"] is False
    assert "engine" not in report["cases"][0]["meta"]["config"]["run"]
    assert "v2_runner_mode" not in report["cases"][0]["meta"]["config"]["run"]
    assert report["cases"][0]["result"]["final_net_value"] is not None


def test_validation_security_preflight_skips_strategy_execution(tmp_path: Path) -> None:
    strategy_path = tmp_path / "strategy_library" / "generated" / "unsafe.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(
        "import os\n\ndef build_panel_features(panel):\n    return panel.copy()\n\ndef build_panel_signals(panel):\n    return panel.copy()\n",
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
        panel=SimpleNamespace(source="parquet", path=""),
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


def test_generated_diagnostic_is_draft_and_explicit_promotion_is_strict(tmp_path: Path) -> None:
    strategy_path = tmp_path / "strategy_library" / "generated" / "incomplete.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(
        '''
from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import BaseStrategy, compute_feature_batch, compute_signal_batch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "sort_spec": ["-score"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
}

def _compute_features(panel):
    return panel.copy()

def _compute_signals(panel):
    out = panel.copy()
    out["score"] = 1.0
    buy_cond = out["close"].notna().fillna(False)
    sell_cond = out["close"].isna().fillna(False)
    return buy_cond, sell_cond, out

class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel,
            _compute_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_signals)
''',
        encoding="utf-8",
    )
    protocol = StrategyValidationProtocol(
        version="v1",
        description="strict generated preflight",
        promotion_target="strategy_library.validated",
        defaults={"overrides": {}},
        cases=(),
        gates=(),
    )
    cfg = SimpleNamespace(
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(source="parquet", path=""),
    )

    report = StrategyValidationService().run(
        base_cfg=cfg,
        module="strategy_library.generated.incomplete",
        protocol=protocol,
        output_root=tmp_path / "validation",
    )

    assert report["summary"]["passed"] is True
    assert report["preflight"]["static_check"]["profile"] == "draft"
    assert report["preflight"]["static_check"]["strict_authoring"] is False
    assert report["preflight"]["static_check"]["diagnostics_ok"] is True
    assert report["research_governance"]["validation_profile"] == "draft"

    promotion_report = StrategyValidationService().run(
        base_cfg=cfg,
        module="strategy_library.generated.incomplete",
        protocol=protocol,
        output_root=tmp_path / "promotion_validation",
        promotion=True,
    )

    assert promotion_report["summary"]["passed"] is False
    assert promotion_report["preflight"]["static_check"]["profile"] == "promotion"
    assert promotion_report["preflight"]["static_check"]["strict_authoring"] is True
    assert promotion_report["research_governance"]["validation_profile"] == "promotion"
    assert any(
        item["code"] in {"missing_hypothesis", "unrecognized_strategy_export"}
        for item in promotion_report["summary"]["preflight_failures"]
    )


def test_promotion_rejects_static_valid_source_with_runtime_contract_mutation(
    tmp_path: Path,
) -> None:
    strategy_path = tmp_path / "strategy_library" / "generated" / "runtime_mutated.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(
        _strict_generated_strategy_source("runtime_mutated")
        + '\nStrategy.STRATEGY_META.pop("hypothesis")\n',
        encoding="utf-8",
    )
    namespace = runpy.run_path(str(strategy_path))
    strategy = namespace["Strategy"]()
    cfg = apply_config_overrides(
        get_config(reload=True),
        {
            "paths.repo_root": str(tmp_path),
            "panel.source": "parquet",
            "panel.path": str(_write_identity_panel(tmp_path)),
        },
    )

    report = StrategyValidationService(
        session=_promotion_session(strategy=strategy, tmp_path=tmp_path),
    ).run(
        base_cfg=cfg,
        module="strategy_library.generated.runtime_mutated",
        protocol=_promotion_protocol(),
        output_root=tmp_path / "validation",
        promotion=True,
    )

    contract_check = report["cases"][0]["contract_check"]
    assert report["preflight"]["static_check"]["promotion_ready"] is True
    assert contract_check["evaluated"] is True
    assert contract_check["strict"] is True
    assert contract_check["ok"] is False
    assert {item["code"] for item in contract_check["issues"]} == {"missing_hypothesis"}
    assert report["summary"]["passed"] is False
    assert report["summary"]["runtime_contract_failures"][0]["case"] == "promotion_case"
    markdown = (tmp_path / "validation" / "validation_report.md").read_text(encoding="utf-8")
    assert "Runtime contract failures:" in markdown


def test_promotion_accepts_static_and_runtime_contract_pass(tmp_path: Path) -> None:
    strategy_path = tmp_path / "strategy_library" / "generated" / "runtime_valid.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(
        _strict_generated_strategy_source("runtime_valid"),
        encoding="utf-8",
    )
    namespace = runpy.run_path(str(strategy_path))
    strategy = namespace["Strategy"]()
    cfg = apply_config_overrides(
        get_config(reload=True),
        {
            "paths.repo_root": str(tmp_path),
            "panel.source": "parquet",
            "panel.path": str(_write_identity_panel(tmp_path)),
        },
    )

    report = StrategyValidationService(
        session=_promotion_session(strategy=strategy, tmp_path=tmp_path),
    ).run(
        base_cfg=cfg,
        module="strategy_library.generated.runtime_valid",
        protocol=_promotion_protocol(),
        output_root=tmp_path / "validation",
        promotion=True,
    )

    contract_check = report["cases"][0]["contract_check"]
    assert report["preflight"]["static_check"]["promotion_ready"] is True
    assert contract_check["evaluated"] is True
    assert contract_check["strict"] is True
    assert contract_check["status"] == "pass"
    assert contract_check["ok"] is True
    assert report["summary"]["runtime_contract_failures"] == []
    assert report["summary"]["passed"] is True


def test_validation_preflight_rejects_strategy_source_outside_repo(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    external_path = tmp_path / "external.py"
    external_path.write_text(
        "def build_panel_features(panel):\n    return panel.copy()\n\ndef build_panel_signals(panel):\n    return panel.copy()\n",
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
        panel=SimpleNamespace(source="parquet", path=""),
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


def test_validation_rejects_protocol_campaign_db_outside_managed_output(tmp_path: Path) -> None:
    protocol = StrategyValidationProtocol(
        version="v1",
        description="unsafe campaign db",
        promotion_target="strategy_library.validated",
        defaults={"overrides": {}},
        cases=(),
        gates=(),
        research_governance={"campaign_db": str(tmp_path / "outside.sqlite3")},
    )
    cfg = SimpleNamespace(
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(source="parquet", path=""),
    )
    output_root = tmp_path / "output" / "validation"

    with pytest.raises(ValueError, match="campaign DB must be inside"):
        StrategyValidationService(
            session=lambda *args, **kwargs: pytest.fail("unsafe governance must fail first"),
        ).run(
            base_cfg=cfg,
            module="strategy_library.generated.unused",
            protocol=protocol,
            output_root=output_root,
        )

    assert not (tmp_path / "outside.sqlite3").exists()
    assert not output_root.exists()


def test_validation_campaign_db_precedence_and_protocol_fallback(tmp_path: Path) -> None:
    strategy_path = tmp_path / "strategy_library" / "generated" / "db_paths.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(_strict_generated_strategy_source("db_paths"), encoding="utf-8")
    cfg = SimpleNamespace(
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(source="parquet", path=""),
    )
    explicit_db = tmp_path / "output" / "codex_campaigns" / "explicit.sqlite3"
    protocol_db = tmp_path / "output" / "codex_campaigns" / "protocol.sqlite3"
    outside_db = tmp_path / "outside.sqlite3"

    explicit_protocol = StrategyValidationProtocol(
        version="v1",
        description="explicit campaign db wins",
        promotion_target="strategy_library.validated",
        defaults={"overrides": {}},
        cases=(),
        gates=(),
        research_governance={"campaign_db": str(outside_db)},
    )
    explicit_report = StrategyValidationService().run(
        base_cfg=cfg,
        module="strategy_library.generated.db_paths",
        protocol=explicit_protocol,
        output_root=tmp_path / "output" / "validation-explicit",
        campaign_db=explicit_db,
    )

    assert explicit_report["research_governance"]["campaign_db"] == str(explicit_db.resolve())
    assert explicit_report["research_governance"]["campaign_db_source"] == "argument"
    assert not outside_db.exists()

    fallback_protocol = StrategyValidationProtocol(
        version="v1",
        description="protocol campaign db fallback",
        promotion_target="strategy_library.validated",
        defaults={"overrides": {}},
        cases=(),
        gates=(),
        research_governance={"campaign_db": str(protocol_db)},
    )
    fallback_report = StrategyValidationService().run(
        base_cfg=cfg,
        module="strategy_library.generated.db_paths",
        protocol=fallback_protocol,
        output_root=tmp_path / "output" / "validation-protocol",
    )

    assert fallback_report["research_governance"]["campaign_db"] == str(protocol_db.resolve())
    assert fallback_report["research_governance"]["campaign_db_source"] == "protocol"


def test_sealed_holdout_uses_preregistered_bonferroni_budget(monkeypatch, tmp_path: Path) -> None:
    strategy_path = tmp_path / "strategy_library" / "generated" / "sealed.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(_strict_generated_strategy_source(), encoding="utf-8")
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
    campaign_db = tmp_path / "output" / "codex_campaigns" / "campaigns.sqlite3"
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
        panel=SimpleNamespace(source="parquet", path=str(_write_identity_panel(tmp_path))),
    )

    def _sealed_case(**kwargs):
        assert kwargs["strict_contract"] is True
        return {
            "name": "sealed_window",
            "description": "one-time holdout",
            "gate_required": True,
            "status": "completed",
            "error": "",
            "result": {"positive_mean_p_value": 0.004},
            "contract_check": {
                "ok": True,
                "status": "pass",
                "strict": True,
                "evaluated": True,
                "issues": [],
            },
            "diagnostics": {},
            "diagnostics_snapshot": {},
            "meta": {
                "audit": {"status": "pass"},
                "config": {"portfolio": {"engine": "legacy"}},
                "git": {"commit": "d" * 40, "dirty": False},
            },
            "artifacts": {},
        }

    monkeypatch.setattr(
        "app.strategy_validation_service.run_validation_case",
        _sealed_case,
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
    strategy_path.write_text(_strict_generated_strategy_source(), encoding="utf-8")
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
        panel=SimpleNamespace(source="parquet", path=""),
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
