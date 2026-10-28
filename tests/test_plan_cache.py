from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.engine_batch_cache import _cache_payload, build_node_cache_identity
from backtest.engine_batch_support import execute_panel_plan
from core.caching.plan_cache import ExecutionCache, NodeCacheKey
from core.panel_contracts import FeatureBatch, SignalBatch
from core.panel_native import ColumnStore, PricePanel
from core.panel_storage import frame_memory_bytes
from strategies.base import BaseStrategy
from strategies.protocol import FeatureGraph, StrategyPlan

pytestmark = pytest.mark.unit


class _StageCacheStrategy(BaseStrategy):
    signal_calls = 0
    threshold = 0

    def compute_features(self, panel):
        return FeatureBatch(columns={"feature": panel.column("close") * 2.0})

    def compute_signals(self, panel):
        self.signal_calls += 1
        feature = panel.column("feature")
        return SignalBatch(buy_raw=feature > self.threshold, sell_raw=feature < 0, columns={"score": feature + 1.0})


@pytest.mark.parametrize(
    "threads,graph_enabled", [(1, False), (4, False), (1, True), (4, True), (-1, True), ("auto", True), ("4", True)]
)
def test_node_reuse_preserves_features_and_recomputes_signals(monkeypatch, threads, graph_enabled) -> None:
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
        contract_hash="fixture-contract",
        strategy=strategy,
        execution_mode="panel",
        legacy_stock_parallel_safe=True,
        feature_graph=graph,
    )
    plan = replace(plan, shared_plan=replace(plan.shared_plan, source_sha256="fixture-source"))
    descriptor = SimpleNamespace(plan=plan, strategy=strategy, advanced=SimpleNamespace(cross_section_specs=()))
    spec = SimpleNamespace(feature_scope="stock")
    cfg = SimpleNamespace(
        performance=SimpleNamespace(kernel_threads=threads, parallel_partition_threshold=0, parallel_partition_max=4)
    )
    monkeypatch.setattr("os.cpu_count", lambda: 4)
    monkeypatch.setattr(
        "backtest.engine_batch_parallel_common._memory_safe_kernel_threads",
        lambda _rows, requested, **_kw: (requested, None),
    )
    cache = ExecutionCache()
    key = _node_key()
    identity = {name: getattr(key, name) for name in ("snapshot_identity", "row_space_identity", "window")}
    store, buy, sell, feature_names = execute_panel_plan(
        panel=panel,
        panel_memory_bytes=frame_memory_bytes(frame),
        descriptor=descriptor,
        strategy=strategy,
        spec=spec,
        cfg=cfg,
        profile_timing=False,
        timings={},
        execution_cache=cache,
        node_cache_identity=identity,
    )
    assert feature_names == ("feature",)
    first_calls = strategy.signal_calls
    first_hits = cache.stats()["node_hits"]
    strategy.threshold = 10000
    second, second_buy, second_sell, second_names = execute_panel_plan(
        panel=panel,
        panel_memory_bytes=frame_memory_bytes(frame),
        descriptor=descriptor,
        strategy=strategy,
        spec=spec,
        cfg=cfg,
        profile_timing=False,
        timings={},
        execution_cache=cache,
        node_cache_identity=identity,
    )
    assert strategy.signal_calls > first_calls
    assert buy.all() and not second_buy.any()
    assert second_names == feature_names
    np.testing.assert_array_equal(second_sell, sell)
    for name in store.names:
        np.testing.assert_array_equal(second.column(name), store.column(name))
    if graph_enabled:
        assert cache.stats()["node_hits"] > first_hits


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
    def get_or_compute_node(self, *_args, **_kwargs):
        raise AssertionError("identity resolution must not execute a node")


def test_build_node_cache_identity_fails_closed_before_panel_access(monkeypatch) -> None:
    base_args = {"panel": None, "start_date": "20240101", "end_date": "20240131"}

    assert build_node_cache_identity(SimpleNamespace(execution_cache=None), **base_args) is None
    assert build_node_cache_identity(SimpleNamespace(execution_cache=object()), **base_args) is None

    cache = _CacheInterface()
    ctx = SimpleNamespace(execution_cache=cache, cfg=SimpleNamespace())
    monkeypatch.setattr(
        "core.panel_identity.panel_data_identity",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("identity unavailable")),
    )
    assert build_node_cache_identity(ctx, **base_args) is None

    monkeypatch.setattr(
        "core.panel_identity.panel_data_identity",
        lambda *_args, **_kwargs: {"manifest_consistent": False, "immutable_snapshot": True},
    )
    assert build_node_cache_identity(ctx, **base_args) is None

    monkeypatch.setattr(
        "core.panel_identity.panel_data_identity",
        lambda *_args, **_kwargs: {"manifest_consistent": True, "immutable_snapshot": True},
    )
    base_args["panel"] = PricePanel.from_frame(
        pd.DataFrame({"stock_code": ["A"], "trade_date": pd.to_datetime(["2024-01-02"]), "close": [1.0]})
    )
    assert build_node_cache_identity(ctx, **base_args) is None


def _node_key(seed: str = "a", **changes: object) -> NodeCacheKey:
    digest = seed * 64
    payload: dict[str, object] = {
        "strategy_identity": {
            "owner": "fixture.strategy",
            "source_sha256": "source",
            "contract_hash": "contract",
            "plan_hash": "plan",
        },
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
    cache = ExecutionCache(max_node_entries=1)
    first = _node_key("a")
    second = _node_key("b")
    values = np.arange(3.0)

    cache.get_or_compute_node(first, lambda: {"score": values})
    values[0] = 99.0
    stored = cache.get_node(first)

    assert stored is not None
    assert stored["score"].tolist() == [0.0, 1.0, 2.0]
    assert stored["score"].flags.writeable is False
    with pytest.raises(ValueError):
        stored["score"][0] = 7.0

    cache.get_or_compute_node(second, lambda: {"score": np.ones(3)})
    assert cache.get_node(first) is None
    assert cache.stats()["node_entries"] == 1


def test_column_store_preserves_feature_signal_order_and_readonly_masks() -> None:
    panel = PricePanel.from_frame(
        pd.DataFrame(
            {"stock_code": ["A", "A"], "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]), "close": [1.0, 2.0]}
        )
    )
    store = ColumnStore(panel)
    store.register_features(FeatureBatch(columns={"feature": np.array([1.0, 2.0])}))
    source = np.array([True, False])
    buy, sell = store.register_signals(
        SignalBatch(columns={"score": np.array([0.2, 0.1])}, buy_raw=source, sell_raw=np.array([False, True]))
    )
    source.setflags(write=True)
    source[:] = False
    assert store.names == ("feature", "score")
    assert buy.dtype == np.dtype(bool)
    assert buy.tolist() == [True, False]
    assert sell.tolist() == [False, True]
    assert not buy.flags.writeable and not sell.flags.writeable
