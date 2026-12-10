from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest

from backtest.engines.contracts import ENGINE_DEFINITIONS, resolve_execution
from backtest.engines.registry import ENGINE_REGISTRY, EngineCatalog, EngineRegistration
from backtest.engines.target_weight import TargetWeightPreset
from web.domains.codex import service as codex_service
from web.domains.codex.execution import backtest_worker as codex_backtest_worker
from web.strategies.execution_plan import StrategyExecutionPlan
from web.tasks.backtest_queue import WebWorkerSettings

pytestmark = pytest.mark.unit
IMAGE = "sha256:" + "a" * 64


@pytest.mark.parametrize(
    "engine,count",
    [("legacy", 1), ("slot", 1), ("slot_broker", 1), ("broker", 1), ("fixed_rebalance", 0), ("target_weight", 2)],
)
def test_declared_stages_determine_sessions_and_reservation(engine, count):
    execution = resolve_execution(engine, "curve")
    plan = StrategyExecutionPlan(execution, isolated=True)
    assert len(plan.session_roles) == count
    assert plan.sandbox_memory_bytes(512) == count * 512
    assert StrategyExecutionPlan(execution, isolated=False).session_roles == ()


@pytest.fixture
def command(tmp_path, monkeypatch):
    class Variant(TargetWeightPreset):
        engine_id = "test_web_target_variant"

    definition = replace(ENGINE_DEFINITIONS["target_weight"], engine_id=Variant.engine_id)
    catalog = EngineCatalog((*ENGINE_REGISTRY.values(), EngineRegistration(definition, Variant)))
    request = {
        "portfolio_engine": definition.engine_id,
        "run_mode": "curve",
        "start_date": "20240101",
        "end_date": "20240131",
        "target_exposure": 0.5,
        "max_positions": 2,
        "rebalance_frequency": "daily",
    }
    base = WebWorkerSettings(memory_bytes=512 * 1024**2, parent_reserve_bytes=128 * 1024**2)
    monkeypatch.setattr(codex_service.WebWorkerSettings, "from_environment", staticmethod(lambda: base))
    monkeypatch.setattr(codex_service.runs, "get_run", lambda *_: {"execution_backend": "isolated_preview"})
    monkeypatch.setattr(codex_service, "available_memory_bytes", lambda: 8 * 1024**3)
    monkeypatch.setenv("WEB_CODEX_SANDBOX_IMAGE", IMAGE)
    recorded = {}
    lease = SimpleNamespace(task_id="policy-worker", update_metadata=lambda **values: recorded.update(values))
    settings, fixed, configured = codex_service._execution_settings(lease, request, None, engine_catalog=catalog)
    assert not fixed and not configured
    assert recorded["memory_admission"]["required_bytes"] == 4 * base.memory_bytes + base.parent_reserve_bytes
    monkeypatch.setattr(
        codex_service,
        "request_execution",
        lambda *_args, **_kwargs: pytest.fail("worker re-resolved an admitted policy"),
    )
    source = tmp_path / "candidate.py"
    source.write_text("# transport fixture\n", encoding="utf-8")
    from web.domains.codex.execution.worker_process import build_backtest_worker_command

    payload = build_backtest_worker_command(source, tmp_path, request, settings)
    names = [payload["isolated"][role] for role in ("container_name", "decision_container_name")]
    assert len(set(names)) == len(settings.execution_plan.session_roles) == 2
    assert "--allow-outside-generated" not in payload["args"]
    return payload, catalog, settings.execution_plan


@pytest.mark.parametrize("fails", [False, True])
def test_new_preset_creates_and_closes_the_admitted_sessions(command, monkeypatch, fails):
    payload, catalog, admitted = command
    opened, closed, observed = [], [], []

    class Session:
        def __init__(self, *, container_name, **kwargs):
            self.name = container_name

        def __enter__(self):
            opened.append(self.name)
            return self

        def __exit__(self, *_):
            closed.append(self.name)

    def descriptor(**kwargs):
        assert kwargs["session"] is not kwargs["decision_session"]
        return object()

    def backtest(**kwargs):
        observed.append(kwargs)
        assert kwargs["resolved_execution"] == admitted.execution
        assert kwargs["engine_catalog"] is catalog
        assert kwargs["extra_overrides"]["portfolio.engine"] == admitted.execution.engine_id
        if fails:
            raise RuntimeError("worker calculation failed")
        return {"ok": True}

    monkeypatch.setattr("strategies.isolation.client.DockerStrategySession", Session)
    monkeypatch.setattr("strategies.isolation.adapter.isolated_descriptor", descriptor)
    monkeypatch.setattr("app.agent_backtest_service.run_agent_strategy_backtest", backtest)
    if fails:
        with pytest.raises(RuntimeError, match="worker calculation failed"):
            codex_backtest_worker.run_isolated(payload, engine_catalog=catalog)
    else:
        assert codex_backtest_worker.run_isolated(payload, engine_catalog=catalog) == 0
    assert len(observed) == 1
    assert opened == [payload["isolated"]["container_name"], payload["isolated"]["decision_container_name"]]
    assert closed == list(reversed(opened))


def test_worker_releases_feature_session_if_decision_session_fails_to_open(command, monkeypatch):
    from contextlib import contextmanager

    payload, catalog, _admitted = command
    closed = []

    @contextmanager
    def session(*, container_name, **_kwargs):
        if container_name == payload["isolated"]["decision_container_name"]:
            raise RuntimeError("decision session failed to start")
        try:
            yield object()
        finally:
            closed.append(container_name)

    monkeypatch.setattr("strategies.isolation.client.DockerStrategySession", session)
    monkeypatch.setattr(
        "strategies.isolation.adapter.isolated_descriptor",
        lambda **_kwargs: pytest.fail("built a descriptor before all sessions were ready"),
    )

    with pytest.raises(RuntimeError, match="decision session failed to start"):
        codex_backtest_worker.run_isolated(payload, engine_catalog=catalog)

    assert closed == [payload["isolated"]["container_name"]]


@pytest.mark.parametrize("tamper", ["roles", "version", "version_bool", "mode", "missing_decision"])
def test_worker_rejects_protocol_drift_before_creating_any_session(command, monkeypatch, tamper):
    payload, catalog, _admitted = command
    payload = deepcopy(payload)
    isolated = payload["isolated"]
    if tamper == "roles":
        payload["execution_plan"]["session_roles"] = ["features"]
    elif tamper == "version":
        payload["execution_plan"]["execution"]["api_version"] = 2
    elif tamper == "version_bool":
        payload["execution_plan"]["execution"]["api_version"] = True
    elif tamper == "mode":
        isolated["request"]["run_mode"] = "assess"
    else:
        isolated.pop("decision_container_name")
    monkeypatch.setattr(
        "strategies.isolation.client.DockerStrategySession",
        lambda **_: pytest.fail("created a session before policy verification"),
    )
    with pytest.raises(ValueError):
        codex_backtest_worker.run_isolated(payload, engine_catalog=catalog)


def test_trusted_worker_forwards_only_the_verified_policy(monkeypatch):
    import json

    execution = resolve_execution("slot_broker", "curve")
    plan = StrategyExecutionPlan(execution, isolated=False)
    calls = []
    monkeypatch.setattr("app.authoring_worker.run_trusted_backtest", lambda args: calls.append(args) or 0)
    command = {"args": ["backtest", "--module", "strategy_library.generated.fixture"], "execution_plan": plan.to_dict()}
    assert codex_backtest_worker.run_trusted(command) == 0
    assert calls[0][:2] == ["--module", "strategy_library.generated.fixture"]
    assert calls[0][-2] == "--execution-profile-json"
    assert json.loads(calls[0][-1]) == execution.to_dict()
    command["execution_plan"]["execution"]["api_version"] = 2
    with pytest.raises(ValueError, match="local policy declaration"):
        codex_backtest_worker.run_trusted(command)
    assert len(calls) == 1


def test_cleanup_attempts_every_owned_session_even_if_one_fails(monkeypatch):
    from web.domains.codex.execution import isolation_lifecycle as codex_isolation_lifecycle

    names = ["jshs-strategy-" + "a" * 32, "jshs-strategy-" + "b" * 32]
    attempts, metadata = [], {}

    def remove(_docker, name):
        attempts.append(name)
        return name == names[1]

    monkeypatch.setattr(codex_isolation_lifecycle, "remove_owned_container", remove)
    lease = SimpleNamespace(update_metadata=lambda **values: metadata.update(values))
    with pytest.raises(RuntimeError, match="sandbox_cleanup_unconfirmed"):
        codex_isolation_lifecycle.cleanup_codex_sandboxes(lease, names)
    assert attempts == names
    assert metadata["isolation_cleanup_pending"] is True
    assert metadata["active_sandbox_names"] == names
