from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import numpy as np
import pytest

from app.runtime_host import ResourceBudgetError, RuntimeHost
from app.runtime_request import ResourceRequest, RuntimeRequest
from app.runtime_resources import ResourceBudget, RuntimeHostError
from core.caching.plan_cache import ExecutionCache, NodeCacheKey


def test_resource_expansion_counts_resident_memory_without_double_counting() -> None:
    budget = ResourceBudget(memory_bytes=100, cpu_tokens=2)
    reservation = budget.reserve(ResourceRequest(memory_bytes=40, cpu_tokens=1), run_id="resident-expansion")
    hold = reservation.promote(key="snapshot", memory_bytes=30)
    assert hold is not None
    before = budget.snapshot()

    with pytest.raises(ResourceBudgetError, match="available_memory=60"):
        reservation.expand(memory_bytes=61, cpu_tokens=1)
    assert budget.snapshot() == before
    assert reservation.memory_bytes == 10
    assert reservation.cpu_tokens == 1

    reservation.expand(memory_bytes=60, cpu_tokens=1)
    full = budget.snapshot()
    assert full.active_memory_bytes == 70
    assert full.resident_memory_bytes == 30
    assert full.used_memory_bytes == 100
    assert full.available_memory_bytes == 0
    assert full.active_cpu_tokens == 2

    reservation.release()
    assert budget.snapshot().active_memory_bytes == 0
    assert budget.snapshot().resident_memory_bytes == 30
    assert budget.snapshot().active_cpu_tokens == 0
    hold.release()
    assert budget.snapshot().used_memory_bytes == 0


def _cache_key(operation: str) -> NodeCacheKey:
    return NodeCacheKey(
        snapshot_identity={
            name: "fixture"
            for name in (
                "dataset_id",
                "content_sha256",
                "manifest_sha256",
                "semantic_fingerprint",
                "source_config_hash",
                "pit_identity",
                "sidecar_hash",
                "row_space_hash",
            )
        },
        row_space_identity="fixture",
        window={"start": "2025-01-01"},
        operation_id=operation,
        operation_version="1",
        parameter_digest="fixture",
        source_closure_sha256="fixture",
        upstream_key_digests=(),
        numeric_semantics={"dtype": "float64"},
        output_schema={"value": "float64"},
    )


def _put_cache_value(cache, kind, key, count):
    values = np.arange(count, dtype=float)
    if kind == "feature":
        cache.put_features(key, {"value": values}, row_count=count)
    elif kind == "signal":
        cache.put_signal(
            key,
            feature_names=("value",),
            signal_names=(),
            columns={"value": values},
            buy_raw=values > 0,
            sell_raw=values < 0,
            row_count=count,
        )
    else:
        cache.get_or_compute_node(key, lambda: values)


def test_unused_cache_estimates_do_not_accumulate_across_requests():
    host = RuntimeHost(memory_budget_bytes=10, cpu_tokens=1)
    try:
        for variant in range(5):
            request = RuntimeRequest(
                run_id=f"empty-{variant}",
                parameters={"variant": variant},
                resource_request=ResourceRequest(cache_bytes=6),
            )
            host.run(request, runner=lambda resources: resources.execution_cache.clear())
            assert host.budget.stats()["used_memory_bytes"] == 0
            assert host.stats()["cache_holds"] == 0
    finally:
        host.close()


@pytest.mark.parametrize("kind", ["feature", "signal", "node"])
def test_resident_cache_budget_follows_replacement_eviction_and_clear(kind):
    cache = ExecutionCache(max_feature_entries=1, max_signal_entries=1, max_node_entries=1)
    host = RuntimeHost(execution_cache=cache, memory_budget_bytes=16_384, cpu_tokens=1)
    request = RuntimeRequest(run_id="cache-first", resource_request=ResourceRequest(cache_bytes=8_192))
    try:
        host.run(request, runner=lambda resources: _put_cache_value(cache, kind, _cache_key("first"), 256))
        first_bytes = cache.stats()["memory_bytes"]
        assert first_bytes > 0
        assert host.budget.stats()["resident_memory_bytes"] == first_bytes
        assert host.budget.stats()["active_memory_bytes"] == 0
        changed = replace(request, run_id="cache-second", parameters={"variant": "second"})
        host.run(changed, runner=lambda resources: _put_cache_value(cache, kind, _cache_key("second"), 8))
        assert 0 < cache.stats()["memory_bytes"] < first_bytes
        assert host.budget.stats()["resident_memory_bytes"] == cache.stats()["memory_bytes"]
        assert host.stats()["cache_holds"] == 1
        if kind == "node":
            cache.invalidate_nodes(_cache_key("second"))
        else:
            cache.clear()
        assert host.budget.stats()["used_memory_bytes"] == 0
        assert host.stats()["cache_holds"] == 0
    finally:
        host.close()


@pytest.mark.parametrize("kind", ["feature", "signal", "node"])
def test_cache_budget_rejection_preserves_previously_accounted_entries(kind):
    cache = ExecutionCache(max_feature_entries=1, max_signal_entries=1, max_node_entries=1)
    host = RuntimeHost(execution_cache=cache, memory_budget_bytes=2_048, cpu_tokens=1)
    first_key = _cache_key("first")
    try:
        _put_cache_value(cache, kind, first_key, 8)
        retained = cache.stats()["memory_bytes"]
        with pytest.raises(ResourceBudgetError, match="retain execution cache"):
            _put_cache_value(cache, kind, _cache_key("too-large"), 4_096)
        assert cache.stats()["memory_bytes"] == retained
        assert host.budget.stats()["resident_memory_bytes"] == retained
        assert cache.stats()["node_inflight"] == 0
        if kind == "node":
            np.testing.assert_array_equal(cache.get_node(first_key), np.arange(8, dtype=float))
        elif kind == "feature":
            assert cache.get_features(first_key) is not None
        else:
            assert cache.get_signal(first_key) is not None
    finally:
        host.close()
    assert host.budget.stats()["used_memory_bytes"] == 0


def test_cache_promotion_preserves_input_and_scratch_reservations():
    host = RuntimeHost(memory_budget_bytes=4_096, cpu_tokens=1)
    request = RuntimeRequest(
        run_id="reserved-cache",
        resource_request=ResourceRequest(memory_bytes=128, scratch_bytes=256, cache_bytes=2_048),
    )

    def run(resources):
        _put_cache_value(resources.execution_cache, "feature", _cache_key("first"), 8)
        retained = resources.execution_cache.stats()["memory_bytes"]
        assert resources.reservation.memory_bytes == 128 + 256 + 2_048 - retained
        assert resources.host.budget.stats()["used_memory_bytes"] == 128 + 256 + 2_048

    try:
        host.run(request, runner=run)
        assert host.budget.stats()["resident_memory_bytes"] == 128 + host.execution_cache.stats()["memory_bytes"]
        host.execution_cache.clear()
        assert host.budget.stats()["resident_memory_bytes"] == 128
    finally:
        host.close()


def test_failed_run_keeps_retained_cache_accounted_and_releases_active_budget():
    host = RuntimeHost(memory_budget_bytes=4_096, cpu_tokens=1)
    request = RuntimeRequest(run_id="failed-cache", resource_request=ResourceRequest(cache_bytes=2_048))

    def fail(resources):
        _put_cache_value(resources.execution_cache, "feature", _cache_key("failed"), 8)
        raise ValueError("account execution failed")

    try:
        with pytest.raises(ValueError, match="account execution failed"):
            host.run(request, runner=fail)
        assert host.budget.stats()["active_memory_bytes"] == 0
        assert host.budget.stats()["resident_memory_bytes"] == host.execution_cache.stats()["memory_bytes"]
        host.execution_cache.clear()
        assert host.budget.stats()["used_memory_bytes"] == 0
    finally:
        host.close()


def test_cache_budget_rejection_wakes_inflight_waiters():
    host = RuntimeHost(memory_budget_bytes=128, cpu_tokens=1)
    cache = host.execution_cache
    started = threading.Event()
    release = threading.Event()
    key = _cache_key("shared-failure")

    def factory():
        started.set()
        assert release.wait(timeout=5)
        return np.arange(1_024, dtype=float)

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(cache.get_or_compute_node, key, factory)
            assert started.wait(timeout=5)
            second = pool.submit(cache.get_or_compute_node, key, factory)
            try:
                deadline = time.monotonic() + 5
                while cache.stats()["node_waits"] == 0 and time.monotonic() < deadline:
                    time.sleep(0.001)
                assert cache.stats()["node_waits"] == 1
            finally:
                release.set()
            for future in (first, second):
                with pytest.raises(ResourceBudgetError, match="retain execution cache"):
                    future.result(timeout=5)
        assert cache.stats()["node_inflight"] == 0
        assert cache.stats()["node_entries"] == 0
        assert host.budget.stats()["used_memory_bytes"] == 0
    finally:
        release.set()
        host.close()


def test_resident_resize_rejects_invalid_handles_without_changing_budget():
    budget = ResourceBudget(memory_bytes=100, cpu_tokens=1)
    other = ResourceBudget(memory_bytes=100, cpu_tokens=1)
    reservation = other.reserve(ResourceRequest(memory_bytes=20), run_id="foreign")
    hold = reservation.promote(key="foreign", memory_bytes=10)
    try:
        with pytest.raises(RuntimeHostError, match="hold is not active"):
            budget.resize_resident(hold, key="cache", memory_bytes=10)
        with pytest.raises(RuntimeHostError, match="reservation is not active"):
            budget.resize_resident(None, key="cache", memory_bytes=10, reservation=reservation)
        with pytest.raises(ValueError, match="non-negative"):
            budget.resize_resident(None, key="cache", memory_bytes=-1)
        hold.release()
        with pytest.raises(RuntimeHostError, match="hold is not active"):
            other.resize_resident(hold, key="cache", memory_bytes=10)
        reservation.release()
        with pytest.raises(RuntimeHostError, match="reservation is not active"):
            other.resize_resident(None, key="cache", memory_bytes=10, reservation=reservation)
        assert budget.stats()["used_memory_bytes"] == other.stats()["used_memory_bytes"] == 0
    finally:
        hold.release()
        reservation.release()
