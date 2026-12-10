"""A new preset with existing policies must inherit its consumers' behavior."""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from types import MappingProxyType, SimpleNamespace

import pytest

import backtest.engines.contracts as contracts
import backtest.engines.registry as registry
from app.run_protocol_artifacts import write_artifact_manifest
from config import apply_config_overrides, get_config
from core.contracts.config_validation import validate_config
from core.exceptions import DataValidationError
from tests.backtest import test_prepared_backtest as preparation_fixtures
from tests.backtest.test_execution_profiles import _assert_exact
from tests_support.authoring_execution import execution_for_request, execution_for_summary
from tests_support.run_protocol_artifacts import build_run_protocol_context
from web.domains.codex.requests import contract as codex_contract

pytestmark = pytest.mark.unit
offline_inputs = preparation_fixtures.offline_inputs


@pytest.fixture(params=tuple(contracts.ENGINE_DEFINITIONS))
def renamed_preset(request, monkeypatch):
    original = registry.ENGINE_REGISTRY[request.param]
    definition = replace(original.definition, engine_id="research_" + request.param)

    def factory():
        engine = original.factory()
        engine.engine_id = definition.engine_id
        return engine

    definitions = {**contracts.ENGINE_DEFINITIONS, definition.engine_id: definition}
    catalog = registry.EngineCatalog(
        (*registry.ENGINE_REGISTRY.values(), registry.EngineRegistration(definition, factory))
    )
    monkeypatch.setattr(contracts, "ENGINE_DEFINITIONS", MappingProxyType(definitions))
    monkeypatch.setattr(registry, "_DEFAULT_ENGINE_CATALOG", catalog)
    monkeypatch.setattr(registry, "ENGINE_REGISTRY", catalog.registrations)
    return original.definition, definition


def _web_request(definition):
    data = {
        "requirement": "按固定条件验证同类引擎的参数接入",
        "portfolio_engine": definition.engine_id,
        "run_mode": "curve",
        "start_date": "20240101",
        "end_date": "20250101",
        "min_return": 0.1,
        "iterations": 3,
    }
    if definition.uses_config_weights:
        data.update(target_weights={"300001.SZ": 1.0}, rebalance_frequency="month_start")
    elif definition.uses_strategy_weights:
        data.update(target_exposure=0.5, max_positions=3, rebalance_frequency="week_end")
    return data


def test_new_preset_keeps_resolution_and_factory_identity(renamed_preset):
    original, renamed = renamed_preset
    assert registry.compose_engine(renamed.engine_id).engine_id == renamed.engine_id
    for mode in original.supported_modes:
        before = contracts.resolve_execution(original.engine_id, mode)
        after = contracts.resolve_execution(renamed.engine_id, mode)
        assert replace(after, engine_id=original.engine_id) == before
        assert after.uses_config_weights == original.uses_config_weights
        assert after.uses_strategy_weights == original.uses_strategy_weights
    if original.uses_strategy_weights:
        with pytest.raises(DataValidationError, match="does not support single"):
            contracts.resolve_execution(renamed.engine_id, "single")
    else:
        assert contracts.resolve_execution(renamed.engine_id, "single").calculation.account_model == "single_stock"


@pytest.mark.parametrize("mode", ["curve", "assess", "single"])
def test_new_preset_inherits_config_safety_checks(renamed_preset, mode):
    original, renamed = renamed_preset
    cfg = apply_config_overrides(
        get_config(),
        {
            "portfolio.engine": original.engine_id,
            "run.run_mode": mode,
            "portfolio.rebalance_on_reentry": True,
            "panel.price_adjustment": "hfq",
            "transaction_cost.enable": True,
            "transaction_cost.min_commission": 5.0,
            "trade_constraints.enable_volume_limit": False,
        },
    )
    baseline = validate_config(cfg, engine_catalog=registry.ENGINE_REGISTRY)
    candidate = validate_config(
        replace(cfg, portfolio=replace(cfg.portfolio, engine=renamed.engine_id)),
        engine_catalog=registry.ENGINE_REGISTRY,
    )
    assert candidate == baseline
    errors, warnings = candidate
    assert any("rebalance_on_reentry" in error for error in errors) is (
        original.account_model != "cash_slots" or mode != "curve"
    )
    assert any("cash/share ledgers" in error for error in errors) is (
        original.account_model != "close_returns" and mode != "single"
    )
    assert any("min_commission will be approximated" in warning for warning in warnings) is (
        original.account_model == "close_returns"
    )


def test_new_preset_inherits_required_artifact_contract(renamed_preset, tmp_path):
    original, renamed = renamed_preset
    ctx = build_run_protocol_context(tmp_path)
    results = []
    for definition in (original, renamed):
        ctx.cfg = replace(ctx.cfg, portfolio=replace(ctx.cfg.portfolio, engine=definition.engine_id))
        ctx.execution = contracts.resolve_execution(definition.engine_id, "curve")
        manifest_path = tmp_path / (definition.engine_id + "_manifest.json")
        write_artifact_manifest(ctx, paths={"artifact_manifest": manifest_path})
        results.append(json.loads(manifest_path.read_text(encoding="utf-8")))
    assert results[0]["required_artifacts"] == results[1]["required_artifacts"]
    assert results[0]["artifacts"] == results[1]["artifacts"]
    assert ("target_weight_positions" in results[1]["required_artifacts"]) is original.uses_strategy_weights


def test_new_preset_needs_explicit_web_product_opt_in(renamed_preset):
    _original, renamed = renamed_preset
    with pytest.raises(ValueError, match="不支持的组合方式"):
        codex_contract.normalize_request(_web_request(renamed))


def test_new_preset_inherits_web_parameters_and_preserves_selected_identity(renamed_preset, monkeypatch):
    from strategies.authoring.public_contract import public_authoring_contract

    original, renamed = renamed_preset
    monkeypatch.setitem(codex_contract.ENGINE_LABELS, renamed.engine_id, ("研究预设", "同一能力的新装配"))
    baseline = codex_contract.normalize_request(_web_request(original))
    candidate = codex_contract.normalize_request(_web_request(renamed))
    assert candidate == {**baseline, "portfolio_engine": renamed.engine_id}
    assert codex_contract.execution_overrides(candidate) == {
        **codex_contract.execution_overrides(baseline),
        "portfolio.engine": renamed.engine_id,
    }
    assert codex_contract.authoring_template(candidate) == codex_contract.authoring_template(baseline)
    before = public_authoring_contract(baseline, execution=execution_for_request(baseline))
    after = public_authoring_contract(candidate, execution=execution_for_request(candidate))
    for field in ("capabilities", "composition", "example", "panel_api", "panel_debug"):
        assert after[field] == before[field]
    assert after["task_brief"]["required_hooks"] == before["task_brief"]["required_hooks"]


def test_web_dynamic_execution_overrides_work_without_the_cli_runner(monkeypatch):
    monkeypatch.setitem(sys.modules, "tools.agent_strategy_backtest", None)
    request = codex_contract.normalize_request(_web_request(contracts.ENGINE_DEFINITIONS["target_weight"]))

    overrides = codex_contract.execution_overrides(request)

    assert overrides["run.exec_buy_timing"] == "next_open"
    assert overrides["run.exec_shift_t1"] is True
    assert overrides["trade_constraints.enable_volume_limit"] is False


def test_new_preset_keeps_real_offline_financial_outputs(renamed_preset, offline_inputs):
    from backtest.context import prepare_backtest
    from backtest.orchestration import run_prepared_backtest
    from core.contracts.execution import get_execution_policy
    from strategies.api import load_strategy_descriptor

    original, renamed = renamed_preset
    module = (
        "strategy_library.builtin.target_weight_smoke"
        if original.uses_strategy_weights
        else offline_inputs.strategy.module
    )
    for mode in sorted(original.supported_modes):
        outputs = []
        for definition in (original, renamed):
            cfg = apply_config_overrides(
                offline_inputs,
                {"portfolio.engine": definition.engine_id, "run.run_mode": mode, "strategy.module": module},
            )
            descriptor = load_strategy_descriptor(module)
            prepared = prepare_backtest(
                cfg=cfg,
                spec=descriptor.spec if definition.requires_strategy else None,
                strategy=descriptor.strategy if definition.requires_strategy else None,
                strategy_descriptor=descriptor if definition.requires_strategy else None,
                execution_policy=get_execution_policy(cfg),
                risk_cfg=descriptor.risk_control,
                artifact_policy="full",
            )
            result = run_prepared_backtest(prepared, run_id="same-policy-new-preset")
            outputs.append(replace(result.payload, engine_id=original.engine_id))
        _assert_exact(outputs[1], outputs[0])


def test_new_preset_keeps_target_weight_validity_checks(renamed_preset):
    from strategies.authoring.run_validity import assess_run

    original, renamed = renamed_preset
    summary = {
        "ok": True,
        "status": "completed",
        "audit": {"status": "pass"},
        "contract_check": {"ok": True},
        "request": {"start_time": "20240101", "end_time": "20250101"},
        "portfolio_construction": {"target_exposure": 0.25, "max_positions": 1, "rebalance_frequency": "daily"},
    }
    baseline = assess_run(
        summary,
        request=_web_request(original),
        resolved_execution=execution_for_summary(summary, _web_request(original)),
    )
    candidate = assess_run(
        summary, request=_web_request(renamed), resolved_execution=execution_for_summary(summary, _web_request(renamed))
    )
    assert candidate == baseline
    assert ("portfolio_mismatch" in candidate["invalid_reasons"]) is original.uses_strategy_weights


def test_new_preset_keeps_web_worker_and_sandbox_memory_reservations(renamed_preset, monkeypatch):
    from web.domains.codex import service as codex_service

    original, renamed = renamed_preset
    settings = codex_service.WebWorkerSettings(memory_bytes=100, parent_reserve_bytes=20)
    monkeypatch.setattr(codex_service.WebWorkerSettings, "from_environment", staticmethod(lambda: settings))
    monkeypatch.setattr(codex_service, "available_memory_bytes", lambda: 10_000)
    monkeypatch.setattr(codex_service.runs, "get_run", lambda _task_id: {"execution_backend": "isolated_preview"})
    reservations = []
    for definition in (original, renamed):
        recorded = {}
        lease = SimpleNamespace(task_id="capability-test", update_metadata=lambda **values: recorded.update(values))
        _settings, fixed, configured = codex_service._execution_settings(lease, _web_request(definition), None)
        reservations.append((recorded["memory_admission"], fixed, configured))
    assert reservations[0] == reservations[1]
    expected = 120 if original.uses_config_weights else 420 if original.uses_strategy_weights else 320
    assert reservations[1][0]["required_bytes"] == expected


def test_prepared_price_safety_uses_resolved_account_model():
    from backtest.context import prepare_backtest
    from core.contracts.execution import get_execution_policy

    cfg = apply_config_overrides(
        get_config(), {"portfolio.engine": "legacy", "panel.price_adjustment": "none", "run.run_mode": "curve"}
    )
    prepared = prepare_backtest(cfg=cfg, spec=None, execution_policy=get_execution_policy(cfg))
    adjusted = replace(cfg, panel=replace(cfg.panel, price_adjustment="hfq"))
    with pytest.raises(DataValidationError, match="cash/share ledgers"):
        replace(prepared, cfg=adjusted, execution=contracts.resolve_execution("slot", "curve"))


@pytest.mark.parametrize("engine", ["legacy", "slot", "slot_broker", "broker", "fixed_rebalance"])
def test_dynamic_execution_overrides_reject_incompatible_engine(engine):
    from tools.agent_strategy_backtest import target_weight_execution_overrides

    with pytest.raises(ValueError, match="strategy-owned target-weight"):
        target_weight_execution_overrides(run_mode="curve", engine_id=engine)
