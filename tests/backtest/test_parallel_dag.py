"""Integration tests for mixed-scope FeatureGraph execution."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.engines.decision_program_executor import (
    DecisionProgramExecutor,
    _date_row_ranges,
    _invoke_signal_kernel,
    _row_ranges,
)
from backtest.panel_native import ColumnStore, FeatureBatch, PanelView, PricePanel, SignalBatch
from core.exceptions import DataValidationError
from strategies.api import SharedArrayBatchKernel, SharedArrayPanelView, SharedBaseRef, SharedFeatureGraph
from strategies.base import BaseStrategy
from strategies.native_kernels import StandardDateKernel
from strategies.protocol import StrategyPlan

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
            buy_raw=buy, sell_raw=np.zeros(panel.row_count, dtype=bool), columns={"signal_score": close.copy()}
        )


def _run(strategy, descriptor, panel, *, executor=None, workers=1):
    return DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=strategy,
        spec=SimpleNamespace(),
        profile_timing=False,
        timings={},
        parallel_executor=executor,
        parallel_workers=workers,
    ).execute(panel)


def test_mixed_scope_feature_graph_parallel_equivalence() -> None:
    dates = pd.bdate_range("2023-01-03", periods=24)
    frame = (
        pd.DataFrame(
            [
                {
                    "trade_date": date,
                    "stock_code": f"{300100 + stock_index:06d}.SZ",
                    "close": 10.0 + stock_index + date_index * 0.1,
                }
                for stock_index in range(8)
                for date_index, date in enumerate(dates)
            ]
        )
        .sort_values(["stock_code", "trade_date"], kind="mergesort")
        .reset_index(drop=True)
    )
    panel = PricePanel.from_frame(frame)
    strategy = _GraphStrategy()
    graph = SharedFeatureGraph()
    stock = graph.add(
        node_id="stock_feature",
        operation_id="multiply_scalar",
        output_name="stock_feature",
        inputs=(SharedBaseRef("close"),),
        params={"scalar": 2.0},
        scope="stock",
    )
    date_kernel = _GraphKernel("date_mean", "stock_feature")
    graph.add(
        node_id="date_feature",
        operation_id="extension:date_mean",
        output_name="date_mean",
        inputs=(stock,),
        scope="date",
        custom_kernel=SharedArrayBatchKernel(
            "date-mean",
            (stock,),
            ("date_mean",),
            lambda values, rows: date_kernel.execute(SharedArrayPanelView(values, rows)).columns,
            source_hash="date-mean-v1",
        ),
    )
    plan = StrategyPlan.compile(
        module_path="tests.mixed_scope_graph", strategy=strategy, execution_mode="panel", feature_graph=graph
    )
    descriptor = SimpleNamespace(plan=plan, strategy=strategy, advanced=SimpleNamespace(cross_section_specs=()))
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
    frame = (
        pd.DataFrame(
            [
                {
                    "trade_date": date,
                    "stock_code": f"{300100 + stock_index:06d}.SZ",
                    "close": float(stock_index + date_index),
                }
                for stock_index in range(6)
                for date_index, date in enumerate(dates)
            ]
        )
        .sort_values(["stock_code", "trade_date"], kind="mergesort")
        .reset_index(drop=True)
    )
    panel = PricePanel.from_frame(frame)
    strategy = _GraphStrategy()
    plan = StrategyPlan.compile(
        module_path="tests.date_signal_kernel", strategy=strategy, execution_mode="panel", signal_kernel=_SignalKernel()
    )
    descriptor = SimpleNamespace(plan=plan, strategy=strategy, advanced=SimpleNamespace(cross_section_specs=()))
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
    frame = (
        pd.DataFrame(
            [
                {
                    "trade_date": date,
                    "stock_code": f"{300100 + stock_index:06d}.SZ",
                    "close": float(10 + stock_index + date_index * 0.2),
                }
                for stock_index in range(7)
                for date_index, date in enumerate(dates)
            ]
        )
        .sort_values(["stock_code", "trade_date"], kind="mergesort")
        .reset_index(drop=True)
    )
    panel = PricePanel.from_frame(frame)
    strategy = _GraphStrategy()
    graph = SharedFeatureGraph()
    returns = graph.add(
        node_id="native_return",
        operation_id="pct_change",
        output_name="native_return",
        inputs=(SharedBaseRef("close"),),
        params={"periods": 1},
        scope="stock",
    )
    date_kernel = StandardDateKernel(
        operation="aggregate", input_name="native_return", output_name="date_mean", aggregate="mean"
    )
    graph.add(
        node_id="native_date_mean",
        operation_id="extension:date_mean",
        output_name="date_mean",
        inputs=(returns,),
        scope="date",
        custom_kernel=SharedArrayBatchKernel(
            "native-date-mean",
            (returns,),
            ("date_mean",),
            lambda values, rows: date_kernel.execute(SharedArrayPanelView(values, rows)).columns,
            source_hash="native-date-mean-v1",
        ),
    )
    plan = StrategyPlan.compile(
        module_path="tests.standard_native_graph", strategy=strategy, execution_mode="panel", feature_graph=graph
    )
    descriptor = SimpleNamespace(plan=plan, strategy=strategy, advanced=SimpleNamespace(cross_section_specs=()))
    sequential = _run(strategy, descriptor, panel)
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="test-native") as executor:
        parallel = _run(strategy, descriptor, panel, executor=executor, workers=3)
    for name in sequential.column_store.names:
        assert np.array_equal(sequential.column_store.column(name), parallel.column_store.column(name), equal_nan=True)
    assert np.array_equal(sequential.buy_raw, parallel.buy_raw)
    assert np.array_equal(sequential.sell_raw, parallel.sell_raw)


def test_signal_wave_partition_and_kernel_validation_edges() -> None:
    dates = pd.bdate_range("2023-01-03", periods=4)
    frame = (
        pd.DataFrame(
            [
                {
                    "trade_date": date,
                    "stock_code": f"{300100 + stock_index:06d}.SZ",
                    "close": float(stock_index + date_index + 1),
                }
                for stock_index in range(3)
                for date_index, date in enumerate(dates)
            ]
        )
        .sort_values(["stock_code", "trade_date"], kind="mergesort")
        .reset_index(drop=True)
    )
    panel = PricePanel.from_frame(frame)
    assert [part.tolist() for part in _row_ranges(0, 3)] == [[]]
    assert sum(len(part) for part in _row_ranges(panel.row_count, 3)) == panel.row_count
    assert sum(len(part) for part in _date_row_ranges(panel, 2)) == panel.row_count

    class _Signal:
        scope = "row"

        def execute(self, view):
            return SignalBatch(
                buy_raw=np.zeros(view.row_count, dtype=bool),
                sell_raw=np.zeros(view.row_count, dtype=bool),
                columns={"score": np.ones(view.row_count)},
            )

    buy, sell, signal_columns = _invoke_signal_kernel(panel, ColumnStore(panel), _Signal(), np.arange(panel.row_count))
    assert buy.dtype == bool and sell.dtype == bool
    assert signal_columns["score"].shape == (panel.row_count,)

    class _BadSignal:
        def execute(self, view):
            return SignalBatch(
                buy_raw=np.zeros(view.row_count, dtype=int), sell_raw=np.zeros(view.row_count, dtype=bool), columns={}
            )

    with pytest.raises(DataValidationError, match="masks"):
        _invoke_signal_kernel(panel, ColumnStore(panel), _BadSignal(), np.arange(panel.row_count))
