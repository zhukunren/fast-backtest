from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.runtime_host import (
    ResourceBudgetError,
    RuntimeCancelledError,
    RuntimeHost,
    RuntimeHostBusyError,
    RuntimeHostError,
)
from app.runtime_request import ResourceRequest, RuntimeRequest, _freeze, _portable_identity
from app.runtime_resources import CancellationToken, ResourceBudget
from app.runtime_resources import RuntimeHostError as ResourceRuntimeHostError
from app.runtime_service import close_runtime_host, get_runtime_host
from core.caching.plan_cache import ExecutionCache
from tests_support.cache_fixtures import make_node_key


def _request(
    run_id: str,
    *,
    snapshot: str = "panel-v1",
    output_root: Path | None = None,
    resource_request: ResourceRequest | None = None,
    parameters=None,
) -> RuntimeRequest:
    return RuntimeRequest(
        run_id=run_id,
        snapshot_lease_identity={"dataset": snapshot},
        source_closure={"sha256": "source-v1"},
        config={"run_id": run_id},
        parameters=parameters or {"threshold": 0.1},
        output_policy={"kind": "test", "run_id": run_id},
        output_root=output_root or Path("output") / run_id,
        resource_request=resource_request or ResourceRequest(),
    )


def test_runtime_request_freezes_parameters_and_separates_run_identity(tmp_path: Path) -> None:
    parameters = {"threshold": {"value": 0.1}}
    request = _request("run-a", output_root=tmp_path / "a", parameters=parameters)
    changed = RuntimeRequest(
        run_id="run-b",
        snapshot_lease_identity=request.snapshot_lease_identity,
        source_closure=request.source_closure,
        config={"run_id": "run-b"},
        parameters={"threshold": {"value": 0.2}},
        output_policy={"kind": "test"},
        output_root=tmp_path / "b",
    )

    assert request.run_id == "run-a"
    assert request.output_root == (tmp_path / "a").resolve()
    assert request.parameters["threshold"]["value"] == 0.1
    with pytest.raises(TypeError):
        request.parameters["new"] = 1  # type: ignore[index]
    assert request.cache_identity != changed.cache_identity
    _ = parameters


def test_runtime_host_cancel_releases_owned_state() -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    request = _request("cancelled", resource_request=ResourceRequest(memory_bytes=16))

    def cancel_inside(resources):
        assert host.cancel("cancelled") is True
        resources.check_cancelled()

    with pytest.raises(RuntimeCancelledError):
        host.run(request, runner=cancel_inside)

    assert host.stats()["cancelled"] == 1
    assert host.stats()["budget"]["used_memory_bytes"] == 0
    host.close()


def test_resource_budget_reservation_promotion_expansion_and_cleanup() -> None:
    token = CancellationToken()
    assert token.cancelled is False
    token.cancel()
    assert token.is_cancelled is True
    with pytest.raises(RuntimeCancelledError):
        token.raise_if_cancelled()

    budget = ResourceBudget(memory_bytes=100, cpu_tokens=2)
    reservation = budget.reserve(ResourceRequest(memory_bytes=40, cpu_tokens=1), run_id="budget")
    hold = reservation.promote(key="resident", memory_bytes=10)
    assert hold is not None
    assert hold.released is False
    reservation.expand(memory_bytes=20, cpu_tokens=1)
    assert budget.stats()["used_memory_bytes"] == 60
    with pytest.raises(ValueError, match="promotion"):
        reservation.promote(key="too-much", memory_bytes=100)
    with pytest.raises(ValueError, match="expansion"):
        reservation.expand(memory_bytes=-1)
    hold.release()
    hold.release()
    reservation.release()
    with pytest.raises(ResourceRuntimeHostError, match="released"):
        reservation.expand(memory_bytes=1)
    assert budget.stats()["used_memory_bytes"] == 0

    limited = ResourceBudget(memory_bytes=50, cpu_tokens=1)
    active = limited.reserve(ResourceRequest(memory_bytes=40), run_id="limited")
    with pytest.raises(ResourceBudgetError, match="expand"):
        active.expand(memory_bytes=20)
    active.release()
    with pytest.raises(ResourceBudgetError, match="insufficient"):
        limited.reserve(ResourceRequest(memory_bytes=51), run_id="rejected")


def test_runtime_host_close_cancels_active_request() -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    started = threading.Event()
    finished = threading.Event()
    errors: list[BaseException] = []
    request = _request("close-active", resource_request=ResourceRequest(memory_bytes=8))

    def runner(resources):
        started.set()
        while not resources.cancellation.is_cancelled:
            time.sleep(0.001)
        resources.check_cancelled()

    def submit() -> None:
        try:
            host.run(request, runner=runner)
        except BaseException as exc:
            errors.append(exc)
        finally:
            finished.set()

    thread = threading.Thread(target=submit)
    thread.start()
    assert started.wait(timeout=2.0)
    host.close()
    assert finished.wait(timeout=2.0)
    thread.join(timeout=2.0)
    assert any(isinstance(exc, RuntimeCancelledError) for exc in errors)
    assert host.closed is True


def test_runtime_host_close_is_idempotent_and_rejects_new_requests() -> None:
    host = RuntimeHost()
    host.close()
    host.close()

    with pytest.raises(RuntimeHostError, match="closed"):
        host.run(_request("after-close"), runner=lambda _resources: None)


def test_embedded_runtime_service_recreates_closed_host() -> None:
    first = get_runtime_host()
    assert get_runtime_host() is first
    close_runtime_host()
    second = get_runtime_host()
    assert second is not first
    close_runtime_host()


def test_runtime_request_freeze_identity_and_validation_edges(tmp_path: Path) -> None:
    @dataclass(frozen=True)
    class _Identity:
        module_path: str = "tests.identity"
        contract_hash: str = "contract-v1"

    class _ToDict:
        def to_dict(self):
            return {"kind": "portable"}

    frozen = _freeze({"set": {3, 1}, "path": tmp_path, "dataclass": _Identity()})
    assert tuple(frozen["set"]) == (1, 3)
    assert frozen["path"] == tmp_path.resolve()
    with pytest.raises(ValueError, match="duplicate"):
        _freeze({1: "one", "1": "string"})
    cyclic: list[object] = []
    cyclic.append(cyclic)
    assert _portable_identity(cyclic) == ["<cycle>"]
    assert _portable_identity(_ToDict()) == {"kind": "portable"}

    assert ResourceRequest.coerce(None).total_memory_bytes == 0
    assert ResourceRequest.coerce({"memory_bytes": 2, "queue": 1}).queue is True
    with pytest.raises(TypeError, match="resource_request"):
        ResourceRequest.coerce("invalid")  # type: ignore[arg-type]
    for field_name in ("memory_bytes", "scratch_bytes", "cache_bytes"):
        with pytest.raises(ValueError, match=field_name):
            ResourceRequest(**{field_name: -1})
    for field_name in ("cpu_tokens", "workers"):
        with pytest.raises(ValueError, match=field_name):
            ResourceRequest(**{field_name: 0})

    base = {"snapshot_lease_identity": {"dataset": "x"}, "source_closure": {"source": "x"}}
    with pytest.raises(ValueError, match="run_id"):
        RuntimeRequest(run_id="", **base)
    with pytest.raises(ValueError, match="snapshot_lease_identity"):
        RuntimeRequest(source_closure={"source": "x"}, snapshot_lease_identity={})
    with pytest.raises(ValueError, match="snapshot_lease_identity"):
        RuntimeRequest(snapshot_lease_identity=" ", source_closure={"source": "x"})
    with pytest.raises(ValueError, match="source_closure"):
        RuntimeRequest(snapshot_lease_identity={"x": 1}, source_closure={})
    with pytest.raises(TypeError, match="parameters"):
        RuntimeRequest(parameters=[], **base)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="schema_version"):
        RuntimeRequest(schema_version=99, **base)

    cfg = SimpleNamespace(
        panel=SimpleNamespace(
            source="parquet", path="panel.parquet", pit_snapshot_root="", pit_snapshot_id="", pit_snapshot_version=""
        ),
        strategy=SimpleNamespace(module="tests.strategy"),
        backtest=SimpleNamespace(start_time="2024-01-01", end_time="2024-01-31"),
        paths=SimpleNamespace(signal_data=str(tmp_path / "signals" / "signals.csv")),
    )
    session_request = RuntimeRequest.for_session(cfg, run_id="session")
    identity = session_request.to_identity_dict()
    assert session_request.request_id == "session"
    assert session_request.snapshot_identity["panel_path"] == "panel.parquet"
    assert identity["resource_request"]["workers"] == 1
    assert session_request.output_root == (tmp_path / "signals").resolve()


def test_host_validates_runtime_request_and_admission_before_calling_runner() -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    try:
        with pytest.raises(TypeError, match="RuntimeRequest"):
            host.run(object(), runner=lambda _: None)  # type: ignore[arg-type]
        with pytest.raises(TypeError, match="runner"):
            host.run(RuntimeRequest(), runner=None)  # type: ignore[arg-type]
        request = _request("large", resource_request=ResourceRequest(memory_bytes=65))
        with pytest.raises(ResourceBudgetError, match="insufficient"):
            host.run(request, runner=lambda _: pytest.fail("unadmitted request executed"))
        assert host.stats()["failed"] == 1
        assert host.stats()["budget"]["used_memory_bytes"] == 0
    finally:
        host.close()


@pytest.mark.parametrize("stop", ["cancel", "close"])
def test_host_stops_after_admission_before_calling_runner(stop, monkeypatch) -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    reserve = host.budget.reserve

    def reserve_and_stop(*args, **kwargs):
        reservation = reserve(*args, **kwargs)
        if stop == "cancel":
            assert host.cancel("initializing")
        else:
            host.close()
        return reservation

    monkeypatch.setattr(host.budget, "reserve", reserve_and_stop)
    request = _request("initializing", resource_request=ResourceRequest(memory_bytes=16))
    try:
        with pytest.raises(RuntimeCancelledError):
            host.run(request, runner=lambda _: pytest.fail("cancelled request executed"))
        stats = host.stats()
        assert stats["cancelled"] == 1
        assert not stats["active"]
        assert stats["budget"]["used_memory_bytes"] == 0
    finally:
        host.close()


def test_nested_run_keeps_outer_request_active(tmp_path: Path) -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    outer = _request("outer", output_root=tmp_path)
    inner = _request("inner", output_root=tmp_path)

    def run_outer(resources):
        with pytest.raises(RuntimeHostBusyError, match="nested"):
            host.run(inner, runner=lambda _: pytest.fail("nested account executed"))
        assert host.stats()["active_run_id"] == resources.request.run_id == "outer"
        return "outer-completed"

    try:
        assert host.run(outer, runner=run_outer) == "outer-completed"
        assert host.stats()["runs"] == host.stats()["completed"] == 1
    finally:
        host.close()


def test_cache_clear_failure_releases_retained_input_and_preserves_cache_accounting(monkeypatch) -> None:
    cache = ExecutionCache()
    host = RuntimeHost(execution_cache=cache, memory_budget_bytes=4096)
    request = _request("input", resource_request=ResourceRequest(memory_bytes=64))
    host.run(request, runner=lambda _: None)
    cache.get_or_compute_node(make_node_key("retained"), lambda: {})
    retained = cache.stats()["memory_bytes"]
    assert retained > 0
    assert host.budget.stats()["resident_memory_bytes"] == retained + 64
    original_clear = cache.clear

    def fail_clear() -> None:
        raise RuntimeError("cache clear failed")

    monkeypatch.setattr(cache, "clear", fail_clear)
    try:
        host.close()
        assert host.stats()["input_holds"] == 0
        assert host.budget.stats()["resident_memory_bytes"] == cache.stats()["memory_bytes"] == retained
    finally:
        original_clear()
        cache.bind_memory_accountant(None)
    assert host.budget.stats()["used_memory_bytes"] == 0


def test_shutdown_cleanup_failure_does_not_replace_the_original_run_error(tmp_path: Path, monkeypatch) -> None:
    cache = ExecutionCache()
    host = RuntimeHost(execution_cache=cache, memory_budget_bytes=4096)
    original_clear = cache.clear
    run_error = ValueError("account execution failed")

    def fail_clear() -> None:
        raise RuntimeError("cache clear failed")

    def fail_run(resources) -> None:
        cache.get_or_compute_node(make_node_key("retained"), lambda: {})
        host.close()
        raise run_error

    monkeypatch.setattr(cache, "clear", fail_clear)
    try:
        with pytest.raises(ValueError) as raised:
            host.run(RuntimeRequest(output_root=tmp_path), runner=fail_run)
        assert raised.value is run_error
        assert host.closed and not host.stats()["active"]
        assert host.budget.stats()["resident_memory_bytes"] == cache.stats()["memory_bytes"] > 0
    finally:
        original_clear()
        cache.bind_memory_accountant(None)
    assert host.budget.stats()["used_memory_bytes"] == 0
