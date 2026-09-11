"""Integration tests for mixed-scope FeatureGraph execution."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.engines.decision_program_executor import DecisionProgramExecutor
from backtest.engines.panel_wave_executor import (
    _date_row_blocks,
    _date_row_ranges,
    _invoke_feature_block,
    _invoke_feature_node,
    _invoke_kernel,
    _invoke_signal_kernel,
    _row_ranges,
    _stock_row_ranges,
)
from backtest.panel_native import ColumnStore, FeatureBatch, PanelView, PricePanel, SignalBatch
from core.exceptions import DataValidationError
from strategies.base import BaseStrategy
from strategies.native_kernels import StandardDateKernel, StandardStockKernel
from strategies.protocol import FeatureGraph, StrategyPlan


pytestmark = pytest.mark.integration


class _GraphStrategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "feature_scope": "stock",
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
    }

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return FeatureBatch(columns={})

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        score = np.asarray(panel.column("date_mean"), dtype=float)
        return SignalBatch(
            buy_raw=np.asarray(score > 0, dtype=bool),
            sell_raw=np.asarray(score < 0, dtype=bool),
            columns={"score": score.copy()},
        )


class _GraphKernel:
    def __init__(self, output: str, input_name: str, *, scale: float = 1.0, offset: float = 0.0) -> None:
        self.output = output
        self.input_name = input_name
        self.scale = scale
        self.offset = offset

    def execute(self, panel: PanelView) -> FeatureBatch:
        values = np.asarray(panel.column(self.input_name), dtype=float)
        if self.output == "date_mean":
            output = np.empty(panel.row_count, dtype=float)
            for date_id in np.unique(panel.date_id_by_row):
                rows = panel.date_rows(int(date_id))
                output[rows] = float(np.mean(values[rows]))
            values = output
        else:
            values = values * self.scale + self.offset
        return FeatureBatch(columns={self.output: values})


class _SignalKernel:
    kernel_id = "test_signal_kernel"
    scope = "date"
    deterministic = True
    parallel_safe = True

    def execute(self, panel: PanelView) -> SignalBatch:
        close = np.asarray(panel.column("close"), dtype=float)
        buy = np.zeros(panel.row_count, dtype=bool)
        for date_id in np.unique(panel.date_id_by_row):
            rows = panel.date_rows(int(date_id))
            buy[rows] = close[rows] >= float(np.mean(close[rows]))
        return SignalBatch(
            buy_raw=buy,
            sell_raw=np.zeros(panel.row_count, dtype=bool),
            columns={"signal_score": close.copy()},
        )


def _run(strategy, descriptor, panel, *, executor=None, workers=1):
    return DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=strategy,
        spec=SimpleNamespace(use_market_features=False),
        profile_timing=False,
        timings={},
        parallel_executor=executor,
        parallel_workers=workers,
    ).execute(panel)


def test_mixed_scope_feature_graph_parallel_equivalence() -> None:
    dates = pd.bdate_range("2023-01-03", periods=24)
    frame = pd.DataFrame(
        [
            {
                "trade_date": date,
                "stock_code": f"{300100 + stock_index:06d}.SZ",
                "close": 10.0 + stock_index + date_index * 0.1,
            }
            for stock_index in range(8)
            for date_index, date in enumerate(dates)
        ]
    ).sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    panel = PricePanel.from_frame(frame)
    strategy = _GraphStrategy()
    graph = FeatureGraph()
    graph.add(
        node_id="stock_feature",
        outputs=("stock_feature",),
        inputs=("close",),
        kernel=_GraphKernel("stock_feature", "close", scale=2.0),
        scope="stock",
        parallel_safe=True,
        backend="native",
        source_hash="stock-feature-v1",
    )
    graph.add(
        node_id="date_feature",
        outputs=("date_mean",),
        inputs=("stock_feature",),
        kernel=_GraphKernel("date_mean", "stock_feature"),
        scope="date",
        halo=2,
        parallel_safe=True,
        backend="native",
        source_hash="date-feature-v1",
    )
    plan = StrategyPlan.compile(
        module_path="tests.mixed_scope_graph",
        strategy=strategy,
        execution_mode="panel",
        feature_graph=graph,
    )
    descriptor = SimpleNamespace(plan=plan, strategy=strategy, advanced=SimpleNamespace(cross_section_transforms=()))
    sequential = _run(strategy, descriptor, panel)
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="test-graph") as executor:
        parallel = _run(strategy, descriptor, panel, executor=executor, workers=4)
    assert sequential.column_store.names == parallel.column_store.names
    for name in sequential.column_store.names:
        assert np.array_equal(sequential.column_store.column(name), parallel.column_store.column(name), equal_nan=True)
    assert np.array_equal(sequential.buy_raw, parallel.buy_raw)
    assert np.array_equal(sequential.sell_raw, parallel.sell_raw)


def test_date_signal_kernel_parallel_equivalence() -> None:
    dates = pd.bdate_range("2023-01-03", periods=16)
    frame = pd.DataFrame(
        [
            {
                "trade_date": date,
                "stock_code": f"{300100 + stock_index:06d}.SZ",
                "close": float(stock_index + date_index),
            }
            for stock_index in range(6)
            for date_index, date in enumerate(dates)
        ]
    ).sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    panel = PricePanel.from_frame(frame)
    strategy = _GraphStrategy()
    plan = StrategyPlan.compile(
        module_path="tests.date_signal_kernel",
        strategy=strategy,
        execution_mode="panel",
        signal_kernel=_SignalKernel(),
    )
    descriptor = SimpleNamespace(plan=plan, strategy=strategy, advanced=SimpleNamespace(cross_section_transforms=()))
    sequential = _run(strategy, descriptor, panel)
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="test-signal") as executor:
        parallel = _run(strategy, descriptor, panel, executor=executor, workers=3)
    assert sequential.column_store.names == parallel.column_store.names
    for name in sequential.column_store.names:
        assert np.array_equal(sequential.column_store.column(name), parallel.column_store.column(name), equal_nan=True)
    assert np.array_equal(sequential.buy_raw, parallel.buy_raw)
    assert np.array_equal(sequential.sell_raw, parallel.sell_raw)


def test_standard_native_feature_graph_uses_both_stock_and_date_waves() -> None:
    dates = pd.bdate_range("2023-01-03", periods=18)
    frame = pd.DataFrame(
        [
            {
                "trade_date": date,
                "stock_code": f"{300100 + stock_index:06d}.SZ",
                "close": float(10 + stock_index + date_index * 0.2),
            }
            for stock_index in range(7)
            for date_index, date in enumerate(dates)
        ]
    ).sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    panel = PricePanel.from_frame(frame)
    strategy = _GraphStrategy()
    graph = FeatureGraph()
    graph.add(
        node_id="native_return",
        outputs=("native_return",),
        inputs=("close",),
        kernel=StandardStockKernel(
            operation="pct_change",
            input_names=("close",),
            output_name="native_return",
            periods=1,
        ),
        scope="stock",
        parallel_safe=True,
        backend="numba",
    )
    graph.add(
        node_id="native_date_mean",
        outputs=("date_mean",),
        inputs=("native_return",),
        kernel=StandardDateKernel(
            operation="aggregate",
            input_name="native_return",
            output_name="date_mean",
            aggregate="mean",
        ),
        scope="date",
        parallel_safe=True,
        backend="numpy",
    )
    plan = StrategyPlan.compile(
        module_path="tests.standard_native_graph",
        strategy=strategy,
        execution_mode="panel",
        feature_graph=graph,
    )
    descriptor = SimpleNamespace(plan=plan, strategy=strategy, advanced=SimpleNamespace(cross_section_transforms=()))
    sequential = _run(strategy, descriptor, panel)
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="test-native") as executor:
        parallel = _run(strategy, descriptor, panel, executor=executor, workers=3)
    for name in sequential.column_store.names:
        assert np.array_equal(sequential.column_store.column(name), parallel.column_store.column(name), equal_nan=True)
    assert np.array_equal(sequential.buy_raw, parallel.buy_raw)
    assert np.array_equal(sequential.sell_raw, parallel.sell_raw)


def test_panel_wave_partition_and_kernel_validation_edges() -> None:
    dates = pd.bdate_range("2023-01-03", periods=4)
    frame = pd.DataFrame(
        [
            {
                "trade_date": date,
                "stock_code": f"{300100 + stock_index:06d}.SZ",
                "close": float(stock_index + date_index + 1),
            }
            for stock_index in range(3)
            for date_index, date in enumerate(dates)
        ]
    ).sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    panel = PricePanel.from_frame(frame)
    assert [part.tolist() for part in _row_ranges(0, 3)] == [[]]
    assert sum(len(part) for part in _row_ranges(panel.row_count, 3)) == panel.row_count
    assert sum(len(part) for part in _stock_row_ranges(panel, 2)) == panel.row_count
    assert sum(len(part) for part in _date_row_ranges(panel, 2)) == panel.row_count
    blocks = _date_row_blocks(panel, 2, 1)
    assert len(blocks) == 2
    assert sorted(np.concatenate([target for _input, target in blocks]).tolist()) == list(
        range(panel.row_count)
    )

    class _FeatureKernel:
        def execute(self, view: PanelView) -> FeatureBatch:
            return FeatureBatch(columns={"score": np.asarray(view.column("close"), dtype=float)})

    node = SimpleNamespace(
        node_id="score",
        kernel=_FeatureKernel(),
        output_names=("score",),
        output_dtype=np.dtype("float64"),
    )
    target, columns = _invoke_feature_node(
        panel,
        ColumnStore(panel),
        node,
        np.arange(panel.row_count),
        np.arange(panel.row_count),
    )
    assert target.tolist() == list(range(panel.row_count))
    assert columns["score"].shape == (panel.row_count,)
    output = np.empty(panel.row_count, dtype=float)
    _invoke_feature_block(
        panel,
        ColumnStore(panel),
        (node,),
        np.arange(panel.row_count),
        np.arange(panel.row_count),
        {"score": output},
    )
    assert output.tolist() == frame["close"].tolist()
    assert _invoke_kernel(lambda view: FeatureBatch(columns={"x": view.column("close")}), PanelView(panel, ColumnStore(panel), np.arange(panel.row_count))).columns["x"].shape == (panel.row_count,)
    with pytest.raises(DataValidationError, match="not callable"):
        _invoke_kernel(object(), PanelView(panel, ColumnStore(panel), np.arange(panel.row_count)))

    class _BadFeature:
        def execute(self, _view):
            return SimpleNamespace(columns={"wrong": np.ones(panel.row_count)})

    bad_node = SimpleNamespace(
        node_id="bad",
        kernel=_BadFeature(),
        output_names=("score",),
        output_dtype=np.dtype("float64"),
    )
    with pytest.raises(DataValidationError, match="returned columns"):
        _invoke_feature_node(
            panel,
            ColumnStore(panel),
            bad_node,
            np.arange(panel.row_count),
            np.arange(panel.row_count),
        )

    class _Signal:
        scope = "row"

        def execute(self, view):
            return SignalBatch(
                buy_raw=np.zeros(view.row_count, dtype=bool),
                sell_raw=np.zeros(view.row_count, dtype=bool),
                columns={"score": np.ones(view.row_count)},
            )

    buy, sell, signal_columns = _invoke_signal_kernel(
        panel,
        ColumnStore(panel),
        _Signal(),
        np.arange(panel.row_count),
    )
    assert buy.dtype == bool and sell.dtype == bool
    assert signal_columns["score"].shape == (panel.row_count,)

    class _BadSignal:
        def execute(self, view):
            return SignalBatch(
                buy_raw=np.zeros(view.row_count, dtype=int),
                sell_raw=np.zeros(view.row_count, dtype=bool),
                columns={},
            )

    with pytest.raises(DataValidationError, match="masks"):
        _invoke_signal_kernel(panel, ColumnStore(panel), _BadSignal(), np.arange(panel.row_count))
