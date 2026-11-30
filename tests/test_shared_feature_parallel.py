"""Shared production plans use stock/date partitions with exact row identity."""

from __future__ import annotations

import configparser
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backtest.engines.decision_program_executor import DecisionProgramExecutor
from backtest.panel_native import PricePanel
from core.caching.plan_cache import ExecutionCache
from quant_runtime.exceptions import ExecutionError
from quant_runtime.features import FeatureGraph
from quant_runtime.planning import FeatureCompiler
from quant_runtime.row_space import RowSpace
from quant_runtime.stores import BaseColumnStore, BaseRef
from strategies.api import load_strategy_descriptor
from strategies.native_feature_runtime import make_native_date_feature_node, make_native_stock_feature_graph
from tests_support.cache_fixtures import make_node_key
from tests_support.local_data import with_synthetic_previous_close
from tests_support.panel_native_fixtures import date_statistic_oracle
from tests_support.strategy_inventory import active_web_strategy_names
from trading.market_rules import infer_execution_limit_pct, limit_price


def _frame(stocks=9, dates=150):
    calendar = pd.bdate_range("2024-01-02", periods=dates)
    step = np.arange(dates, dtype=float)
    frames = []
    for asset in range(stocks):
        code = f"{300001 + asset:06d}.SZ"
        close = 12.0 + asset * 0.7 + step * 0.015 + np.sin(step / (7.0 + asset)) * 0.2
        open_ = close * (1.0 + np.cos(step / 6.0) * 0.004)
        volume = 800000.0 + (step % 11) * 17000.0 + asset * 23000.0
        frame = pd.DataFrame(
            {
                "stock_code": code,
                "stock_name": f"Fixture {code}",
                "trade_date": calendar,
                "open": open_,
                "high": np.maximum(open_, close) * 1.015,
                "low": np.minimum(open_, close) * 0.985,
                "close": close,
                "adj_factor": 1.0,
                "volume": volume,
                "amount": close * volume / 1000.0,
                "net_mf_amount": np.sin(step / 5.0) * 500.0,
                "float_share": 20_000.0 + asset * 1_000.0,
                "total_share": 30_000.0 + asset * 1_000.0,
            }
        )
        if asset % 3 == 1:
            frame = frame.drop(index=np.arange(13, dates, 29))
        frame = with_synthetic_previous_close(frame)
        up, down = infer_execution_limit_pct(code)
        frame["up_limit"] = [limit_price(previous, up, side="up") for previous in frame["pre_close"]]
        frame["down_limit"] = [limit_price(previous, down, side="down") for previous in frame["pre_close"]]
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def _current_signal_modules():
    root = Path(__file__).resolve().parents[1]
    modules = ["strategies.templates.native_feature_graph_template"]
    for name in sorted(active_web_strategy_names(root), key=str.casefold):
        parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
        parser.read(root / "web/strategy_library" / name / "config.ini", encoding="utf-8")
        if parser.get("portfolio", "engine") != "target_weight":
            modules.append(f"web.strategy_library.{name}.strategy")
    return tuple(modules)


@pytest.mark.parametrize("workers", (2, 4))
@pytest.mark.parametrize("module", _current_signal_modules())
def test_current_feature_plans_preserve_serial_parallel_outputs(module, workers):
    descriptor = load_strategy_descriptor(module)
    panel = PricePanel.from_frame(_frame())

    def run(executor=None):
        return DecisionProgramExecutor(
            descriptor=descriptor,
            strategy=descriptor.strategy,
            spec=descriptor.spec,
            profile_timing=True,
            timings={},
            parallel_executor=executor,
            parallel_workers=workers,
        ).execute(panel)

    expected = run()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        actual = run(pool)
    assert actual.feature_names == expected.feature_names
    for name in expected.column_store.names:
        np.testing.assert_array_equal(actual.column_store.column(name), expected.column_store.column(name))
    np.testing.assert_array_equal(actual.buy_raw, expected.buy_raw)
    np.testing.assert_array_equal(actual.sell_raw, expected.sell_raw)
    assert actual.feature_node_count == expected.feature_node_count

    timings = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        DecisionProgramExecutor(
            descriptor=descriptor,
            strategy=descriptor.strategy,
            spec=descriptor.spec,
            profile_timing=True,
            timings=timings,
            parallel_executor=pool,
            parallel_workers=workers,
        ).compute_features(panel)
    if module == "strategies.templates.native_feature_graph_template":
        assert timings["batch_shared_parallel_stock_tasks"] == workers


def _base(frame):
    space = RowSpace.from_frame(frame)
    base = BaseColumnStore(space)
    base.register(BaseRef("close"), frame["close"].to_numpy())
    return base.seal()


def test_complete_stock_histories_run_on_distinct_workers_and_retain_caches():
    base = _base(_frame(stocks=4, dates=31))
    seen = set()
    barrier = threading.Barrier(2)
    lock = threading.Lock()

    def builder(values, ids):
        with lock:
            seen.add(threading.get_ident())
        barrier.wait(timeout=5)
        output = values["close"].copy()
        starts = np.r_[0, np.flatnonzero(ids[1:] != ids[:-1]) + 1]
        for start, stop in zip(starts, np.r_[starts[1:], len(ids)], strict=True):
            output[start:stop] = np.cumsum(output[start:stop])
        return {"score": output}

    graph = make_native_stock_feature_graph(
        kernel_id="thread-proof", input_names=("close",), output_names=("score",), builder=builder
    )
    plan = FeatureCompiler().compile(graph)
    cache = ExecutionCache()
    key = make_node_key("thread-proof")
    identity = {
        "strategy_identity": key.strategy_identity,
        "snapshot_identity": key.snapshot_identity,
        "row_space_identity": "thread-proof",
        "window": {"start": "2024-01-02", "end": "2024-03-01"},
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = plan.execute(
            base, node_cache=cache, node_cache_identity=identity, parallel_executor=pool, parallel_workers=2
        )
        assert len(seen) == 2
        warm = plan.execute(
            base, node_cache=cache, node_cache_identity=identity, parallel_executor=pool, parallel_workers=2
        )
    ref = plan.nodes[0].output
    assert result.get(ref) is warm.get(ref)
    assert warm.execution_diagnostics["parallel_stock_tasks"] == 0
    assert cache.stats()["node_computations"] == 1
    assert cache.stats()["node_hits"] == 1
    for start, stop in zip(base.row_space.asset_offsets[:-1], base.row_space.asset_offsets[1:], strict=True):
        np.testing.assert_array_equal(result.get(ref)[start:stop], np.cumsum(base.get(BaseRef("close"))[start:stop]))
    np.testing.assert_array_equal(base.get(BaseRef("close")), _frame(stocks=4, dates=31)["close"].to_numpy())


@pytest.mark.parametrize(
    "operation,params", (("rolling_std", {"window": 17}), ("ewm_mean", {"span": 13}), ("shift", {"periods": 3}))
)
def test_standard_stock_nodes_preserve_gaps_nan_inf_and_dtype(operation, params):
    frame = _frame(stocks=5, dates=90)
    frame.loc[::37, "close"] = np.nan
    frame.loc[19::113, "close"] = np.inf
    base = _base(frame)
    graph = FeatureGraph()
    ref = graph.add(operation, (BaseRef("close"),), output_name="score", output_dtype="float32", params=params)
    plan = FeatureCompiler().compile(graph)
    expected = plan.execute(base).get(ref)
    with ThreadPoolExecutor(max_workers=3) as pool:
        actual = plan.execute(base, parallel_executor=pool, parallel_workers=3)
    np.testing.assert_array_equal(actual.get(ref), expected)
    assert not actual.get(ref).flags.writeable


def test_local_date_kernel_runs_complete_stable_cross_sections():
    base = _base(_frame(stocks=6, dates=17))

    def builder(values, dates):
        output = np.empty(len(dates))
        for date in np.unique(dates):
            rows = dates == date
            output[rows] = np.mean(values["close"][rows])
        return {"date_mean": output}

    kernel = make_native_date_feature_node(
        kernel_id="date-local", input_names=("close",), output_names=("date_mean",), builder=builder
    )
    graph = FeatureGraph()
    ref = graph.add(
        "extension:date-local", (BaseRef("close"),), output_name="date_mean", custom_kernel=kernel, scope="date"
    )
    plan = FeatureCompiler().compile(graph)
    expected = plan.execute(base).get(ref)
    with ThreadPoolExecutor(max_workers=4) as pool:
        actual = plan.execute(base, parallel_executor=pool, parallel_workers=4)
    np.testing.assert_array_equal(actual.get(ref), expected)
    assert actual.execution_diagnostics["parallel_date_tasks"] == 4


def test_parallel_kernel_failure_propagates_without_serial_retry():
    base = _base(_frame(stocks=4, dates=17))
    calls = []

    def builder(values, ids):
        calls.append(len(ids))
        raise RuntimeError("partition failed")

    graph = make_native_stock_feature_graph(
        kernel_id="failure", input_names=("close",), output_names=("score",), builder=builder
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        with pytest.raises(ExecutionError, match="partition failed"):
            FeatureCompiler().compile(graph).execute(base, parallel_executor=pool, parallel_workers=2)
    assert len(calls) == 2


def test_date_native_block_matches_independent_reducers_with_ties_and_large_values(monkeypatch):
    from core import date_reduction as reduction

    random = np.random.default_rng(31)
    ids = np.tile(np.arange(37), 19)
    values = random.normal(size=len(ids))
    values[::23] = np.nan
    values[9::113] = np.inf
    values[3::31] = 0.0
    large = 1.0e12 + random.normal(scale=0.002, size=len(ids))
    inputs = {"value": values, "large": large}
    specifications = (
        ("median", "value", "median", None),
        ("std", "large", "std", None),
        ("positive", "value", "positive_ratio", None),
        ("below", "value", "below_ratio", -0.5),
    )
    ranks = (("rank", "value"),)
    with monkeypatch.context() as patch:
        patch.setattr(reduction, "_NATIVE_KERNEL", False)
        expected = reduction.DateReductionExecutor(inputs, ids, date_statistic_oracle).execute(specifications, ranks)
    with ThreadPoolExecutor(max_workers=4) as pool:
        actual = reduction.DateReductionExecutor(
            inputs, ids, date_statistic_oracle, executor=pool, workers=4, native_reductions=True
        ).execute(specifications, ranks)
    for name in expected[0]:
        np.testing.assert_array_equal(list(actual[0][name].values()), list(expected[0][name].values()))
    np.testing.assert_array_equal(actual[1]["rank"], expected[1]["rank"])


def test_numba_import_failure_is_cached_and_reported(monkeypatch):
    from strategies import native_feature_runtime as native

    calls = []

    def unavailable():
        calls.append(True)
        raise ImportError("incompatible numpy")

    monkeypatch.setattr(native, "_NUMBA_OPS", None)
    monkeypatch.setattr(native, "_NUMBA_FAILED_BUILDER", None)
    monkeypatch.setattr(native, "_NUMBA_FAILURE_REASON", None)
    monkeypatch.setattr(native, "_build_numba_ops", unavailable)
    assert native.native_backend_status() == {"backend": "pandas_python", "reason": "incompatible numpy"}
    assert native.native_backend_status()["backend"] == "pandas_python"
    assert len(calls) == 1


def test_shared_date_kernel_python_and_native_paths_match_independent_values():
    from core import date_reduction as reduction

    kernel = reduction._build_native_kernel()
    packed = np.array([[1, 1, np.nan, 0, 3, np.inf, np.nan, np.inf], [2, 4, 6, 8, 10, 12, 7, 7]], dtype=float)
    arguments = (
        packed,
        np.array([0, 3, 6, 8]),
        np.array([0, 0, 0, 0, 1]),
        np.array([0, 1, 2, 3, 4]),
        np.array([np.nan, np.nan, 2.0, 2.0, np.nan]),
        np.array([0]),
    )
    expected_stats = np.array([[1, 1.5, np.nan], [2 / 3, 2 / 3, 0.5], [0, 2 / 3, 0.5], [2 / 3, 1 / 3, 0], [2, 2, 0]])
    expected_ranks = np.array([[0.75, 0.75, np.nan, 0.5, 1, np.nan, np.nan, np.nan]])
    for execute in (kernel.py_func, kernel):
        statistics, ranks = execute(*arguments)
        np.testing.assert_array_equal(statistics, expected_stats)
        np.testing.assert_array_equal(ranks, expected_ranks)
    assert np.isnan(reduction._std_exact(np.array([])))
    assert np.isnan(reduction._std_exact(np.array([3.0])))
    assert reduction._std_exact(np.array([7.0, 7.0])) == 0
    assert reduction._std_exact(np.array([1.0, 3.0])) == np.sqrt(2)


def test_date_reduction_fallback_is_cached_and_missing_threshold_is_rejected(monkeypatch):
    from core import date_reduction as reduction

    calls = []

    def unavailable():
        calls.append(True)
        raise ImportError("unit unavailable backend")

    monkeypatch.setattr(reduction, "_NATIVE_KERNEL", None)
    monkeypatch.setattr(reduction, "_build_native_kernel", unavailable)
    assert reduction._native_kernel() is False and reduction._native_kernel() is False
    assert len(calls) == 1
    executor = reduction.DateReductionExecutor({"x": np.array([np.nan, np.nan])}, [0, 0], date_statistic_oracle)
    with pytest.raises(ValueError, match="threshold"):
        executor.execute((("ratio", "x", "threshold_ratio", None),))
    daily, ranks = executor.execute((), (("rank", "x"),))
    assert daily == {} and np.isnan(ranks["rank"]).all()
    np.testing.assert_array_equal(executor.broadcast({0: 4}), [4, 4])
