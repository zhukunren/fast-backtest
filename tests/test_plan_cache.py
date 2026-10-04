from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.engine_batch_cache import (
    ExecutionCacheContext,
    _cache_payload,
    build_execution_cache_context,
    publish_execution_cache,
    restore_cached_batch,
)
from backtest.engine_batch_support import execute_panel_plan
from core.caching.plan_cache import (
    ExecutionCache,
    FeatureCacheKey,
    NodeCacheKey,
    PanelSnapshotKey,
    SignalCacheKey,
    parameter_digest,
)
from core.panel_contracts import FeatureBatch, SignalBatch
from core.panel_native import PricePanel
from strategies.base import BaseStrategy
from strategies.protocol import FeatureGraph, StrategyPlan

pytestmark = pytest.mark.unit


class _StageCacheStrategy(BaseStrategy):
    def compute_features(self, panel):
        return FeatureBatch(columns={"feature": panel.column("close") * 2.0})

    def compute_signals(self, panel):
        feature = panel.column("feature")
        return SignalBatch(buy_raw=feature > 0, sell_raw=feature < 0, columns={"score": feature + 1.0})


@pytest.mark.parametrize(
    "threads,graph_enabled", [(1, False), (4, False), (1, True), (4, True), (-1, True), ("auto", True), ("4", True)]
)
def test_feature_cache_rebuilds_signals_after_a_signal_key_miss(monkeypatch, threads, graph_enabled) -> None:
    frame = pd.DataFrame(
        {
            "stock_code": ["000001.SZ"] * 3 + ["000002.SZ"] * 3,
            "trade_date": list(pd.bdate_range("2024-01-02", periods=3)) * 2,
            "close": [10.0, 11.0, 12.0, 20.0, 21.0, 22.0],
        }
    )
    panel = PricePanel.from_frame(frame)
    strategy = _StageCacheStrategy()
    graph = None
    if graph_enabled:
        graph = FeatureGraph()
        graph.add(
            node_id="feature",
            outputs=("feature",),
            inputs=("close",),
            kernel=strategy.compute_features,
            scope="stock",
            parallel_safe=True,
            backend="numpy",
            source_hash="stage-cache-test",
        )
    plan = StrategyPlan.compile(
        module_path="tests.stage_cache",
        strategy=strategy,
        execution_mode="panel",
        legacy_stock_parallel_safe=True,
        feature_graph=graph,
    )
    descriptor = SimpleNamespace(plan=plan, strategy=strategy, advanced=SimpleNamespace(cross_section_transforms=()))
    spec = SimpleNamespace(use_market_features=False, feature_scope="stock")
    cfg = SimpleNamespace(
        performance=SimpleNamespace(kernel_threads=threads, parallel_partition_threshold=0, parallel_partition_max=4)
    )
    monkeypatch.setattr("os.cpu_count", lambda: 4)
    monkeypatch.setattr(
        "backtest.engine_batch_parallel_common._memory_safe_kernel_threads",
        lambda _rows, requested, **_kw: (requested, None),
    )
    store, buy, sell, feature_names = execute_panel_plan(
        panel=panel,
        panel_frame=frame,
        descriptor=descriptor,
        strategy=strategy,
        spec=spec,
        cfg=cfg,
        profile_timing=False,
        timings={},
    )
    assert feature_names == ("feature",)
    feature_key, signal_key = _keys()
    cache = ExecutionCache()
    context = ExecutionCacheContext(cache, feature_key, signal_key)
    publish_execution_cache(
        context, panel=panel, column_store=store, feature_names=feature_names, buy_raw=buy, sell_raw=sell
    )
    changed_signal_key = SignalCacheKey(signal_key.snapshot, feature_key.digest, "plan-a", "new-execution-policy")
    restored = restore_cached_batch(
        ExecutionCacheContext(cache, feature_key, changed_signal_key),
        panel=panel,
        descriptor=descriptor,
        strategy=strategy,
        spec=spec,
        profile_timing=False,
        timings={},
        resolved_window=None,
    )
    assert cache.stats()["feature_hits"] == 1
    np.testing.assert_array_equal(restored.buy_raw, buy)
    np.testing.assert_array_equal(restored.sell_raw, sell)
    for name in store.names:
        np.testing.assert_array_equal(restored.column_store.column(name), store.column(name))


@dataclass(frozen=True)
class _CachePayloadDataclass:
    value: int


class _CachePayloadToDict:
    def to_dict(self):
        return {"value": 7}


class _CachePayloadBrokenToDict:
    def to_dict(self):
        raise RuntimeError("not serializable")


def test_cache_payload_serializes_supported_values_deterministically() -> None:
    frame = pd.DataFrame({"b": [2, 3], "a": [1, 4]})
    iterator = iter(("first", "second"))

    payload = _cache_payload(
        {
            "frame": frame,
            "array": np.array([1, 2], dtype=np.int64),
            "scalar": np.float64(1.5),
            "dataclass": _CachePayloadDataclass(3),
            "to_dict": _CachePayloadToDict(),
            "broken": _CachePayloadBrokenToDict(),
            "iterator": iterator,
            "namespace": SimpleNamespace(value=9),
        }
    )

    assert isinstance(payload, dict)
    assert payload["frame"]["__dataframe__"] is True
    assert payload["array"]["dtype"] == "int64"
    assert payload["scalar"] == 1.5
    assert payload["dataclass"] == {"value": 3}
    assert payload["to_dict"] == {"value": 7}
    assert payload["broken"] == {}
    assert payload["iterator"] == ["first", "second"]
    assert payload["namespace"] == {"value": 9}


class _CacheInterface:
    def get_features(self, *_args, **_kwargs):
        return None

    def put_features(self, *_args, **_kwargs):
        return None

    def get_signal(self, *_args, **_kwargs):
        return None

    def put_signal(self, *_args, **_kwargs):
        return None


def test_build_execution_cache_context_fails_closed_before_panel_access(monkeypatch) -> None:
    descriptor = SimpleNamespace(plan=SimpleNamespace(plan_hash=""))
    base_args = {
        "panel": None,
        "start_date": "20240101",
        "end_date": "20240131",
        "descriptor": descriptor,
        "spec": None,
    }

    assert build_execution_cache_context(SimpleNamespace(execution_cache=None), **base_args) is None
    assert build_execution_cache_context(SimpleNamespace(execution_cache=object()), **base_args) is None

    cache = _CacheInterface()
    ctx = SimpleNamespace(execution_cache=cache, cfg=SimpleNamespace())
    monkeypatch.setattr(
        "core.panel_identity.panel_data_identity",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("identity unavailable")),
    )
    assert build_execution_cache_context(ctx, **base_args) is None

    monkeypatch.setattr(
        "core.panel_identity.panel_data_identity",
        lambda *_args, **_kwargs: {"manifest_consistent": False, "immutable_snapshot": True},
    )
    assert build_execution_cache_context(ctx, **base_args) is None

    monkeypatch.setattr(
        "core.panel_identity.panel_data_identity",
        lambda *_args, **_kwargs: {"manifest_consistent": True, "immutable_snapshot": True},
    )
    descriptor.plan = SimpleNamespace(plan_hash="")
    assert build_execution_cache_context(ctx, **base_args) is None


def _snapshot(seed: str = "a") -> PanelSnapshotKey:
    return PanelSnapshotKey(
        dataset_id=f"dataset-{seed}",
        manifest_sha256=f"manifest-{seed}",
        source_config_hash=f"source-{seed}",
        pit_identity=f"pit-{seed}",
        sidecar_hash=f"sidecar-{seed}",
        schema_hash=f"schema-{seed}",
        universe_hash=f"universe-{seed}",
        start_date="20240101",
        end_date="20240131",
    )


def _keys(seed: str = "a") -> tuple[FeatureCacheKey, SignalCacheKey]:
    feature = FeatureCacheKey(
        snapshot=_snapshot(seed), strategy_plan_hash=f"plan-{seed}", parameters_hash=parameter_digest({"window": 20})
    )
    return feature, SignalCacheKey(
        snapshot=_snapshot(seed),
        feature_key_digest=feature.digest,
        strategy_plan_hash=f"plan-{seed}",
        parameters_hash=parameter_digest({"threshold": 0.1}),
    )


def _node_key(seed: str = "a", **changes: object) -> NodeCacheKey:
    digest = seed * 64
    payload: dict[str, object] = {
        "snapshot_identity": {
            "dataset_id": f"dataset-{seed}",
            "content_sha256": digest,
            "manifest_sha256": digest,
            "semantic_fingerprint": digest,
            "source_config_hash": digest,
            "pit_identity": f"pit-{seed}",
            "sidecar_hash": digest,
            "row_space_hash": f"rows-{seed}",
        },
        "row_space_identity": f"row-space-{seed}",
        "window": {"start_date": "20240101", "end_date": "20240131", "warmup": 20},
        "operation_id": "rolling_mean",
        "operation_version": "rolling-v1",
        "parameter_digest": digest,
        "source_closure_sha256": digest,
        "upstream_key_digests": (f"upstream-{seed}",),
        "numeric_semantics": {"dtype": "float64", "null_policy": "propagate"},
        "output_schema": {"node_id": f"node-{seed}", "row_space": "panel-v1"},
    }
    payload.update(changes)
    return NodeCacheKey(**payload)


def test_node_cache_key_is_order_stable_and_recursively_frozen() -> None:
    first = _node_key(
        snapshot_identity={
            "dataset_id": "dataset-a",
            "content_sha256": "a" * 64,
            "manifest_sha256": "a" * 64,
            "semantic_fingerprint": "a" * 64,
            "source_config_hash": "a" * 64,
            "pit_identity": "pit-a",
            "sidecar_hash": "a" * 64,
            "row_space_hash": "rows-a",
        },
        window={"warmup": 20, "end_date": "20240131", "start_date": "20240101"},
    )
    source = {
        "dataset_id": "dataset-a",
        "content_sha256": "a" * 64,
        "manifest_sha256": "a" * 64,
        "semantic_fingerprint": "a" * 64,
        "source_config_hash": "a" * 64,
        "pit_identity": "pit-a",
        "sidecar_hash": "a" * 64,
        "row_space_hash": "rows-a",
    }
    second = _node_key(snapshot_identity=source)
    before = second.digest
    source["content_sha256"] = "changed"
    assert first.digest == second.digest == before
    with pytest.raises(TypeError):
        second.snapshot_identity["content_sha256"] = "changed"  # type: ignore[index]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("row_space_identity", "row-space-b"),
        ("window", {"start_date": "20240102", "end_date": "20240131", "warmup": 20}),
        ("operation_id", "rolling_std"),
        ("operation_version", "rolling-v2"),
        ("parameter_digest", "b" * 64),
        ("source_closure_sha256", "b" * 64),
        ("upstream_key_digests", ("upstream-b",)),
        ("numeric_semantics", {"dtype": "float32", "null_policy": "propagate"}),
        ("output_schema", {"node_id": "node-b", "row_space": "panel-v1"}),
    ],
)
def test_node_cache_key_changes_for_each_identity_field(field: str, value: object) -> None:
    assert _node_key().digest != _node_key(**{field: value}).digest


def test_node_cache_key_rejects_missing_identity_and_undeclared_parameters() -> None:
    snapshot = dict(_node_key().snapshot_identity)
    del snapshot["pit_identity"]
    with pytest.raises(ValueError, match="pit_identity"):
        _node_key(snapshot_identity=snapshot)
    with pytest.raises(ValueError, match="parameter_digest"):
        _node_key(parameter_digest="")
    with pytest.raises(ValueError, match="window"):
        _node_key(window={})


def test_node_cache_runs_different_keys_concurrently() -> None:
    cache = ExecutionCache(max_node_entries=2)
    barrier = threading.Barrier(2)

    def factory(value: float) -> dict[str, np.ndarray]:
        barrier.wait(timeout=5)
        return {"values": np.array([value])}

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(cache.get_or_compute_node, _node_key("a"), lambda: factory(1.0))
        second = pool.submit(cache.get_or_compute_node, _node_key("b"), lambda: factory(2.0))
        assert first.result(timeout=5)["values"].tolist() == [1.0]
        assert second.result(timeout=5)["values"].tolist() == [2.0]


def test_node_cache_failure_wakes_waiters_and_cleans_inflight() -> None:
    cache = ExecutionCache()
    key = _node_key()
    started = threading.Event()
    release = threading.Event()
    calls = 0

    def factory() -> dict[str, np.ndarray]:
        nonlocal calls
        calls += 1
        started.set()
        assert release.wait(timeout=5)
        raise RuntimeError("node failure")

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(cache.get_or_compute_node, key, factory)
        assert started.wait(timeout=5)
        second = pool.submit(cache.get_or_compute_node, key, factory)
        release.set()
        with pytest.raises(RuntimeError, match="node failure"):
            first.result(timeout=5)
        with pytest.raises(RuntimeError, match="node failure"):
            second.result(timeout=5)

    assert calls == 1
    assert cache.stats()["node_inflight"] == 0
    assert cache.stats()["node_entries"] == 0
    assert cache.stats()["node_failures"] == 1


def test_node_cache_reclaims_by_entry_and_byte_limits() -> None:
    cache = ExecutionCache(max_node_entries=1, max_node_bytes=1024 * 1024)
    cache.get_or_compute_node(_node_key("a"), lambda: {"values": np.zeros(8)})
    cache.get_or_compute_node(_node_key("b"), lambda: {"values": np.ones(8)})
    stats = cache.stats()
    assert stats["node_entries"] == 1
    assert stats["node_evictions"] == 1
    assert stats["node_reclaimed_bytes"] > 0

    oversize = ExecutionCache(max_node_bytes=1)
    result = oversize.get_or_compute_node(_node_key(), lambda: {"values": np.zeros(8)})
    assert result["values"].flags.writeable is False
    assert oversize.stats()["node_entries"] == 0
    assert oversize.stats()["node_oversize"] == 1


def test_execution_cache_freezes_feature_arrays_and_enforces_capacity() -> None:
    cache = ExecutionCache(max_feature_entries=1, max_signal_entries=1)
    first, _ = _keys("a")
    second, _ = _keys("b")
    values = np.arange(3.0)

    cache.put_features(first, {"score": values}, row_count=3)
    values[0] = 99.0
    stored = cache.get_features(first)

    assert stored is not None
    assert stored["score"].tolist() == [0.0, 1.0, 2.0]
    assert stored["score"].flags.writeable is False
    with pytest.raises(ValueError):
        stored["score"][0] = 7.0

    cache.put_features(second, {"score": np.ones(3)}, row_count=3)
    assert cache.get_features(first) is None
    assert cache.stats()["feature_entries"] == 1


def test_execution_cache_rebuilds_signal_columns_in_declared_stage_order() -> None:
    cache = ExecutionCache()
    feature, signal = _keys()
    cache.put_signal(
        signal,
        feature_names=("feature",),
        signal_names=("score",),
        columns={"feature": np.array([1.0, 2.0]), "score": np.array([0.2, 0.1])},
        buy_raw=np.array([True, False], dtype=bool),
        sell_raw=np.array([False, True], dtype=bool),
        row_count=2,
    )

    stored = cache.get_signal(signal)
    assert stored is not None
    assert stored.feature_names == ("feature",)
    assert stored.signal_names == ("score",)
    assert tuple(stored.columns) == ("feature", "score")
    assert stored.buy_raw.dtype == np.dtype(bool)
    assert stored.sell_raw.tolist() == [False, True]
    assert stored.buy_raw.flags.writeable is False

    other_feature, other_signal = _keys("other")
    assert other_feature.digest != feature.digest
    assert other_signal.digest != signal.digest
