from __future__ import annotations

from dataclasses import FrozenInstanceError
from types import SimpleNamespace

import pytest

from app import backtest_session_service as service
from app.runtime_host import RuntimeHost
from app.runtime_request import ResourceRequest, RuntimeRequest, SessionRequest
from backtest.artifacts import ArtifactPolicy

pytestmark = pytest.mark.unit


def _config(tmp_path, *, start="20240101"):
    return SimpleNamespace(
        backtest=SimpleNamespace(start_time=start, end_time="20240131"),
        paths=SimpleNamespace(signal_data=tmp_path / "default" / "signal_data"),
        strategy=SimpleNamespace(module="strategy_library.builtin.offline_smoke"),
        run=SimpleNamespace(quiet=True),
    )


def _descriptor(*, session_bound=False, identity="prepared"):
    return SimpleNamespace(
        strategy=object(),
        contract_hash=identity,
        plan=SimpleNamespace(shared_plan=SimpleNamespace(transition={"sandbox_session_bound": session_bound})),
    )


def test_default_session_uses_one_config_snapshot_and_freezes_stock_scope(tmp_path):
    cfg = _config(tmp_path)
    codes = ["300002.SZ", "300001.SZ"]
    request = SessionRequest.from_config(cfg, stock_code_list=codes, artifact_policy="full")

    cfg.backtest.start_time = "20990101"
    codes.reverse()

    assert request.config is request.runtime.config
    assert request.config.backtest.start_time == "20240101"
    assert request.stock_code_list == ("300002.SZ", "300001.SZ")
    assert request.artifact_policy is ArtifactPolicy.FULL
    with pytest.raises(FrozenInstanceError):
        request.stock_code_list = ()


def test_explicit_runtime_request_owns_config_identity_output_and_policy(tmp_path):
    requested_config = _config(tmp_path)
    runtime = RuntimeRequest.for_session(
        requested_config, run_id="requested-run", output_root=tmp_path / "explicit", output_policy=ArtifactPolicy.NONE
    )
    request = SessionRequest(runtime)

    assert request.runtime is runtime
    assert request.config is runtime.config
    assert request.config.backtest.start_time == "20240101"
    assert request.runtime.run_id == "requested-run"
    assert request.runtime.output_root == (tmp_path / "explicit").resolve()
    assert request.artifact_policy is ArtifactPolicy.NONE


@pytest.mark.parametrize("missing", ["config", "policy", "runtime_type"])
def test_incomplete_runtime_request_is_rejected_before_admission(tmp_path, missing):
    if missing == "runtime_type":
        with pytest.raises(TypeError, match="RuntimeRequest"):
            SessionRequest(object())
        return
    runtime = RuntimeRequest(
        config=None if missing == "config" else _config(tmp_path),
        output_policy=None if missing == "policy" else ArtifactPolicy.FULL,
        output_root=tmp_path,
    )
    with pytest.raises((TypeError, ValueError), match="config|ArtifactPolicy"):
        SessionRequest(runtime)


@pytest.mark.parametrize("explicit_runtime", [False, True])
def test_descriptor_is_the_only_owner_of_the_prepared_strategy(tmp_path, explicit_runtime):
    descriptor = _descriptor()
    runtime = RuntimeRequest.for_session(_config(tmp_path), output_policy=ArtifactPolicy.NONE, descriptor=descriptor)
    request = (
        SessionRequest(runtime)
        if explicit_runtime
        else SessionRequest.from_config(_config(tmp_path), descriptor=descriptor)
    )
    assert request.descriptor is descriptor
    assert request.runtime.descriptor is descriptor
    assert request.strategy is descriptor.strategy
    assert runtime.descriptor is descriptor


def test_explicit_runtime_owns_descriptor_and_resource_requirements(tmp_path):
    cfg = _config(tmp_path)
    descriptor = _descriptor()
    resources = ResourceRequest(memory_bytes=1024)
    runtime = RuntimeRequest.for_session(
        cfg, descriptor=descriptor, resource_request=resources, output_policy=ArtifactPolicy.NONE
    )
    request = SessionRequest(runtime)
    assert request.runtime is runtime
    assert request.runtime.resources is resources
    assert request.descriptor is descriptor


@pytest.mark.parametrize(
    "legacy_name",
    [
        "cfg",
        "runtime_request",
        "prepared_strategy",
        "prepared_strategy_descriptor",
        "resource_request",
        "artifact_policy",
        "stock_code_list",
        "execution_cache",
    ],
)
def test_parallel_business_inputs_are_rejected_before_creating_a_host(tmp_path, monkeypatch, legacy_name):
    request = SessionRequest.from_config(_config(tmp_path))
    monkeypatch.setattr(service, "get_runtime_host", lambda: pytest.fail("ambiguous request started a host"))
    with pytest.raises(TypeError, match=legacy_name):
        service.run_backtest_session(request, print_summary=False, **{legacy_name: object()})


def test_invalid_descriptor_is_rejected_before_creating_a_host(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "get_runtime_host", lambda: pytest.fail("invalid descriptor started a host"))
    with pytest.raises(ValueError, match="descriptor"):
        SessionRequest.from_config(_config(tmp_path), descriptor=SimpleNamespace(plan=object()))


def test_unresolved_config_cannot_start_a_session(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "get_runtime_host", lambda: pytest.fail("raw config started a host"))
    with pytest.raises(TypeError, match="SessionRequest"):
        service.run_backtest_session(_config(tmp_path), print_summary=False)


@pytest.mark.parametrize("scope", ["300001.SZ", b"300001.SZ", [1]])
def test_invalid_stock_scope_is_rejected_before_admission(tmp_path, scope):
    with pytest.raises(TypeError, match="stock_code_list"):
        SessionRequest.from_config(_config(tmp_path), stock_code_list=scope)


def test_dataclass_types_cannot_be_frozen_as_parameter_instances(tmp_path):
    with pytest.raises(TypeError, match="dataclass instances"):
        RuntimeRequest(output_root=tmp_path, parameters={"resources": ResourceRequest})


def test_explicit_request_cannot_silently_discard_config_overrides(tmp_path, monkeypatch):
    request = SessionRequest.from_config(_config(tmp_path))
    monkeypatch.setattr(service, "apply_config_overrides", lambda *args: pytest.fail("ambiguous config was prepared"))
    monkeypatch.setattr(service, "get_runtime_host", lambda: pytest.fail("ambiguous request started a host"))
    with pytest.raises(TypeError, match="positional"):
        service.run_backtest_session(request, {"backtest.start_time": "20230101"}, print_summary=False)


def test_explicit_request_is_not_reparsed_by_the_session(tmp_path, monkeypatch):
    runtime = RuntimeRequest.for_session(_config(tmp_path), output_policy=ArtifactPolicy.NONE)
    host = RuntimeHost(memory_budget_bytes=64)
    monkeypatch.setattr(service, "apply_config_overrides", lambda *args: pytest.fail("ignored config was reparsed"))
    monkeypatch.setattr(service, "_run_backtest_session_impl", lambda request, **kwargs: request.config)
    try:
        result = service.run_backtest_session(SessionRequest(runtime), runtime_host=host, print_summary=False)
        assert result is runtime.config
    finally:
        host.close()


@pytest.mark.parametrize("session_bound", [False, True])
def test_host_and_execution_receive_the_same_prepared_descriptor(tmp_path, monkeypatch, session_bound):
    cfg = _config(tmp_path)
    descriptor = _descriptor(session_bound=session_bound)
    runtime = RuntimeRequest.for_session(
        cfg, run_id="prepared-run", output_policy=ArtifactPolicy.NONE, descriptor=descriptor
    )
    host = RuntimeHost(memory_budget_bytes=64)
    observed = []

    def execute(request, *, resources, **kwargs):
        observed.append((request, resources))
        return resources.compiled_plan

    monkeypatch.setattr(service, "_run_backtest_session_impl", execute)
    try:
        actual = service.run_backtest_session(SessionRequest(runtime), runtime_host=host, print_summary=False)
        assert actual is descriptor.plan
        request, resources = observed[0]
        assert resources.request is request.runtime
        assert resources.request.descriptor is request.descriptor is descriptor
        assert request.runtime.run_id == runtime.run_id
        assert host.plan_cache.stats()["entries"] == (0 if session_bound else 1)
        assert host.budget.stats()["used_memory_bytes"] == 0
    finally:
        host.close()


def test_context_rejects_resources_from_another_run_before_opening_output(tmp_path):
    request = SessionRequest.from_config(_config(tmp_path))
    wrong = RuntimeRequest.for_session(_config(tmp_path), run_id="another-run")
    with pytest.raises(ValueError, match="resources"):
        service._build_session_context(
            request,
            raw_print=print,
            bootstrap=SimpleNamespace(build_runtime=lambda *args, **kwargs: pytest.fail("output was opened")),
            resources=SimpleNamespace(request=wrong, execution_cache=None),
        )
