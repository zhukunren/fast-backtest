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

from backtest.results import PortfolioRunResult
from app.strategy_validation.models import StrategyValidationCase, StrategyValidationProtocol
from app.strategy_validation.runner import run_validation_case
from app.strategy_validation.gates import build_verdict, evaluate_gates
from app.strategy_validation.protocol import load_protocol
from app.strategy_validation_service import StrategyValidationService
from config import apply_config_overrides, get_config
from tests_support.v2_runtime_smoke import load_offline_runtime_cfg, offline_runtime_env


pytestmark = pytest.mark.integration


def test_load_protocol_parses_cases_and_gates(tmp_path):
    protocol_path = tmp_path / "protocol.json"
    protocol_path.write_text(
        json.dumps(
            {
                "version": "test-v1",
                "description": "test protocol",
                "promotion_target": "strategies.validated",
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
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    protocol = load_protocol(protocol_path)

    assert protocol.version == "test-v1"
    assert protocol.promotion_target == "strategies.validated"
    assert len(protocol.cases) == 2
    assert protocol.cases[0].name == "base_full"
    assert protocol.cases[0].overrides["diagnostics.multi_start_enabled"] is True
    assert len(protocol.gates) == 2
    assert protocol.gates[1].kind == "max_relative_drop"
    assert protocol.gates[1].base_case == "base_full"


def test_evaluate_gates_and_build_verdict_support_threshold_and_relative_drop():
    service = StrategyValidationService(session=lambda *args, **kwargs: None)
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


def test_run_validation_case_reads_failed_reason_from_session_meta(monkeypatch, tmp_path: Path) -> None:
    protocol = StrategyValidationProtocol(
        version="v1",
        description="",
        promotion_target="strategies.validated",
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


def test_run_validation_case_v2_opt_in_reaches_shared_session_selector(tmp_path: Path) -> None:
    protocol = StrategyValidationProtocol(
        version="v1",
        description="",
        promotion_target="strategies.validated",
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
            "run.engine": "v2",
            "diagnostics.enabled": "1",
            "diagnostics.multi_start_enabled": "1",
        },
    )
    run_result = PortfolioRunResult.from_data(
        mode="curve",
        data=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "sum_net_value": [1.0, 1.1],
            }
        ),
    )
    captured: dict[str, object] = {}

    def _session(session_cfg, **kwargs):
        captured["engine"] = session_cfg.run.engine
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
    assert captured["engine"] == "v2"
    assert captured["strategy_module"] == "strategies.demo"
    assert captured["start_time"] == "20240101"
    assert captured["end_time"] == "20240131"
    assert captured["diagnostics_enabled"] is False
    assert captured["print_summary"] is False


def test_strategy_validation_service_v2_runtime_smoke_uses_offline_fixture(tmp_path: Path) -> None:
    protocol = StrategyValidationProtocol(
        version="v1",
        description="runtime smoke",
        promotion_target="strategies.validated",
        defaults={"overrides": {}},
        cases=(
            StrategyValidationCase(
                name="offline_v2",
                description="offline fixture v2 runtime smoke",
                start_time="20250102",
                end_time="20250331",
                gate_required=True,
                overrides={},
            ),
        ),
        gates=(),
    )

    with offline_runtime_env(tmp_path, engine="v2"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2")
        report = StrategyValidationService().run(
            base_cfg=cfg,
            module="strategies.builtin.offline_smoke",
            protocol=protocol,
            output_root=tmp_path / "validation_out",
        )

    assert report["summary"]["passed"] is True
    assert report["cases"][0]["status"] == "completed"
    assert report["cases"][0]["meta"]["config"]["run"]["engine"] == "v2"
    assert report["cases"][0]["meta"]["config"]["run"]["v2_runner_mode"] == "interleaved"
    assert report["cases"][0]["result"]["final_net_value"] is not None


def test_strategy_validation_service_v2_interleaved_runtime_smoke_uses_offline_fixture(tmp_path: Path) -> None:
    protocol = StrategyValidationProtocol(
        version="v1",
        description="runtime smoke",
        promotion_target="strategies.validated",
        defaults={"overrides": {}},
        cases=(
            StrategyValidationCase(
                name="offline_v2_interleaved",
                description="offline fixture v2 interleaved runtime smoke",
                start_time="20250102",
                end_time="20250331",
                gate_required=True,
                overrides={},
            ),
        ),
        gates=(),
    )

    with offline_runtime_env(tmp_path, engine="v2", v2_runner_mode="interleaved"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2", v2_runner_mode="interleaved")
        report = StrategyValidationService().run(
            base_cfg=cfg,
            module="strategies.builtin.offline_smoke",
            protocol=protocol,
            output_root=tmp_path / "validation_out",
        )

    assert report["summary"]["passed"] is True
    assert report["cases"][0]["status"] == "completed"
    assert report["cases"][0]["meta"]["config"]["run"]["engine"] == "v2"
    assert report["cases"][0]["meta"]["config"]["run"]["v2_runner_mode"] == "interleaved"
    assert report["cases"][0]["result"]["final_net_value"] is not None
