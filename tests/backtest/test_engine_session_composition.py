"""A statically assembled preset must traverse the complete session boundary."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from app import backtest_session_service as sessions
from app.runtime_bootstrap_service import RuntimeBootstrapService
from app.runtime_host import RuntimeHost
from app.runtime_request import SessionRequest
from backtest.artifacts import (
    ArtifactGenerationError,
    current_pointer_path,
    has_pending_generation,
    resolve_current_generation,
)
from backtest.engines.contracts import ENGINE_DEFINITIONS
from backtest.engines.registry import ENGINE_REGISTRY, EngineCatalog, EngineRegistration
from backtest.engines.target_weight import TargetWeightPreset
from config import apply_config_overrides
from tests.backtest import test_prepared_backtest as preparation_fixtures
from tests.backtest.test_execution_profiles import _assert_exact

pytestmark = pytest.mark.unit
offline_inputs = preparation_fixtures.offline_inputs


class AlternateTargetPreset(TargetWeightPreset):
    engine_id = "test_target_weight_variant"


def _catalog(catalog_type=EngineCatalog):
    definition = replace(ENGINE_DEFINITIONS["target_weight"], engine_id=AlternateTargetPreset.engine_id)
    return catalog_type((*ENGINE_REGISTRY.values(), EngineRegistration(definition, AlternateTargetPreset)))


def _config(offline_inputs, engine):
    return apply_config_overrides(
        offline_inputs, {"portfolio.engine": engine, "strategy.module": "strategy_library.builtin.target_weight_smoke"}
    )


def _run(cfg, host, catalog, *, bootstrap=None):
    return sessions.run_backtest_session(
        SessionRequest.from_config(cfg, artifact_policy="full"),
        runtime_host=host,
        engine_catalog=catalog,
        bootstrap=bootstrap,
        print_summary=False,
        raw_print=lambda *_: None,
    )


@pytest.mark.parametrize("mode", ["curve", "assess"])
def test_new_preset_traverses_authoring_execution_and_publication(offline_inputs, mode):
    resolutions = []

    class ObservedCatalog(EngineCatalog):
        def resolve(self, engine_id, run_mode):
            resolutions.append((engine_id, run_mode))
            return super().resolve(engine_id, run_mode)

    catalog = _catalog(ObservedCatalog)
    seen = []

    class ObservedBootstrap(RuntimeBootstrapService):
        def log_strategy_contract(self, ctx, strategy):
            seen.append(ctx.execution)
            return super().log_strategy_contract(ctx, strategy)

    host = RuntimeHost(memory_budget_bytes=64 * 1024**2)
    try:
        outputs = []
        for engine in ("target_weight", AlternateTargetPreset.engine_id):
            cfg = apply_config_overrides(_config(offline_inputs, engine), {"run.run_mode": mode})
            outcome = _run(cfg, host, catalog, bootstrap=ObservedBootstrap())
            assert outcome.ctx.meta["extra"]["status"] == "completed"
            assert outcome.ctx.prepared.execution is seen[-1]
            assert outcome.ctx.execution.engine_id == engine
            assert outcome.ctx.strategy_runtime_requirements is not None
            outputs.append(replace(outcome.result.payload, engine_id="target_weight"))
            root = Path(cfg.paths.signal_data).parent
            published = resolve_current_generation(root)
            assert published.generation_id == outcome.ctx.run_id
            required = {
                "target_weight_program",
                "target_weight_targets",
                "target_weight_intents",
                "target_weight_positions",
            }
            for key in required:
                paths = published.paths_for_catalog(key)
                assert len(paths) == 1 and paths[0].is_file()
            for entry in published.manifest["artifacts"]:
                path = published.artifact_path(entry["relative_path"])
                assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"]
            manifest = json.loads(published.paths_for_catalog("artifact_manifest")[0].read_text(encoding="utf-8"))
            run_metadata = json.loads(published.paths_for_catalog("run_metadata")[0].read_text(encoding="utf-8"))
            assert run_metadata["execution_profile"] == outcome.ctx.execution.to_dict()
            assert required <= set(manifest["required_artifacts"])
            assert manifest["summary"]["missing_required"] == []
            assert not has_pending_generation(root, outcome.ctx.run_id)
            assert host.budget.stats()["used_memory_bytes"] == 0
        _assert_exact(outputs[1], outputs[0])
        assert resolutions == [("target_weight", mode), (AlternateTargetPreset.engine_id, mode)]
    finally:
        host.close()


def test_supplied_execution_is_carried_without_re_resolving(offline_inputs, monkeypatch):
    catalog = _catalog()
    cfg = _config(offline_inputs, AlternateTargetPreset.engine_id)
    execution = catalog.resolve(cfg.portfolio.engine, cfg.run.run_mode)
    request = SessionRequest.from_config(cfg, artifact_policy="full", execution=execution)
    monkeypatch.setattr(
        EngineCatalog, "resolve", lambda *_args, **_kwargs: pytest.fail("resolved execution was queried again")
    )
    host = RuntimeHost(memory_budget_bytes=64 * 1024**2)
    try:
        outcome = sessions.run_backtest_session(
            request, runtime_host=host, engine_catalog=catalog, print_summary=False, raw_print=lambda *_: None
        )
        assert outcome.ctx.prepared.execution is execution
        assert outcome.ctx.meta["extra"]["status"] == "completed"
        assert host.budget.stats()["used_memory_bytes"] == 0
    finally:
        host.close()


def test_authoring_projection_never_loads_an_engine_catalog():
    import subprocess
    import sys

    script = """
import sys
from types import SimpleNamespace
from strategies.authoring.requirements import RuntimeEnvironment
from strategies.authoring.capabilities import capability_payload
execution = SimpleNamespace(engine_id="host_owned", run_mode="curve", uses_strategy_weights=True, uses_config_weights=False)
runtime = RuntimeEnvironment.standard_v1(execution=execution)
assert "target_weight_decision" in runtime.supported_capabilities
record = capability_payload("target_weight_decision", runtime_id="v1", execution=execution)
assert record["runtime"]["status"] == "available"
assert not any(name.startswith("backtest.engines") for name in sys.modules)
"""
    subprocess.run([sys.executable, "-c", script], check=True, capture_output=True, text=True)


def test_missing_new_preset_artifact_preserves_previous_generation(offline_inputs, monkeypatch):
    catalog = _catalog()
    cfg = _config(offline_inputs, AlternateTargetPreset.engine_id)
    root = Path(cfg.paths.signal_data).parent
    host = RuntimeHost(memory_budget_bytes=64 * 1024**2)
    original_stage = sessions.stage_session_result
    captured = []

    def lose_required_output(ctx, result):
        staged = original_stage(ctx, result)
        (Path(ctx.cfg.paths.net_value_unique_date) / "portfolio_intents.csv").unlink()
        captured.append(ctx)
        return staged

    try:
        initial = _run(cfg, host, catalog)
        pointer = current_pointer_path(root).read_bytes()
        monkeypatch.setattr(sessions, "stage_session_result", lose_required_output)
        with pytest.raises(ArtifactGenerationError, match="required"):
            _run(cfg, host, catalog)
        assert captured[0].meta["extra"]["status"] == "failed"
        assert current_pointer_path(root).read_bytes() == pointer
        assert resolve_current_generation(root).generation_id == initial.ctx.run_id
        assert not has_pending_generation(root, captured[0].run_id)
        assert host.budget.stats()["used_memory_bytes"] == 0
    finally:
        host.close()


def test_cash_slot_model_does_not_implicitly_admit_reentry(offline_inputs):
    from backtest.engines.contracts import CASH_AGGREGATE, ExecutionProfile
    from backtest.engines.vectorized import VectorizedPreset

    calls = []
    definition = replace(
        ENGINE_DEFINITIONS["slot"],
        engine_id="cash_without_reentry",
        profiles={"curve": ExecutionProfile(CASH_AGGREGATE, "curve")},
    )

    def factory():
        calls.append("composed")
        return VectorizedPreset(definition.engine_id, CASH_AGGREGATE)

    catalog = EngineCatalog((*ENGINE_REGISTRY.values(), EngineRegistration(definition, factory)))
    cfg = apply_config_overrides(
        offline_inputs, {"portfolio.engine": definition.engine_id, "portfolio.rebalance_on_reentry": True}
    )
    host = RuntimeHost(memory_budget_bytes=64 * 1024**2)
    try:
        outcome = _run(cfg, host, catalog)
        assert outcome.result is None
        assert outcome.ctx.meta["extra"]["status"] == "failed"
        assert calls == []
        assert host.budget.stats()["used_memory_bytes"] == 0
    finally:
        host.close()


def test_composition_rejects_an_operation_the_factory_does_not_implement():
    from types import SimpleNamespace

    from core.exceptions import DataValidationError

    definition = replace(ENGINE_DEFINITIONS["slot"], engine_id="unsupported_reentry")
    catalog = EngineCatalog((EngineRegistration(definition, lambda: SimpleNamespace(engine_id=definition.engine_id)),))
    with pytest.raises(DataValidationError, match="does not implement declared reentry"):
        catalog.compose(definition.engine_id)


@pytest.mark.parametrize(
    "field,value", [("api_version", True), ("supports_reentry_rebalance", 1), ("decision_kind", [])]
)
def test_execution_transfer_rejects_coercible_or_untyped_values(field, value):
    from backtest.engines.contracts import ResolvedExecution, resolve_execution

    execution = resolve_execution("target_weight", "curve")
    assert ResolvedExecution.from_dict(execution.to_dict()) == execution
    with pytest.raises(ValueError):
        ResolvedExecution.from_dict({**execution.to_dict(), field: value})


@pytest.mark.parametrize(
    "field,value", [("api_version", 2), ("supports_reentry_rebalance", 0), ("report_kind", "ledger_assessment")]
)
def test_validity_rejects_a_result_from_a_different_execution_profile(field, value):
    from backtest.engines.contracts import resolve_execution
    from strategies.authoring.run_validity import assess_run

    execution = resolve_execution("target_weight", "curve")
    summary = {
        "ok": True,
        "status": "completed",
        "audit": {"status": "pass"},
        "contract_check": {"ok": True},
        "execution_contract": {"portfolio.engine": "target_weight", "run.run_mode": "curve"},
        "execution_profile": execution.to_dict(),
    }
    assert assess_run(summary, resolved_execution=execution)["run_valid"]
    summary["execution_profile"] = {**execution.to_dict(), field: value}
    assert "execution_mismatch" in assess_run(summary, resolved_execution=execution)["invalid_reasons"]


@pytest.mark.parametrize(
    "model,kind,report", [("shared_cash", "ledger", "curve"), ("cash_slots", "segments", "signal_assessment")]
)
def test_operation_declaration_rejects_incompatible_model_or_mode(model, kind, report):
    from backtest.engines.contracts import CalculationPolicy, ExecutionProfile

    with pytest.raises(ValueError, match="cash-slot curve"):
        ExecutionProfile(CalculationPolicy(model, kind), report, supports_reentry_rebalance=True)


def test_wrong_result_cannot_downgrade_the_required_execution_protocol(offline_inputs):
    from backtest.engines.contracts import EngineResult
    from backtest.result import VectorizedExecutionArtifacts
    from core.exceptions import DataValidationError

    class WrongResultPreset(AlternateTargetPreset):
        def run(self, request):
            return EngineResult(self.engine_id, VectorizedExecutionArtifacts(None, {}, {}), {})

    catalog = _catalog()
    definition = catalog.definitions[AlternateTargetPreset.engine_id]
    wrong = EngineCatalog((*ENGINE_REGISTRY.values(), EngineRegistration(definition, WrongResultPreset)))
    cfg = _config(offline_inputs, definition.engine_id)
    root = Path(cfg.paths.signal_data).parent
    host = RuntimeHost(memory_budget_bytes=64 * 1024**2)
    try:
        initial = _run(cfg, host, catalog)
        pointer = current_pointer_path(root).read_bytes()
        with pytest.raises(DataValidationError, match="TargetWeightExecutionArtifacts"):
            _run(cfg, host, wrong)
        assert current_pointer_path(root).read_bytes() == pointer
        assert resolve_current_generation(root).generation_id == initial.ctx.run_id
        assert host.budget.stats()["used_memory_bytes"] == 0
    finally:
        host.close()
