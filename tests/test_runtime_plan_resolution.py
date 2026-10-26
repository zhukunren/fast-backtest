from __future__ import annotations

import threading
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

import pytest

from app.runtime_host import RuntimeHost, RuntimeHostBusyError, RuntimeHostClosedError
from app.runtime_request import ResourceRequest, RuntimeRequest
from core.caching.plan_cache import ExecutionCache
from tests_support.cache_fixtures import make_node_key


def _thread_call(callback: Callable[[], object]) -> Future[object]:
    future: Future[object] = Future()

    def invoke() -> None:
        try:
            future.set_result(callback())
        except BaseException as exc:
            future.set_exception(exc)

    threading.Thread(target=invoke, daemon=True).start()
    return future


def test_closed_host_rejects_plan_lookup_before_calling_factory(tmp_path: Path) -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    host.close()
    request = RuntimeRequest(output_root=tmp_path)
    with pytest.raises(RuntimeHostClosedError):
        host.get_or_compile_plan(request, factory=lambda: pytest.fail("closed host invoked a factory"))
    assert host.plan_cache.stats()["entries"] == 0


def test_factory_closing_its_host_cannot_repopulate_plan_cache(tmp_path: Path) -> None:
    host = RuntimeHost(memory_budget_bytes=64)

    def compile_plan() -> object:
        host.close()
        return object()

    try:
        with pytest.raises(RuntimeHostClosedError):
            host.get_or_compile_plan(RuntimeRequest(output_root=tmp_path), factory=compile_plan)
        assert host.plan_cache.stats()["entries"] == 0
    finally:
        host.close()


def test_concurrent_plan_queries_compile_once(tmp_path: Path) -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    request = RuntimeRequest(output_root=tmp_path)
    started = threading.Barrier(4)
    first_compile = threading.Event()
    release_compile = threading.Event()
    calls: list[object] = []

    def compile_plan() -> object:
        plan = object()
        calls.append(plan)
        first_compile.set()
        assert release_compile.wait(3)
        return plan

    def query() -> object:
        started.wait(timeout=3)
        return host.get_or_compile_plan(request, factory=compile_plan)

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(query) for _ in range(4)]
            try:
                assert first_compile.wait(3)
                # Give all released callers the opportunity to enter the resolver.
                assert not futures[0].done()
            finally:
                release_compile.set()
            plans = [future.result(timeout=3) for future in futures]
        assert len(calls) == 1
        assert all(plan is calls[0] for plan in plans)
    finally:
        host.close()


def test_concurrent_close_releases_each_lease_once(tmp_path: Path) -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    closing_lease = threading.Event()
    release_lease = threading.Event()
    closes: list[str] = []

    def close_lease() -> None:
        closes.append("closed")
        closing_lease.set()
        assert release_lease.wait(3)

    request = RuntimeRequest(output_root=tmp_path, snapshot_lease=SimpleNamespace(close=close_lease))
    host.run(request, runner=lambda: None)
    try:
        first = _thread_call(host.close)
        assert closing_lease.wait(3)
        second = _thread_call(host.close)
        try:
            second.result(timeout=3)
        finally:
            release_lease.set()
        first.result(timeout=3)
        assert closes == ["closed"]
        assert host.stats()["snapshot_leases"] == 0
        assert host.stats()["budget"]["used_memory_bytes"] == 0
    finally:
        release_lease.set()
        host.close()


def test_host_close_clears_each_cache_and_lease_once_after_a_lease_failure(tmp_path: Path) -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    calls: list[str] = []
    original_execution_clear = host.execution_cache.clear
    original_plan_clear = host.plan_cache.clear

    def clear_execution() -> None:
        calls.append("execution_cache")
        original_execution_clear()

    def clear_plans() -> None:
        calls.append("plan_cache")
        original_plan_clear()

    def fail_lease() -> None:
        calls.append("bad_lease")
        raise RuntimeError("lease close failed")

    host.execution_cache.clear = clear_execution
    host.plan_cache.clear = clear_plans
    for name, close in (("first", lambda: calls.append("good_lease")), ("second", fail_lease)):
        request = RuntimeRequest(
            output_root=tmp_path, snapshot_lease_identity=name, snapshot_lease=SimpleNamespace(close=close)
        )
        host.run(request, runner=lambda: None)
    host.close()
    assert calls == ["execution_cache", "plan_cache", "good_lease", "bad_lease"]
    assert host.stats()["snapshot_leases"] == 0
    assert host.stats()["budget"]["used_memory_bytes"] == 0


def test_cache_clear_failure_keeps_accounting_and_releases_other_resources(tmp_path: Path, monkeypatch) -> None:
    cache = ExecutionCache()
    host = RuntimeHost(execution_cache=cache, memory_budget_bytes=4096)
    closes: list[str] = []
    host.plan_cache.put("plan", object())
    request = RuntimeRequest(
        output_root=tmp_path,
        snapshot_lease=SimpleNamespace(close=lambda: closes.append("lease")),
        resource_request=ResourceRequest(memory_bytes=64),
    )
    host.run(request, runner=lambda: None)
    cache.get_or_compute_node(make_node_key("retained"), lambda: {})
    retained = cache.stats()["memory_bytes"]
    assert retained > 0
    original_clear = cache.clear

    def fail_clear() -> None:
        raise RuntimeError("cache clear failed")

    monkeypatch.setattr(cache, "clear", fail_clear)
    try:
        host.close()
        assert closes == ["lease"]
        assert host.plan_cache.stats()["entries"] == 0
        assert host.stats()["snapshot_leases"] == 0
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


def test_runner_can_query_a_plan_without_starting_a_nested_run(tmp_path: Path) -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    plan = object()
    request = RuntimeRequest(output_root=tmp_path, compiled_plan=plan)
    try:
        result = _thread_call(
            lambda: host.run(request, runner=lambda resources: resources.host.get_or_compile_plan(request))
        )
        assert result.result(timeout=3) is plan
        assert host.stats()["completed"] == 1
    finally:
        host.close()


def test_nested_run_fails_without_replacing_the_outer_account_state(tmp_path: Path) -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    outer = RuntimeRequest(run_id="outer", output_root=tmp_path)
    inner = replace(outer, run_id="inner")

    def run_outer(resources) -> str:
        with pytest.raises(RuntimeHostBusyError, match="nested"):
            host.run(inner, runner=lambda: pytest.fail("nested account was executed"))
        assert host.stats()["active_run_id"] == resources.request.run_id == "outer"
        return "outer-completed"

    try:
        result = _thread_call(lambda: host.run(outer, runner=run_outer))
        assert result.result(timeout=3) == "outer-completed"
        assert host.stats()["runs"] == host.stats()["completed"] == 1
        assert host.stats()["budget"]["used_memory_bytes"] == 0
    finally:
        host.close()


def test_session_bound_plan_never_reuses_a_closed_sandbox_callback():
    host = RuntimeHost()
    closed = {"value": False}

    def old_callback():
        if closed["value"]:
            raise RuntimeError("sandbox closed")
        return 1

    old_plan = SimpleNamespace(shared_plan=SimpleNamespace(transition={}), callback=old_callback)
    host.plan_cache.put("candidate", old_plan)
    untouched = object()
    host.plan_cache.put("other", untouched)
    closed["value"] = True
    fresh_plan = SimpleNamespace(
        shared_plan=SimpleNamespace(transition={"sandbox_session_bound": True}), callback=lambda: 2
    )
    request = SimpleNamespace(descriptor=SimpleNamespace(plan=fresh_plan), plan_identity="candidate")
    assert host._resolve_plan(request).callback() == 2
    assert host.plan_cache.get("other") is untouched
    host.close()


@pytest.mark.parametrize("entrypoint", ["lookup", "run"])
@pytest.mark.parametrize("cached", [False, True])
def test_public_plan_entrypoints_bypass_cache_for_session_bound_plans(
    tmp_path: Path, entrypoint: str, cached: bool
) -> None:
    fresh_plan = SimpleNamespace(shared_plan=SimpleNamespace(transition={"sandbox_session_bound": True}))
    request = RuntimeRequest(
        descriptor=SimpleNamespace(plan=fresh_plan),
        compiled_plan=object(),
        plan_factory=lambda: pytest.fail("session-bound plan must use its live descriptor"),
        output_root=tmp_path,
    )
    host = RuntimeHost(memory_budget_bytes=64)
    stale_plan = object()
    if cached:
        host.plan_cache.put(request.plan_identity, stale_plan)
    try:
        if entrypoint == "lookup":
            actual = host.get_or_compile_plan(request, factory=lambda: pytest.fail("must not compile a bound plan"))
        else:
            actual = host.run(request, runner=lambda resources: resources.compiled_plan)
        assert actual is fresh_plan
        assert host.plan_cache.get(request.plan_identity) is (stale_plan if cached else None)
    finally:
        host.close()


@pytest.mark.parametrize("source", ["compiled", "factory", "descriptor", "override_zero", "override_one"])
def test_plan_lookup_and_execution_reuse_the_same_plan(tmp_path: Path, source: str) -> None:
    plan = object()
    calls: list[str] = []

    def compile_plan(request: RuntimeRequest) -> object:
        calls.append(request.run_id)
        return plan

    request = RuntimeRequest(output_root=tmp_path)
    factory = None
    if source == "compiled":
        request = replace(request, compiled_plan=plan, plan_factory=lambda: pytest.fail("compiled plan was ignored"))
    elif source == "factory":
        request = replace(request, plan_factory=compile_plan)
    elif source == "descriptor":
        request = replace(request, descriptor=SimpleNamespace(plan=plan))
    else:
        request = replace(request, compiled_plan=object(), plan_factory=lambda: pytest.fail("override was ignored"))
        factory = (lambda: compile_plan(request)) if source == "override_zero" else compile_plan

    host = RuntimeHost(memory_budget_bytes=64)
    try:
        assert host.get_or_compile_plan(request, factory=factory) is plan
        assert host.plan_cache.get(request.plan_identity) is plan
        assert host.run(request, runner=lambda resources: resources.compiled_plan) is plan
        assert calls == ([request.run_id] if source in {"factory", "override_zero", "override_one"} else [])
    finally:
        host.close()


@pytest.mark.parametrize("entrypoint", ["lookup", "run"])
@pytest.mark.parametrize("raises", [False, True])
def test_plan_factory_failure_is_not_retried_or_replaced_by_descriptor(
    tmp_path: Path, entrypoint: str, raises: bool
) -> None:
    calls: list[str] = []

    def fail_compilation(request: RuntimeRequest) -> None:
        calls.append(request.run_id)
        if raises:
            raise TypeError("invalid plan")

    request = RuntimeRequest(
        output_root=tmp_path, descriptor=SimpleNamespace(plan=object()), plan_factory=fail_compilation
    )
    host = RuntimeHost(memory_budget_bytes=64)
    try:

        def resolve():
            if entrypoint == "lookup":
                return host.get_or_compile_plan(request)
            return host.run(request, runner=lambda resources: resources.compiled_plan)

        if raises:
            with pytest.raises(TypeError, match="invalid plan"):
                resolve()
        else:
            assert resolve() is None
        assert calls == [request.run_id]
        assert host.plan_cache.get(request.plan_identity) is None
    finally:
        host.close()
