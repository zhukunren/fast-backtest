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
    RuntimeHostClosedError,
    RuntimeHostError,
    RuntimePlanCache,
)
from app.runtime_request import ResourceRequest, RuntimeRequest, _freeze, _portable_identity
from app.runtime_resources import CancellationToken, ResourceBudget, _invoke
from app.runtime_resources import RuntimeHostError as ResourceRuntimeHostError
from app.runtime_service import close_runtime_host, get_runtime_host
from tests_support.cache_fixtures import make_node_key


@dataclass
class _Lease:
    value: str
    close_calls: int = 0

    @property
    def panel(self) -> str:
        return f"panel:{self.value}"

    def close(self) -> None:
        self.close_calls += 1


def _request(
    run_id: str,
    *,
    snapshot: str = "panel-v1",
    output_root: Path | None = None,
    resource_request: ResourceRequest | None = None,
    snapshot_lease_factory=None,
    snapshot_lease=None,
    plan_factory=None,
    compiled_plan=None,
    parameters=None,
    runtime_state_owner=None,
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
        snapshot_lease=snapshot_lease,
        snapshot_lease_factory=snapshot_lease_factory,
        plan_factory=plan_factory,
        compiled_plan=compiled_plan,
        runtime_state_owner=runtime_state_owner,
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
    assert request.plan_identity != changed.plan_identity
    _ = parameters


def test_runtime_host_reuses_snapshot_and_plan_but_isolates_request_state(tmp_path: Path) -> None:
    host = RuntimeHost(memory_budget_bytes=512)
    leases: list[_Lease] = []
    snapshot_calls: list[str] = []
    plan_calls: list[str] = []
    observed: list[tuple[str, str, str, str]] = []

    def open_snapshot(request: RuntimeRequest) -> _Lease:
        snapshot_calls.append(request.run_id)
        lease = _Lease("panel-v1")
        leases.append(lease)
        return lease

    def compile_plan(request: RuntimeRequest) -> dict[str, str]:
        plan_calls.append(request.run_id)
        return {"source": str(request.source_closure["sha256"])}

    first = _request(
        "run-a",
        output_root=tmp_path / "a",
        resource_request=ResourceRequest(memory_bytes=64),
        snapshot_lease_factory=open_snapshot,
        plan_factory=compile_plan,
    )
    second = _request(
        "run-b",
        output_root=tmp_path / "b",
        resource_request=ResourceRequest(memory_bytes=64),
        snapshot_lease_factory=open_snapshot,
        plan_factory=compile_plan,
    )

    def run(resources):
        observed.append(
            (
                resources.request.run_id,
                str(resources.snapshot),
                str(resources.compiled_plan),
                str(resources.request.output_root),
            )
        )
        resources.execution_cache.get_or_compute_node(make_node_key("same-pure-node"), lambda: {})
        return resources.request.run_id

    assert host.run(first, runner=run) == "run-a"
    assert host.run(second, runner=run) == "run-b"
    assert snapshot_calls == ["run-a"]
    assert plan_calls == ["run-a"]
    assert [row[0] for row in observed] == ["run-a", "run-b"]
    assert observed[0][1] == observed[1][1] == "panel:panel-v1"
    assert observed[0][3] != observed[1][3]
    assert host.stats()["snapshot_leases"] == 1
    assert host.stats()["budget"]["active_memory_bytes"] == 0
    assert host.stats()["budget"]["resident_memory_bytes"] == 64 + host.execution_cache.stats()["memory_bytes"]
    host.execution_cache.clear()
    assert host.stats()["budget"]["resident_memory_bytes"] == 64
    assert leases[0].close_calls == 0

    host.close()
    assert leases[0].close_calls == 1
    assert host.stats()["snapshot_leases"] == 0
    assert host.stats()["budget"]["used_memory_bytes"] == 0
    assert host.stats()["execution_cache"]["node_entries"] == 0


def test_runtime_host_rejects_before_snapshot_or_plan_allocation() -> None:
    host = RuntimeHost(memory_budget_bytes=8)
    calls: list[str] = []
    request = _request(
        "too-large",
        resource_request=ResourceRequest(memory_bytes=9),
        snapshot_lease_factory=lambda _request: calls.append("snapshot"),
        plan_factory=lambda _request: calls.append("plan"),
    )

    with pytest.raises(ResourceBudgetError, match="insufficient"):
        host.run(request, runner=lambda _resources: None)

    assert calls == []
    stats = host.stats()
    assert stats["budget"]["used_memory_bytes"] == 0
    assert stats["budget"]["rejected_reservations"] == 1
    host.close()


def test_resource_rejection_preserves_previously_compiled_plan() -> None:
    host = RuntimeHost(memory_budget_bytes=8)
    plan = object()
    request = _request("rejected-reuse", resource_request=ResourceRequest(memory_bytes=9), compiled_plan=plan)
    assert host.get_or_compile_plan(request) is plan
    try:
        with pytest.raises(ResourceBudgetError):
            host.run(request, runner=lambda: pytest.fail("rejected request must not execute"))
        assert host.plan_cache.get(request.plan_identity) is plan
        assert host.budget.stats()["used_memory_bytes"] == 0
    finally:
        host.close()


def test_runtime_host_failure_releases_lease_reservation_and_caches() -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    lease = _Lease("failed")
    request = _request(
        "failed",
        resource_request=ResourceRequest(memory_bytes=32, cache_bytes=16),
        snapshot_lease=lease,
        compiled_plan={"plan": "failed"},
    )

    with pytest.raises(RuntimeError, match="boom"):
        host.run(request, runner=lambda _resources: (_ for _ in ()).throw(RuntimeError("boom")))

    stats = host.stats()
    assert lease.close_calls == 1
    assert stats["snapshot_leases"] == 0
    assert stats["budget"]["used_memory_bytes"] == 0
    assert stats["execution_cache"]["node_entries"] == 0
    assert stats["plan_cache"]["entries"] == 0
    host.close()


def test_runtime_host_failed_reuse_keeps_resident_plan_and_snapshot(tmp_path: Path) -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    lease = _Lease("shared")
    snapshot_calls: list[str] = []
    plan_calls: list[str] = []

    def open_snapshot(request: RuntimeRequest) -> _Lease:
        snapshot_calls.append(request.run_id)
        return lease

    def compile_plan(request: RuntimeRequest) -> dict[str, str]:
        plan_calls.append(request.run_id)
        return {"compiled_for": request.run_id}

    first = _request(
        "reuse-first",
        output_root=tmp_path / "first",
        resource_request=ResourceRequest(memory_bytes=32),
        snapshot_lease_factory=open_snapshot,
        plan_factory=compile_plan,
    )
    second = _request(
        "reuse-second",
        output_root=tmp_path / "second",
        resource_request=ResourceRequest(memory_bytes=32),
        snapshot_lease_factory=open_snapshot,
        plan_factory=compile_plan,
    )
    third = _request(
        "reuse-third",
        output_root=tmp_path / "third",
        resource_request=ResourceRequest(memory_bytes=32),
        snapshot_lease_factory=open_snapshot,
        plan_factory=compile_plan,
    )

    assert host.run(first, runner=lambda resources: resources.compiled_plan) == {"compiled_for": "reuse-first"}
    with pytest.raises(RuntimeError, match="second request failed"):
        host.run(second, runner=lambda _resources: (_ for _ in ()).throw(RuntimeError("second request failed")))

    after_failure = host.stats()
    assert after_failure["snapshot_leases"] == 1
    assert after_failure["plan_cache"]["entries"] == 1
    assert after_failure["budget"]["resident_memory_bytes"] == 32
    assert lease.close_calls == 0

    assert host.run(third, runner=lambda resources: resources.compiled_plan) == {"compiled_for": "reuse-first"}
    assert snapshot_calls == ["reuse-first"]
    assert plan_calls == ["reuse-first"]

    host.close()
    assert lease.close_calls == 1


def test_runtime_host_cancel_releases_owned_state() -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    lease = _Lease("cancelled")
    request = _request("cancelled", resource_request=ResourceRequest(memory_bytes=16), snapshot_lease=lease)

    def cancel_inside(resources):
        assert host.cancel("cancelled") is True
        resources.check_cancelled()

    with pytest.raises(RuntimeCancelledError):
        host.run(request, runner=cancel_inside)

    assert lease.close_calls == 1
    assert host.stats()["cancelled"] == 1
    assert host.stats()["budget"]["used_memory_bytes"] == 0
    host.close()


@pytest.mark.parametrize("stage", ["reservation", "snapshot"])
@pytest.mark.parametrize("stop", ["cancel", "close"])
def test_runtime_host_stops_between_initialization_stages(stage: str, stop: str, monkeypatch) -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    lease = _Lease("cancelled-initialization")
    calls: list[str] = []
    reserve = host.budget.reserve

    def stop_host() -> None:
        if stop == "cancel":
            assert host.cancel("initializing")
        else:
            host.close()

    def reserve_and_stop(*args, **kwargs):
        reservation = reserve(*args, **kwargs)
        stop_host()
        return reservation

    def open_snapshot():
        calls.append("snapshot")
        if stage == "snapshot":
            stop_host()
        return lease

    if stage == "reservation":
        monkeypatch.setattr(host.budget, "reserve", reserve_and_stop)
    request = _request(
        "initializing",
        resource_request=ResourceRequest(memory_bytes=16),
        snapshot_lease_factory=open_snapshot,
        plan_factory=lambda: calls.append("plan"),
    )
    try:
        with pytest.raises(RuntimeCancelledError):
            host.run(request, runner=lambda: calls.append("runner"))
        assert calls == (["snapshot"] if stage == "snapshot" else [])
        assert lease.close_calls == int(stage == "snapshot")
        stats = host.stats()
        assert stats["cancelled"] == 1
        assert not stats["active"]
        assert stats["budget"]["used_memory_bytes"] == 0
        assert stats["plan_cache"]["entries"] == 0
    finally:
        host.close()


@pytest.mark.parametrize("failed_cleanup", ["lease", "plan", "state", "all"])
def test_failed_run_preserves_its_error_and_attempts_remaining_cleanup(failed_cleanup: str, monkeypatch) -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    run_error = ValueError("account execution failed")
    cleanup_error = RuntimeError("cleanup unavailable")
    calls: list[str] = []

    class Lease:
        @property
        def close(self):
            calls.append("lease")
            if failed_cleanup in {"lease", "all"}:
                raise cleanup_error
            return lambda: None

    remove = host.plan_cache.remove

    def remove_plan(key: str):
        calls.append("plan")
        if failed_cleanup in {"plan", "all"}:
            raise cleanup_error
        return remove(key)

    def reset_state(**kwargs) -> None:
        calls.append("state")
        if failed_cleanup in {"state", "all"}:
            raise cleanup_error

    monkeypatch.setattr(host.plan_cache, "remove", remove_plan)
    monkeypatch.setattr("runtime_lifecycle.reset.reset_runtime_state", reset_state)
    request = _request(
        "failed-cleanup",
        resource_request=ResourceRequest(memory_bytes=16),
        snapshot_lease=Lease(),
        compiled_plan=object(),
        runtime_state_owner=SimpleNamespace(),
    )

    def fail_run():
        raise run_error

    try:
        with pytest.raises(ValueError) as raised:
            host.run(request, runner=fail_run)
        assert raised.value is run_error
        assert calls == ["lease", "plan", "state"]
        assert any("cleanup unavailable" in note for note in run_error.__notes__)
        assert len(run_error.__notes__) == (3 if failed_cleanup == "all" else 1)
        assert host.stats()["failed"] == 1
        assert not host.stats()["active"]
        assert host.budget.stats()["used_memory_bytes"] == 0
    finally:
        host.close()


def test_runtime_plan_cache_lru_and_compute_contract() -> None:
    with pytest.raises(ValueError, match="max_entries"):
        RuntimePlanCache(max_entries=0)
    cache = RuntimePlanCache(max_entries=2)
    with pytest.raises(ValueError, match="must not be blank"):
        cache.get(" ")

    assert cache.get("missing") is None
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1
    cache.put("c", 3)
    assert cache.get("b") is None
    assert cache.get_or_compute("a", lambda: pytest.fail("cache miss")) == 1
    assert cache.get_or_compute("d", lambda: None) is None
    cache.put("d", 4)
    assert cache.remove("missing") is None
    assert cache.remove("a") == 1
    cache.clear()
    assert cache.stats() == {"entries": 0, "hits": 0, "misses": 0}


def test_resource_budget_reservation_promotion_expansion_and_cleanup() -> None:
    token = CancellationToken()
    assert token.cancelled is False
    token.cancel()
    assert token.is_cancelled is True
    with pytest.raises(RuntimeCancelledError):
        token.raise_if_cancelled()
    assert _invoke(lambda: "zero", object()) == "zero"
    assert _invoke(lambda value: value + 1, 1) == 2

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


def test_runtime_host_validates_inputs_and_resolves_plan_sources(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="both"):
        RuntimeHost(memory_budget_bytes=1, budget=ResourceBudget(memory_bytes=1))
    with pytest.raises(ValueError, match="cpu_tokens"):
        RuntimeHost(cpu_tokens=1, budget=ResourceBudget(memory_bytes=1))
    with pytest.raises(TypeError, match="snapshot_provider"):
        RuntimeHost(snapshot_provider="not-callable")

    host = RuntimeHost(memory_budget_bytes=64)
    with pytest.raises(TypeError, match="expects"):
        host.run(object())  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="must provide"):
        host.run(_request("no-callback", output_root=tmp_path))
    with pytest.raises(TypeError, match="expects"):
        host.get_or_compile_plan(object())  # type: ignore[arg-type]

    compiled = _request("compiled", output_root=tmp_path, compiled_plan={"v": 1})
    assert host.get_or_compile_plan(compiled) == {"v": 1}
    generated = _request("generated", output_root=tmp_path, parameters={"threshold": 0.2})
    assert host.get_or_compile_plan(generated, factory=lambda: {"v": 2}) == {"v": 2}
    assert host.get_or_compile_plan(generated, factory=lambda: pytest.fail("cache miss")) == {"v": 2}

    descriptor_request = _request("descriptor", output_root=tmp_path)
    descriptor_request = RuntimeRequest(
        **{
            name: getattr(descriptor_request, name)
            for name in descriptor_request.__dataclass_fields__
            if name != "descriptor"
        },
        descriptor=type("Descriptor", (), {"plan": {"v": 3}})(),
    )
    assert host.run(descriptor_request, runner=lambda resources: resources.compiled_plan) == {"v": 3}
    host.close()
    with pytest.raises(RuntimeHostClosedError):
        host.run(compiled, runner=lambda _resources: None)


def test_runtime_host_provider_and_failed_cleanup_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    provider_calls: list[str] = []

    def provider(request: RuntimeRequest) -> _Lease:
        provider_calls.append(request.run_id)
        return _Lease("provider")

    host = RuntimeHost(memory_budget_bytes=64, snapshot_provider=provider)
    request = _request(
        "provider", output_root=tmp_path, resource_request=ResourceRequest(memory_bytes=8, cache_bytes=8)
    )
    assert host.run(request, runner=lambda resources: resources.snapshot) == "panel:provider"
    assert provider_calls == ["provider"]
    assert host.stats()["budget"]["resident_memory_bytes"] == 8

    class _BadLease(_Lease):
        def close(self) -> None:
            self.close_calls += 1
            raise RuntimeError("close failed")

    bad = _BadLease("bad")
    reset_calls: list[object] = []
    monkeypatch.setattr("runtime_lifecycle.reset.reset_runtime_state", lambda **kwargs: reset_calls.append(kwargs))
    failed = _request(
        "failed-cleanup", snapshot="bad-panel", output_root=tmp_path, snapshot_lease=bad, runtime_state_owner=object()
    )
    with pytest.raises(RuntimeError, match="boom"):
        host.run(failed, runner=lambda _resources: (_ for _ in ()).throw(RuntimeError("boom")))
    assert bad.close_calls == 1
    assert reset_calls
    host.close()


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
    with pytest.raises(TypeError, match="runner"):
        RuntimeRequest(runner="bad", **base)  # type: ignore[arg-type]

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
