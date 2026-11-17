from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from core.caching.plan_cache import ExecutionCache
from quant_runtime.features import CustomKernel, FeatureGraph, FeatureNodeSpec, ParamRef
from quant_runtime.planning import FeatureCompiler, NodeCacheKey
from quant_runtime.row_space import RowSpace
from quant_runtime.stores import BaseColumnStore, BaseRef, FeatureRef, FeatureStore

pytestmark = pytest.mark.unit


def _node_cache_identity(tag: str = "a") -> dict[str, object]:
    digest = (tag * 64)[:64]
    return {
        "strategy_identity": {
            "owner": "fixture.strategy",
            "source_sha256": "source",
            "contract_hash": "contract",
            "plan_hash": "plan",
        },
        "snapshot_identity": {
            "dataset_id": f"dataset-{tag}",
            "content_sha256": digest,
            "manifest_sha256": digest,
            "semantic_fingerprint": digest,
            "source_config_hash": digest,
            "pit_identity": f"pit-{tag}",
            "sidecar_hash": digest,
            "row_space_hash": f"rows-{tag}",
        },
        "row_space_identity": f"rows-{tag}",
        "window": {"start_date": "2024-01-01", "end_date": "2024-01-10"},
    }


def _feature_base_store() -> BaseColumnStore:
    frame = pd.DataFrame(
        {
            "stock_code": ["A", "A", "A", "B", "B", "B"],
            "trade_date": pd.to_datetime(
                ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-01", "2024-01-02", "2024-01-03"]
            ),
            "close": [1.0, 2.0, 3.0, 2.0, 4.0, 8.0],
        }
    )
    row_space = RowSpace.from_frame(frame)
    store = BaseColumnStore(row_space)
    store.register(BaseRef("close"), frame["close"].to_numpy())
    return store.seal()


def _parameterized_plan():
    close = BaseRef("close")
    graph = FeatureGraph()
    rolling = graph.add(
        "rolling_mean",
        (close,),
        output_name="rolling",
        node_id="rolling",
        params={"window": ParamRef("window"), "min_periods": ParamRef("window")},
        lookback=2,
        warmup=2,
    )
    threshold = graph.add(
        "greater_than_scalar",
        (rolling,),
        output_name="threshold",
        node_id="threshold",
        params={"threshold": ParamRef("threshold")},
    )
    unrelated = graph.add(
        "add_scalar", (close,), output_name="unrelated", node_id="unrelated", params={"scalar": ParamRef("unrelated")}
    )
    return FeatureCompiler().compile(graph), (rolling, threshold, unrelated)


def _opaque_kernel(values, _row_space):
    return next(iter(values.values()))


def _node_key() -> NodeCacheKey:
    value = "a" * 64
    return NodeCacheKey(
        strategy_identity={
            "owner": "fixture.strategy",
            "source_sha256": "source",
            "contract_hash": "contract",
            "plan_hash": "plan",
        },
        snapshot_identity={
            "dataset_id": "dataset-a",
            "content_sha256": value,
            "manifest_sha256": value,
            "semantic_fingerprint": value,
            "source_config_hash": value,
            "pit_identity": "pit-a",
            "sidecar_hash": value,
            "row_space_hash": value,
        },
        row_space_identity="rows-a",
        window={"lookback": 0, "warmup": 0},
        operation_id="identity",
        operation_version="1",
        parameter_digest=value,
        source_closure_sha256=value,
        upstream_key_digests=(),
        numeric_semantics={"dtype": "float64"},
        output_schema={"node_id": "node-a", "row_space": "panel-v1"},
    )


def test_execution_cache_single_flights_pure_node_and_invalidates_by_digest() -> None:
    cache = ExecutionCache(max_node_entries=2)
    key = _node_key()
    calls = 0

    def factory():
        nonlocal calls
        calls += 1
        time.sleep(0.02)
        return {"values": np.arange(3.0)}

    with ThreadPoolExecutor(max_workers=4) as pool:
        values = list(pool.map(lambda _item: cache.get_or_compute_node(key, factory), range(4)))

    assert calls == 1
    assert all(value["values"].flags.writeable is False for value in values)
    assert cache.stats()["node_entries"] == 1
    assert cache.invalidate_nodes((key.digest,)) == (key.digest,)
    assert cache.get_node(key) is None


def test_execution_cache_rejects_bare_digest_keys() -> None:
    cache = ExecutionCache()
    with pytest.raises(TypeError, match="complete NodeCacheKey contract"):
        cache.get_node(SimpleNamespace(digest="a" * 64))


def test_unfingerprintable_inputs_bypass_cache_and_still_execute_exactly() -> None:
    from core.caching.array_identity import InputFingerprintUnavailable

    class UnavailableFingerprint(ExecutionCache):
        def fingerprint_inputs(self, inputs, row_space):
            raise InputFingerprintUnavailable("object has mutable payload")

    plan, refs = _parameterized_plan()
    base = _feature_base_store()
    parameters = {"window": 2, "threshold": 2.5, "unrelated": 1.0}
    cache = UnavailableFingerprint()
    actual = plan.execute(base, parameters=parameters, node_cache=cache, node_cache_identity=_node_cache_identity())
    expected = plan.execute(base, parameters=parameters)
    for ref in refs:
        np.testing.assert_array_equal(actual.get(ref), expected.get(ref))
    assert cache.stats()["node_entries"] == 0
    assert cache.stats()["node_miss_reasons"]["input_content_unavailable"] >= 1


def test_execution_cache_does_not_publish_a_result_invalidated_in_flight() -> None:
    cache = ExecutionCache(max_node_entries=2)
    key = _node_key()
    first_started = threading.Event()
    release_first = threading.Event()
    second_started = threading.Event()
    calls = 0

    def factory():
        nonlocal calls
        calls += 1
        if calls == 1:
            first_started.set()
            assert release_first.wait(timeout=5)
            return {"values": np.array([1.0])}
        second_started.set()
        return {"values": np.array([2.0])}

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(cache.get_or_compute_node, key, factory)
        assert first_started.wait(timeout=5)
        assert cache.invalidate_nodes(key.digest) == (key.digest,)
        second = pool.submit(cache.get_or_compute_node, key, factory)
        assert second_started.wait(timeout=5)
        release_first.set()
        assert first.result(timeout=5)["values"].tolist() == [1.0]
        assert second.result(timeout=5)["values"].tolist() == [2.0]

    stored = cache.get_node(key)
    assert stored is not None
    assert stored["values"].tolist() == [2.0]


def test_compiled_plan_reuses_real_dependencies_and_keeps_exact_results() -> None:
    plan, refs = _parameterized_plan()
    base = _feature_base_store()
    cache = ExecutionCache(max_node_entries=16)
    identity = _node_cache_identity()
    first_parameters = {"window": 2, "threshold": 2.5, "unrelated": 1.0}

    first = plan.execute(base, parameters=first_parameters, node_cache=cache, node_cache_identity=identity)
    first_stats = cache.stats()
    assert first_stats["node_computations"] == 3
    assert first_stats["node_misses"] == 3

    plan.execute(base, parameters=first_parameters, node_cache=cache, node_cache_identity=identity)
    warm_stats = cache.stats()
    assert warm_stats["node_computations"] == 3
    assert warm_stats["node_hits"] == 3
    assert warm_stats["node_hit_bytes"] > 0

    threshold_edit = plan.execute(
        base,
        parameters={"window": 2, "threshold": 3.5, "unrelated": 1.0},
        node_cache=cache,
        node_cache_identity=identity,
    )
    edit_stats = cache.stats()
    assert edit_stats["node_computations"] == 4
    assert edit_stats["node_hits"] == 5

    window_edit = plan.execute(
        base,
        parameters={"window": 3, "threshold": 3.5, "unrelated": 1.0},
        node_cache=cache,
        node_cache_identity=identity,
    )
    window_stats = cache.stats()
    assert window_stats["node_computations"] == 6
    assert window_stats["node_hits"] == 6

    unrelated_edit = plan.execute(
        base,
        parameters={"window": 3, "threshold": 3.5, "unrelated": 2.0},
        node_cache=cache,
        node_cache_identity=identity,
    )
    final_stats = cache.stats()
    assert final_stats["node_computations"] == 7
    assert final_stats["node_hits"] == 8

    uncached = plan.execute(base, parameters=first_parameters)
    for ref in refs:
        np.testing.assert_allclose(first.get(ref), uncached.get(ref), equal_nan=True)
    for ref in refs:
        np.testing.assert_allclose(
            threshold_edit.get(ref),
            plan.execute(base, parameters={"window": 2, "threshold": 3.5, "unrelated": 1.0}).get(ref),
            equal_nan=True,
        )
    assert window_edit.get(refs[0]).shape == unrelated_edit.get(refs[0]).shape
    assert cache.stats()["node_miss_reasons"]["cache_lookup"] == 7


def test_compiled_plan_changes_input_identity_and_skips_opaque_kernel() -> None:
    plan, refs = _parameterized_plan()
    base = _feature_base_store()
    cache = ExecutionCache(max_node_entries=16)
    plan.execute(
        base,
        parameters={"window": 2, "threshold": 2.5, "unrelated": 1.0},
        node_cache=cache,
        node_cache_identity=_node_cache_identity("a"),
    )
    before = cache.stats()["node_computations"]
    plan.execute(
        base,
        parameters={"window": 2, "threshold": 2.5, "unrelated": 1.0},
        node_cache=cache,
        node_cache_identity=_node_cache_identity("b"),
    )
    assert cache.stats()["node_computations"] == before + 3
    assert refs[0].name == "rolling"

    graph = FeatureGraph()
    close = BaseRef("close")
    opaque = CustomKernel("opaque", _opaque_kernel, (close,), FeatureRef("opaque", node_id="opaque"))
    object.__setattr__(opaque, "source_hash", "")
    output = graph.add("identity", (close,), output_name="opaque", node_id="opaque", custom_kernel=opaque)
    opaque_plan = FeatureCompiler().compile(graph)
    opaque_result = opaque_plan.execute(base, node_cache=cache, node_cache_identity=_node_cache_identity())
    assert opaque_result.get(output).shape == (base.row_space.n_rows,)
    opaque_stats = cache.stats()
    assert opaque_stats["node_miss_reasons"]["opaque_kernel"] == 1
    assert opaque_stats["node_entries"] == 6


@pytest.mark.parametrize(
    ("first_inputs", "second_inputs"),
    [(("close",), ("open",)), (("close", "open"), ("open", "close")), (("close", "feature"), ("feature", "close"))],
    ids=("base_column", "base_order", "mixed_ref_order"),
)
def test_shared_cache_distinguishes_ordered_inputs_across_plans(first_inputs, second_inputs) -> None:
    source = _feature_base_store()
    base = BaseColumnStore(source.row_space)
    close = source.get(BaseRef("close"))
    base.register(BaseRef("close"), close)
    base.register(BaseRef("open"), close + 100.0)
    base.seal()
    cache = ExecutionCache(max_node_entries=16)
    results = []
    for names in (first_inputs, second_inputs):
        graph = FeatureGraph()
        refs = {"close": BaseRef("close"), "open": BaseRef("open")}
        if "feature" in names:
            refs["feature"] = graph.add("identity", (refs["open"],), output_name="feature")
        output = graph.add(
            "identity" if len(names) == 1 else "subtract", tuple(refs[name] for name in names), output_name="score"
        )
        plan = FeatureCompiler().compile(graph)
        expected = plan.execute(base).get(output)
        actual = plan.execute(base, node_cache=cache, node_cache_identity=_node_cache_identity()).get(output)
        np.testing.assert_array_equal(actual, expected)
        results.append(actual)
        computations = cache.stats()["node_computations"]
        repeat = plan.execute(base, node_cache=cache, node_cache_identity=_node_cache_identity()).get(output)
        np.testing.assert_array_equal(repeat, expected)
        assert cache.stats()["node_computations"] == computations
    assert not np.array_equal(*results)


@pytest.mark.parametrize("skip_reason", ("impure_node", "nondeterministic_node", "opaque_kernel"))
def test_uncacheable_ancestors_disable_descendant_cache(skip_reason: str) -> None:
    base = _feature_base_store()
    close = BaseRef("close")
    graph = FeatureGraph()
    changed = graph.add("add_scalar", (close,), output_name="changed", params={"scalar": ParamRef("offset")})
    parent = FeatureRef("parent")
    kernel = None
    if skip_reason == "opaque_kernel":
        kernel = CustomKernel("parent", _opaque_kernel, (changed,), parent)
        object.__setattr__(kernel, "source_hash", "")
    graph.add_node(
        FeatureNodeSpec(
            node_id="parent",
            operation_id="identity",
            inputs=(changed,),
            output=parent,
            pure=skip_reason != "impure_node",
            deterministic=skip_reason != "nondeterministic_node",
            custom_kernel=kernel,
        )
    )
    child = graph.add("add_scalar", (parent,), output_name="child", params={"scalar": 10.0})
    grandchild = graph.add("multiply_scalar", (child,), output_name="grandchild", params={"scalar": 2.0})
    unrelated = graph.add("add_scalar", (close,), output_name="unrelated", params={"scalar": 7.0})
    plan = FeatureCompiler().compile(graph)
    cache = ExecutionCache(max_node_entries=16)
    for offset in (1.0, 100.0, 100.0):
        parameters = {"offset": offset}
        expected = plan.execute(base, parameters=parameters)
        actual = plan.execute(base, parameters=parameters, node_cache=cache, node_cache_identity=_node_cache_identity())
        for ref in (parent, child, grandchild, unrelated):
            np.testing.assert_array_equal(actual.get(ref), expected.get(ref))
    stats = cache.stats()
    assert stats["node_entries"] == 3
    assert stats["node_hits"] == 3
    assert stats["node_miss_reasons"][skip_reason] == 3
    assert stats["node_miss_reasons"]["upstream_key_unavailable"] == 6


def test_shared_cache_preserves_hits_through_feature_aliases() -> None:
    base = _feature_base_store()
    graph = FeatureGraph()
    canonical = graph.add("identity", (BaseRef("close"),), output_name="canonical", node_id="a_canonical")
    alias = graph.add("identity", (BaseRef("close"),), output_name="alias", node_id="z_alias")
    output = graph.add("add_scalar", (alias,), output_name="score", params={"scalar": 10.0})
    plan = FeatureCompiler().compile(graph)
    assert plan.aliases[alias] == canonical
    cache = ExecutionCache(max_node_entries=16)
    for _ in range(2):
        actual = plan.execute(base, node_cache=cache, node_cache_identity=_node_cache_identity())
        np.testing.assert_array_equal(actual.get(output), base.get(BaseRef("close")) + 10.0)
        np.testing.assert_array_equal(actual.get(alias), actual.get(canonical))
    assert cache.stats()["node_computations"] == 2
    assert cache.stats()["node_hits"] == 2


def test_default_cache_reuses_a_feature_graph_without_relaxing_byte_budget() -> None:
    base = _feature_base_store()
    graph = FeatureGraph()
    outputs = [
        graph.add("add_scalar", (BaseRef("close"),), output_name=f"feature_{i}", params={"scalar": float(i)})
        for i in range(5)
    ]
    plan = FeatureCompiler().compile(graph)
    cache = ExecutionCache()
    assert cache.max_node_bytes == 64 * 1024 * 1024
    first = plan.execute(base, node_cache=cache, node_cache_identity=_node_cache_identity())
    second = plan.execute(base, node_cache=cache, node_cache_identity=_node_cache_identity())
    assert cache.stats()["node_computations"] == 5
    assert cache.stats()["node_hits"] == 5
    single_node_budget = cache.stats()["node_bytes"] // len(outputs)
    for ref in outputs:
        np.testing.assert_array_equal(first.get(ref), second.get(ref))
        assert first.get(ref) is second.get(ref)
        assert not second.get(ref).flags.writeable
    cache.clear()
    np.testing.assert_array_equal(second.get(outputs[0]), base.get(BaseRef("close")))

    bounded = ExecutionCache(max_node_bytes=single_node_budget)
    result = plan.execute(base, node_cache=bounded, node_cache_identity=_node_cache_identity())
    assert bounded.stats()["node_entries"] == 1
    assert bounded.stats()["node_bytes"] <= bounded.max_node_bytes
    assert bounded.stats()["node_evictions"] == 4
    for ref in outputs:
        np.testing.assert_array_equal(result.get(ref), first.get(ref))


def test_cached_dtype_conversion_and_author_array_ownership_remain_exact() -> None:
    base = _feature_base_store()
    graph = FeatureGraph()
    ref = graph.add(
        "add_scalar", (BaseRef("close"),), output_name="score", output_dtype="float32", params={"scalar": 0.1}
    )
    plan = FeatureCompiler().compile(graph)
    cache = ExecutionCache()
    expected = plan.execute(base).get(ref)
    for _ in range(2):
        actual = plan.execute(base, node_cache=cache, node_cache_identity=_node_cache_identity()).get(ref)
        np.testing.assert_array_equal(actual, expected)
        assert actual.dtype == np.dtype("float32")
    assert cache.stats()["node_computations"] == 1

    source = np.arange(base.row_space.n_rows, dtype=float)
    source.setflags(write=False)
    store = FeatureStore(base.row_space)
    ref = FeatureRef("author")
    store.register(ref, source)
    source.setflags(write=True)
    source[:] = -1.0
    assert not np.shares_memory(source, store.get(ref))
    np.testing.assert_array_equal(store.get(ref), np.arange(base.row_space.n_rows, dtype=float))

    class PassthroughCache(ExecutionCache):
        def get_or_compute_node(self, key, factory):
            return factory()

    graph = FeatureGraph()
    ref = graph.add("identity", (BaseRef("close"),), output_name="custom_cache")
    plan = FeatureCompiler().compile(graph)
    result = plan.execute(base, node_cache=PassthroughCache(), node_cache_identity=_node_cache_identity())
    np.testing.assert_array_equal(result.get(ref), base.get(BaseRef("close")))
    assert not result.get(ref).flags.writeable
