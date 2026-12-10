"""Pure native graphs share calculation results, never decisions or accounts."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from backtest.engines.decision_program_executor import DecisionProgramExecutor
from backtest.panel_native import PricePanel
from core.caching.array_identity import ArrayFingerprintMemo
from core.caching.source_node_cache import SourceNodeCache
from core.research_identity import stable_hash
from projects.strategy_lab.tests.test_native_generation import probe_frame

from strategy_lab.native_module import NativeModuleProgram

PROJECT = Path(__file__).resolve().parents[1]
ORIGINAL = PROJECT.parents[1] / "research/strategy_lab/workloads/native_1000_star_chinext_3x3/module.py"
OPTIMIZED = PROJECT.parents[1] / "research/strategy_lab/workloads/native_1000_star_chinext_3x3_cached/module.py"


def identity(panel):
    content = stable_hash(
        {
            name: pd.util.hash_pandas_object(pd.Series(values), index=False).tolist()
            for name, values in panel.columns.items()
        }
    )
    return {
        "snapshot_identity": {
            name: content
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
        "row_space_identity": panel.index.identity_hash,
        "window": {"start_date": "2025-01-02", "end_date": "2025-06-30"},
    }


def execute(descriptor, panel, cache=None):
    executor = DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=descriptor.strategy,
        spec=descriptor.spec,
        profile_timing=True,
        timings={},
        execution_cache=cache.bind(descriptor) if cache else None,
        node_cache_identity=identity(panel) if cache else None,
    )
    return executor.execute(panel)


@pytest.mark.parametrize(
    "entry",
    [
        "trend_follow",
        "liquidity_expansion",
        "range_reversal",
        "price_breakout",
        "low_volatility",
        "cross_strength",
        "breadth_support",
        "drawdown_recovery",
    ],
)
def test_graph_preserves_independent_original_features_signals_and_prefix(entry):
    old, new = NativeModuleProgram(ORIGINAL), NativeModuleProgram(OPTIMIZED)
    selection = {"entry": [entry], "join": "all", "exit": "exit_range", "score": "score_reversal", "risk": "drawdown"}
    panel = PricePanel.from_frame(probe_frame())
    a = execute(old.compile(selection, {})["descriptor"], panel)
    b = execute(new.compile(selection, {})["descriptor"], panel)
    for name in a.column_store.names:
        np.testing.assert_array_equal(a.column_store.column(name), b.column_store.column(name), err_msg=name)
    np.testing.assert_array_equal(a.buy_raw, b.buy_raw)
    np.testing.assert_array_equal(a.sell_raw, b.sell_raw)
    frame = probe_frame()
    cutoff = sorted(frame.trade_date.unique())[60]
    short_panel = PricePanel.from_frame(frame.loc[frame.trade_date <= cutoff])
    short = execute(new.compile(selection, {})["descriptor"], short_panel)
    mask = panel.columns["trade_date"] <= cutoff
    for name in b.column_store.names:
        np.testing.assert_array_equal(short.column_store.column(name), b.column_store.column(name)[mask], err_msg=name)


def test_source_cache_hits_across_assemblies_but_parameter_and_input_changes_miss():
    p = NativeModuleProgram(OPTIMIZED)
    panel = PricePanel.from_frame(probe_frame())
    cache = SourceNodeCache(8 * 1024**2, owner=p.owner, source_sha256=p.source_sha256)
    selection = {
        **p.module.DEFAULT_SELECTION,
        "entry": ["cross_strength"],
        "exit": "exit_momentum",
        "score": "score_momentum",
    }
    first = p.compile(selection, {})["descriptor"]
    a = execute(first, panel, cache)
    before = cache.stats()
    other = p.compile({**selection, "entry": ["low_volatility"], "risk": "drawdown"}, {})["descriptor"]
    execute(other, panel, cache)
    after = cache.stats()
    assert after["node_hits"] - before["node_hits"] >= 5  # three feature outputs + rank/zscore outputs
    changed = p.compile(selection, {"return_period": 5})["descriptor"]
    actual = execute(changed, panel, cache)
    expected = execute(p.compile(selection, {"return_period": 5})["descriptor"], panel)
    for name in actual.column_store.names:
        np.testing.assert_array_equal(actual.column_store.column(name), expected.column_store.column(name))
    assert not np.array_equal(actual.column_store.column("momentum"), a.column_store.column("momentum"), equal_nan=True)
    altered = probe_frame()
    altered["close"] *= 1 + np.arange(len(altered)) * 0.0001
    new_panel = PricePanel.from_frame(altered)
    result = execute(p.compile(selection, {})["descriptor"], new_panel, cache)
    oracle = execute(p.compile(selection, {})["descriptor"], new_panel)
    np.testing.assert_array_equal(result.buy_raw, oracle.buy_raw)
    np.testing.assert_array_equal(result.column_store.column("score"), oracle.column_store.column("score"))


def test_cache_binding_rejects_another_descriptor_or_owner():
    from core.caching.plan_cache import NodeCacheKey
    from core.caching.plan_cache_keys import SourceNodeCacheKey

    p = NativeModuleProgram(OPTIMIZED)
    descriptor = p.compile(p.module.DEFAULT_SELECTION, {})["descriptor"]
    cache = SourceNodeCache(1024**2, owner=p.owner, source_sha256=p.source_sha256)
    binding = cache.bind(descriptor)
    fake = {
        "owner": p.owner,
        "source_sha256": p.source_sha256,
        "contract_hash": "wrong",
        "plan_hash": descriptor.plan.plan_hash,
    }
    key = NodeCacheKey(
        strategy_identity=fake,
        snapshot_identity=identity(PricePanel.from_frame(probe_frame()))["snapshot_identity"],
        row_space_identity="rows",
        window={"start": "2025-01-02"},
        operation_id="test",
        operation_version="1",
        parameter_digest="p",
        source_closure_sha256="fn",
        upstream_key_digests=(),
        numeric_semantics={"input_content_sha256": "actual"},
        output_schema={"name": "v"},
    )
    with pytest.raises(ValueError, match="bound descriptor"):
        binding.get_or_compute_node(key, lambda: np.ones(3))
    different = SourceNodeCache(1024, owner="another", source_sha256=p.source_sha256)
    with pytest.raises(ValueError, match="owner"):
        different.bind(descriptor)
    assert (
        SourceNodeCacheKey.from_execution_key(key).digest
        != SourceNodeCacheKey.from_execution_key(replace(key, parameter_digest="changed")).digest
    )


def test_fingerprint_never_memoizes_readonly_view_of_writable_storage():
    memo = ArrayFingerprintMemo()
    base = np.array([1.0, 2.0, 3.0])
    view = base.view()
    view.flags.writeable = False
    first = memo.fingerprint({"v": view})
    base[0] = 10
    assert memo.fingerprint({"v": view}) != first
    assert memo.hits == 0
    owned = np.array([1.0, 2.0])
    owned.flags.writeable = False
    assert memo.fingerprint({"v": owned}) == memo.fingerprint({"v": owned})
    assert memo.hits == 1


def test_object_fingerprints_preserve_missing_types_and_reject_mutable_payloads():
    from core.caching.array_identity import InputFingerprintUnavailable

    memo = ArrayFingerprintMemo()
    digests = {
        memo.fingerprint({"v": np.array([value], dtype=object)}) for value in (None, np.nan, "nan", 1, 1.0, True, b"1")
    }
    assert len(digests) == 7
    values = np.empty(1, dtype=object)
    values[0] = [1, 2]
    values.flags.writeable = False
    with pytest.raises(InputFingerprintUnavailable, match="list"):
        memo.fingerprint({"v": values})


@pytest.mark.parametrize("engine", ["legacy", "slot", "slot_broker", "broker"])
@pytest.mark.parametrize("risk", ["none", "drawdown"])
def test_cached_native_graph_matches_original_pandas_full_financial_result(tmp_path, engine, risk):
    import json

    from projects.strategy_lab.tests.test_native_accounts import _full_cross_section_fixture, direct_framework
    from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result

    from strategy_lab.engine import EngineSession, load_profile

    profile = _full_cross_section_fixture(tmp_path / "data")
    values = json.loads(profile.read_text(encoding="utf-8"))
    values["config_overrides"]["portfolio.engine"] = engine
    profile.write_text(json.dumps(values), encoding="utf-8")
    cfg, _ = load_profile(profile, output_root=tmp_path / "runtime")
    old, new = NativeModuleProgram(ORIGINAL), NativeModuleProgram(OPTIMIZED)
    selection = {
        "entry": ["liquidity_expansion", "cross_strength", "breadth_support"],
        "join": "any",
        "exit": "exit_volatility",
        "score": "score_quality",
        "risk": risk,
    }
    compiled = new.compile(selection, {})
    candidate = {
        "candidate_id": compiled["candidate_id"],
        "parameters": {
            "selection": selection,
            "values": compiled["parameters"],
            **{key: compiled[key] for key in ("assembly_id", "contract_hash", "plan_hash")},
        },
    }
    oracle = direct_framework(cfg, old, selection, compiled["parameters"])
    expected = financial_digest_from_result(oracle)[0]
    session = EngineSession(
        cfg, new, tmp_path / "session", feature_cache_bytes=16 * 1024**2, raw_cache_bytes=4 * 1024**2
    )
    try:
        cold = session.execute(candidate, include_result=True)
        warm = session.execute(candidate, include_result=True)
        assert financial_digest_from_result(cold["_run_result"])[0] == expected
        assert financial_digest_from_result(warm["_run_result"])[0] == expected
        assert warm["node_cache"]["task_delta"]["node_hits"] >= 6
        assert warm["node_cache"]["task_delta"]["node_computations"] == 0
        assert warm["market_inputs_task_delta"]["annotation_hits"] == 1
    finally:
        session.close()


def test_feature_groups_share_pure_features_without_merging_candidate_identity():
    p = NativeModuleProgram(OPTIMIZED)

    def payload(selection):
        result = p.compile(selection, {})
        return {"selection": selection, "values": result["parameters"]}, result["candidate_id"]

    a, aid = payload({**p.module.DEFAULT_SELECTION, "risk": "none"})
    b, bid = payload({**p.module.DEFAULT_SELECTION, "risk": "drawdown"})
    assert aid != bid and p.feature_group(a) == p.feature_group(b)
    b["values"]["return_period"] = 5
    assert p.feature_group(a) != p.feature_group(b)


def test_native_scheduler_reads_bound_feature_dependencies():
    from strategy_lab.engine import _feature_affinity

    program = NativeModuleProgram(OPTIMIZED)
    compiled = program.compile(program.module.DEFAULT_SELECTION, {})
    payload = {"assembly_id": compiled["assembly_id"], "values": compiled["parameters"]}
    assembly, dependencies = _feature_affinity(compiled["descriptor"], payload)
    assert assembly == compiled["assembly_id"]
    assert dependencies["return_period"] == compiled["parameters"]["return_period"]
    opaque = NativeModuleProgram(ORIGINAL).compile(program.module.DEFAULT_SELECTION, {})
    assert _feature_affinity(opaque["descriptor"], payload) is None


def test_same_source_cross_section_cache_preserves_direction_sample_and_custom_transforms():
    p = NativeModuleProgram(PROJECT.parents[1] / "research/strategy_lab/workloads/native_account_demo/module.py")
    panel = PricePanel.from_frame(probe_frame())
    cache = SourceNodeCache(16 * 1024**2, owner=p.owner, source_sha256=p.source_sha256)
    for transform in ("rank", "reverse_rank", "neutralize", "custom"):
        for sample in ("eligible", "qualified"):
            selection = {**p.module.DEFAULT_SELECTION, "transform": transform, "sample": sample}
            for minimum_volume in (10000.0, 10500.0) if sample == "qualified" else (10000.0,):
                values = {"minimum_volume": minimum_volume}
                actual = execute(p.compile(selection, values)["descriptor"], panel, cache)
                expected = execute(p.compile(selection, values)["descriptor"], panel)
                for name in actual.column_store.names:
                    np.testing.assert_array_equal(actual.column_store.column(name), expected.column_store.column(name))
                np.testing.assert_array_equal(actual.buy_raw, expected.buy_raw)
                np.testing.assert_array_equal(actual.sell_raw, expected.sell_raw)
