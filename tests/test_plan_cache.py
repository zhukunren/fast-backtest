from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.engine_batch_cache import _cache_payload, build_execution_cache_context
from backtest.engine_batch_cache import ExecutionCacheContext, publish_execution_cache, restore_cached_batch
from backtest.engine_batch_support import execute_panel_plan
from backtest.context import create_backtest_context
from backtest.engine_batch import run_backtest_all_stocks
from core.caching.plan_cache import (
    ExecutionCache,
    FeatureCacheKey,
    PanelSnapshotKey,
    SignalCacheKey,
    parameter_digest,
)
from config import apply_config_overrides, get_config
from core.execution_policy import get_execution_policy
from strategies.api import load_strategy_descriptor
from strategies.base import BaseStrategy
from strategies.protocol import FeatureGraph, StrategyPlan
from core.panel_native import PricePanel
from core.panel_contracts import FeatureBatch, SignalBatch
from tools.rewrite_acceptance import compare_reports, financial_digest_from_result


pytestmark = pytest.mark.unit


class _StageCacheStrategy(BaseStrategy):
    def compute_features(self, panel):
        return FeatureBatch(columns={"feature": panel.column("close") * 2.0})

    def compute_signals(self, panel):
        feature = panel.column("feature")
        return SignalBatch(
            buy_raw=feature > 0, sell_raw=feature < 0,
            columns={"score": feature + 1.0},
        )


@pytest.mark.parametrize("threads,graph_enabled", [(1, False), (4, False), (1, True), (4, True)])
def test_feature_cache_rebuilds_signals_after_a_signal_key_miss(monkeypatch, threads, graph_enabled) -> None:
    frame = pd.DataFrame({
        "stock_code": ["000001.SZ"] * 3 + ["000002.SZ"] * 3,
        "trade_date": list(pd.bdate_range("2024-01-02", periods=3)) * 2,
        "close": [10.0, 11.0, 12.0, 20.0, 21.0, 22.0],
    })
    panel = PricePanel.from_frame(frame)
    strategy = _StageCacheStrategy()
    graph = None
    if graph_enabled:
        graph = FeatureGraph()
        graph.add(
            node_id="feature", outputs=("feature",), inputs=("close",),
            kernel=strategy.compute_features, scope="stock", parallel_safe=True,
            backend="numpy", source_hash="stage-cache-test",
        )
    plan = StrategyPlan.compile(
        module_path="tests.stage_cache", strategy=strategy, execution_mode="panel",
        legacy_stock_parallel_safe=True, feature_graph=graph,
    )
    descriptor = SimpleNamespace(plan=plan, strategy=strategy, advanced=SimpleNamespace(cross_section_transforms=()))
    spec = SimpleNamespace(use_market_features=False, feature_scope="stock")
    cfg = SimpleNamespace(performance=SimpleNamespace(
        kernel_threads=threads, parallel_partition_threshold=0, parallel_partition_max=4,
    ))
    monkeypatch.setattr("backtest.engine_batch_parallel_support._memory_safe_kernel_threads", lambda *_a, **_kw: (threads, None))
    store, buy, sell, feature_names = execute_panel_plan(
        panel=panel, panel_frame=frame, descriptor=descriptor, strategy=strategy,
        spec=spec, cfg=cfg, profile_timing=False, timings={},
    )
    assert feature_names == ("feature",)
    feature_key, signal_key = _keys()
    cache = ExecutionCache()
    context = ExecutionCacheContext(cache, feature_key, signal_key)
    publish_execution_cache(context, panel=panel, column_store=store, feature_names=feature_names, buy_raw=buy, sell_raw=sell)
    changed_signal_key = SignalCacheKey(signal_key.snapshot, feature_key.digest, "plan-a", "new-execution-policy")
    restored = restore_cached_batch(
        ExecutionCacheContext(cache, feature_key, changed_signal_key), panel=panel,
        descriptor=descriptor, strategy=strategy, spec=spec, profile_timing=False,
        timings={}, resolved_window=None,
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

    assert build_execution_cache_context(
        SimpleNamespace(execution_cache=None), **base_args
    ) is None
    assert build_execution_cache_context(
        SimpleNamespace(execution_cache=object()), **base_args
    ) is None

    cache = _CacheInterface()
    ctx = SimpleNamespace(execution_cache=cache, cfg=SimpleNamespace())
    monkeypatch.setattr(
        "core.panel_identity.panel_data_identity",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("identity unavailable")),
    )
    assert build_execution_cache_context(ctx, **base_args) is None

    monkeypatch.setattr(
        "core.panel_identity.panel_data_identity",
        lambda *_args, **_kwargs: {
            "manifest_consistent": False,
            "immutable_snapshot": True,
        },
    )
    assert build_execution_cache_context(ctx, **base_args) is None

    monkeypatch.setattr(
        "core.panel_identity.panel_data_identity",
        lambda *_args, **_kwargs: {
            "manifest_consistent": True,
            "immutable_snapshot": True,
        },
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
        snapshot=_snapshot(seed),
        strategy_plan_hash=f"plan-{seed}",
        parameters_hash=parameter_digest({"window": 20}),
    )
    return feature, SignalCacheKey(
        snapshot=_snapshot(seed),
        feature_key_digest=feature.digest,
        strategy_plan_hash=f"plan-{seed}",
        parameters_hash=parameter_digest({"threshold": 0.1}),
    )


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
        columns={
            "feature": np.array([1.0, 2.0]),
            "score": np.array([0.2, 0.1]),
        },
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


def test_batch_reuses_signal_cache_only_for_the_same_panel_identity(monkeypatch) -> None:
    dates = pd.bdate_range("2024-01-02", periods=6)
    codes = ("000001.SZ", "000002.SZ")
    frame = pd.DataFrame(
        [
            {
                "stock_code": code,
                "trade_date": date,
                "open": 10.0,
                "high": 10.2,
                "low": 9.8,
                "close": 10.0,
                "volume": 1_000.0,
            }
            for code in codes
            for date in dates
        ]
    )
    read_calls: list[tuple[str, ...]] = []

    def fake_read_price_panel(stock_codes, **_kwargs):
        read_calls.append(tuple(stock_codes))
        return frame.copy(deep=True)

    monkeypatch.setattr("data.market_panel.read_price_panel", fake_read_price_panel)
    monkeypatch.setattr(
        "core.panel_identity.panel_data_identity",
        lambda _cfg, verify_content: {
            "manifest_consistent": True,
            "dataset_id": "dataset-cache-test",
            "manifest_sha256": "manifest-cache-test",
            "source_config_hash": "source-cache-test",
            "pit_snapshot": {},
            "immutable_snapshot": True,
        },
    )

    cfg = apply_config_overrides(
        get_config(reload=True),
        {
            "mysql.daily_fields": (),
            "backtest.offset_days": 0,
            "run.quiet": True,
        },
    )
    descriptor = load_strategy_descriptor("strategy_library.builtin.offline_smoke")
    cache = ExecutionCache()
    ctx = create_backtest_context(
        cfg=cfg,
        spec=descriptor.spec,
        execution_policy=get_execution_policy(cfg),
        strategy=descriptor.strategy,
        strategy_descriptor=descriptor,
        stock_code_list=codes,
        execution_cache=cache,
    )

    first = run_backtest_all_stocks(
        dates[0].strftime("%Y%m%d"),
        dates[-1].strftime("%Y%m%d"),
        ctx=ctx,
    )
    second = run_backtest_all_stocks(
        dates[0].strftime("%Y%m%d"),
        dates[-1].strftime("%Y%m%d"),
        ctx=ctx,
    )

    assert len(read_calls) == 2
    assert cache.stats()["signal_hits"] == 1
    assert cache.stats()["feature_misses"] == 1
    assert first.column_store.names == second.column_store.names
    assert np.array_equal(first.buy_raw, second.buy_raw)
    assert np.array_equal(first.sell_raw, second.sell_raw)
    for name in first.column_store.names:
        assert np.array_equal(
            first.column_store.columns[name],
            second.column_store.columns[name],
            equal_nan=True,
        )


def _acceptance_report(*, digest: str = "digest-a", wall: list[float] | None = None) -> dict:
    return {
        "schema_version": 1,
        "identity": {"panel": "panel-a", "config": "config-a"},
        "workload": {"window": "20240101-20240131", "engine": "legacy"},
        "owners": {
            "strategy_library.example": {
                "financial_digest": digest,
                "digest_stable": True,
                "performance": {
                    "backtest_wall_sec_samples": [1.0, 1.0, 1.0],
                    "wall_sec_samples": [1.0, 1.0, 1.0] if wall is None else wall,
                    "peak_rss_bytes_samples": [100.0, 100.0, 100.0],
                    "peak_working_set_bytes_samples": [100.0, 100.0, 100.0],
                    "peak_uss_bytes_samples": [100.0, 100.0, 100.0],
                },
            }
        },
    }


def test_rewrite_acceptance_requires_exact_financial_digest_and_paired_performance() -> None:
    passed = compare_reports(
        _acceptance_report(),
        _acceptance_report(),
        paired_runs=3,
        require_all_owners=True,
    )
    assert passed["status"] == "PASS"
    assert passed["financial_exact"] is True

    drifted = compare_reports(
        _acceptance_report(),
        _acceptance_report(digest="digest-b"),
        paired_runs=3,
        require_all_owners=True,
    )
    assert drifted["status"] == "FAIL"
    assert drifted["findings"][0]["code"] == "financial_digest_mismatch"

    incomplete = compare_reports(
        _acceptance_report(),
        _acceptance_report(wall=[1.0]),
        paired_runs=3,
        require_all_owners=True,
    )
    assert incomplete["status"] == "INCONCLUSIVE"

    unstable = _acceptance_report()
    unstable["owners"]["strategy_library.example"]["digest_stable"] = False
    unstable["owners"]["strategy_library.example"]["financial_digest_samples"] = [
        "digest-a",
        "digest-b",
        "digest-a",
    ]
    unstable_result = compare_reports(
        unstable,
        _acceptance_report(),
        paired_runs=3,
        require_all_owners=True,
    )
    assert unstable_result["status"] == "FAIL"
    assert unstable_result["findings"][0]["code"] == "financial_digest_unstable"


def test_financial_digest_projection_preserves_first_difference_context() -> None:
    from types import SimpleNamespace

    baseline_result = SimpleNamespace(
        request=SimpleNamespace(mode="curve"),
        payload=SimpleNamespace(
            engine_id="legacy",
            equity_curve=pd.DataFrame(
                {"trade_date": ["2024-01-02"], "sum_net_value": [1.0]}
            ),
            metrics=SimpleNamespace(final_net_value=1.0),
        ),
    )
    candidate_result = SimpleNamespace(
        request=SimpleNamespace(mode="curve"),
        payload=SimpleNamespace(
            engine_id="legacy",
            equity_curve=pd.DataFrame(
                {"trade_date": ["2024-01-02"], "sum_net_value": [1.1]}
            ),
            metrics=SimpleNamespace(final_net_value=1.1),
        ),
    )
    baseline_digest, baseline_payload = financial_digest_from_result(baseline_result)
    candidate_digest, candidate_payload = financial_digest_from_result(candidate_result)
    baseline = _acceptance_report(digest=baseline_digest)
    candidate = _acceptance_report(digest=candidate_digest)
    baseline["owners"]["strategy_library.example"]["financial_payload"] = baseline_payload
    candidate["owners"]["strategy_library.example"]["financial_payload"] = candidate_payload

    compared = compare_reports(
        baseline,
        candidate,
        paired_runs=3,
        require_all_owners=True,
    )

    finding = compared["findings"][0]
    assert compared["status"] == "FAIL"
    assert finding["code"] == "financial_digest_mismatch"
    assert finding["difference"]["path"][-1] == "sum_net_value"
    assert finding["difference"]["baseline"] == 1.0
    assert finding["difference"]["candidate"] == 1.1


def test_capture_offline_report_emits_reproducible_identity_and_samples(monkeypatch, tmp_path) -> None:
    import tools.rewrite_acceptance as acceptance
    import tools.rewrite_acceptance_capture as capture

    monkeypatch.setattr(
        capture,
        "_capture_offline_sample",
        lambda: {
            "financial_digest": "digest-a",
            "financial_payload": {"equity": [1.0]},
            "backtest_wall_sec": 0.1,
            "wall_sec": 0.2,
            "peak_rss_bytes": 100,
        },
    )
    output = tmp_path / "acceptance.json"

    report = acceptance.capture_offline_report(output, paired_runs=3, warmup_runs=1)

    assert output.is_file()
    owner = report["owners"]["strategy_library.builtin.offline_smoke"]
    assert owner["digest_stable"] is True
    assert owner["financial_digest_samples"] == ["digest-a"] * 3
    assert report["measurement_protocol"]["rss"] == "peak_process_tree_rss"


def test_rewrite_acceptance_rejects_candidate_only_performance_owner() -> None:
    baseline = _acceptance_report()
    candidate = _acceptance_report()
    candidate["owners"]["candidate-only"] = candidate["owners"]["strategy_library.example"]

    compared = compare_reports(
        baseline,
        candidate,
        paired_runs=3,
        require_all_owners=False,
    )

    assert compared["status"] == "FAIL"
    assert any(item["code"] == "owner_set_mismatch" for item in compared["findings"])
