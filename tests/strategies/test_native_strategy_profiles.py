"""Numerical and graph contracts for the live native feature runtime."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backtest.panel_native import ColumnStore, PanelView, PricePanel
from core.exceptions import DataValidationError
from core.numerics.date_reduction import DateReductionExecutor
from strategies import native_feature_runtime as runtime
from strategies.native_kernels import StandardStockKernel
from tests.support.panel_native_fixtures import date_statistic_oracle
from tests.support.panel_native_fixtures import strategy_contract_panel as _panel_frame


def _panel_view(frame: pd.DataFrame) -> tuple[PricePanel, PanelView, ColumnStore]:
    panel = PricePanel.from_frame(frame)
    store = ColumnStore(panel)
    return panel, PanelView(panel, store), store


@pytest.mark.parametrize("level,step", [(1e8, 1.0), (10.0, 1e-7), (10.0, 0.01)])
def test_rolling_std_preserves_small_variation_at_large_offsets(level, step) -> None:
    values = level + np.arange(1.0, 61.0) * step
    values[17:20] = np.nan
    values[35:] = level
    stock_ids = np.repeat(np.arange(2, dtype=np.int64), 30)
    expected = np.concatenate(
        [pd.Series(values[start : start + 30]).rolling(5, min_periods=2).std().to_numpy() for start in (0, 30)]
    )
    actual = runtime.stock_rolling(values, stock_ids, 5, min_periods=2, mode="std")
    np.testing.assert_allclose(actual, expected, rtol=1e-7, atol=step * 1e-7, equal_nan=True)

    frame = pd.DataFrame(
        {
            "stock_code": np.repeat(["000001.SZ", "000002.SZ"], 30),
            "trade_date": np.tile(pd.bdate_range("2025-01-02", periods=30), 2),
            "close": values,
        }
    )
    _, view, _ = _panel_view(frame)
    kernel = StandardStockKernel("rolling_std", ("close",), "std", window=5, min_periods=2)
    np.testing.assert_array_equal(kernel.execute(view).columns["std"], actual)


@pytest.mark.parametrize(
    "date_ids", [np.asarray([2, 2, 5, 5, 9, 9]), np.asarray([9, 2, 5, 2, 9, 5]), np.asarray([], dtype=np.int64)]
)
def test_date_helpers_preserve_group_order_and_missing_values(date_ids) -> None:
    values = np.asarray([np.nan, 2.0, 2.0, np.inf, -1.0, 0.5])[: len(date_ids)]
    for operation in ("mean", "median", "std", "positive_ratio"):
        executor = DateReductionExecutor({"value": values}, date_ids, date_statistic_oracle)
        actual = executor.execute((("value", "value", operation, None),))[0]["value"]
        for date_id in np.unique(date_ids):
            sample = values[date_ids == date_id]
            finite = sample[np.isfinite(sample)]
            expected = (
                np.mean(sample > 0.0)
                if operation == "positive_ratio"
                else np.nan
                if not len(finite) or (operation == "std" and len(finite) < 2)
                else np.std(finite, ddof=1)
                if operation == "std"
                else np.median(finite)
                if operation == "median"
                else np.mean(finite)
            )
            np.testing.assert_equal(actual[int(date_id)], expected)
    daily = {2: 2.0, 9: 9.0}
    np.testing.assert_array_equal(executor.broadcast(daily), [daily.get(int(date_id), np.nan) for date_id in date_ids])


def test_native_stock_primitives_cover_numba_and_fallback_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    values = np.asarray([1.0, 2.0, np.nan, 4.0, 10.0, 11.0, 13.0], dtype=float)
    stock_ids = np.asarray([0, 0, 0, 0, 1, 1, 1], dtype=np.int64)

    starts, stops = runtime._stock_boundaries(np.empty(0, dtype=np.int64))  # noqa: SLF001
    assert starts.size == 0 and stops.size == 0
    functions = runtime._numba_ops()  # noqa: SLF001
    if functions is not None:
        functions[0].py_func(values, stock_ids, -1)
        functions[0].py_func(values, stock_ids, 1)
        for mode in range(5):
            functions[1].py_func(values, stock_ids, 3, 1, mode)
        functions[1].py_func(values, stock_ids, 3, 3, 0)
        functions[2].py_func(values, stock_ids, 3, 1)
        functions[2].py_func(values, stock_ids, 3, 3)
    assert np.isnan(runtime.stock_shift(values, stock_ids, periods=-1)).all()
    for mode in ("mean", "std", "sum", "min", "max"):
        actual = runtime.stock_rolling(values, stock_ids, 3, min_periods=1, mode=mode)
        expected = runtime._fallback_rolling(  # noqa: SLF001
            values, stock_ids, 3, 1, {"mean": 0, "std": 1, "sum": 2, "min": 3, "max": 4}[mode]
        )
        assert np.allclose(actual, expected, equal_nan=True)
    numba_ema = runtime.stock_ema(values, stock_ids, 3, min_periods=1)

    original_numba_ops = runtime._numba_ops  # noqa: SLF001
    monkeypatch.setattr(runtime, "_numba_ops", lambda: None)
    for periods in (0, 1, 10):
        assert np.allclose(
            runtime.stock_shift(values, stock_ids, periods),
            runtime._fallback_shift(values, stock_ids, periods),  # noqa: SLF001
            equal_nan=True,
        )
    for mode in ("mean", "std", "sum", "min", "max"):
        assert np.allclose(
            runtime.stock_rolling(values, stock_ids, 3, min_periods=1, mode=mode),
            runtime._fallback_rolling(  # noqa: SLF001
                values, stock_ids, 3, 1, {"mean": 0, "std": 1, "sum": 2, "min": 3, "max": 4}[mode]
            ),
            equal_nan=True,
        )
    ema = runtime.stock_ema(values, stock_ids, 3, min_periods=1)
    assert ema.shape == values.shape
    assert np.allclose(numba_ema, ema, equal_nan=True)
    assert runtime.stock_rsi(values, stock_ids, 3).shape == values.shape
    assert np.isnan(runtime.safe_divide([1.0, 2.0], [0.0, 2.0])[0])
    assert runtime.finite_clip([-2.0, 0.5, 3.0], -1.0, 1.0).tolist() == [-1.0, 0.5, 1.0]
    assert runtime.finite_clip([1.0, 2.0], None, None).tolist() == [1.0, 2.0]

    with pytest.raises(ValueError, match="rolling window"):
        runtime.stock_rolling(values, stock_ids, 0)
    with pytest.raises(ValueError, match="unsupported rolling"):
        runtime.stock_rolling(values, stock_ids, 3, mode="median")
    with pytest.raises(ValueError, match="EMA"):
        runtime.stock_ema(values, stock_ids, 0)
    monkeypatch.setattr(runtime, "_numba_ops", original_numba_ops)
    monkeypatch.setattr(runtime, "_NUMBA_OPS", None)  # noqa: SLF001
    monkeypatch.setattr(runtime, "_build_numba_ops", lambda: (_ for _ in ()).throw(RuntimeError("disabled")))  # noqa: SLF001
    assert runtime._numba_ops() is None  # noqa: SLF001


def test_native_kernel_contracts_and_graph_factory() -> None:
    frame = _panel_frame()
    panel, view, store = _panel_view(frame)

    def build(values, stock_ids):
        return {"feature": np.arange(len(stock_ids), dtype=float)}

    graph = runtime.make_native_stock_feature_graph(
        kernel_id="contract_stock",
        input_names=("close",),
        output_names=("feature",),
        builder=build,
        lookback=2,
        warmup=1,
    )
    node = graph.topological_nodes()[0]
    batch = node.kernel.execute(view)
    assert node.lookback == 2
    assert node.warmup == 1
    assert batch.columns["feature"].tolist() == list(range(panel.row_count))
    assert node.implementation_hash

    def build_date(values, date_ids):
        return {"date_feature": np.asarray(date_ids, dtype=float)}

    date_kernel = runtime.make_native_date_feature_node(
        kernel_id="contract_date", input_names=("close",), output_names=("date_feature",), builder=build_date, halo=3
    )
    date_batch = date_kernel.execute(PanelView(panel, store))
    assert date_kernel.halo == 3
    assert len(date_batch.columns["date_feature"]) == panel.row_count

    bad_mapping = runtime.NativeStockFeatureKernel(
        kernel_id="bad_mapping", input_names=("close",), output_names=("feature",), builder=lambda values, stock_ids: []
    )
    with pytest.raises(DataValidationError, match="must return a mapping"):
        bad_mapping.execute(view)
    wrong_names = runtime.NativeStockFeatureKernel(
        kernel_id="wrong_names",
        input_names=("close",),
        output_names=("feature",),
        builder=lambda values, stock_ids: {"other": np.zeros(len(stock_ids))},
    )
    with pytest.raises(DataValidationError, match="expected"):
        wrong_names.execute(view)
    wrong_shape = runtime.NativeDateFeatureKernel(
        kernel_id="wrong_shape",
        input_names=("close",),
        output_names=("date_feature",),
        builder=lambda values, date_ids: {"date_feature": np.zeros((len(date_ids), 1))},
    )
    with pytest.raises(DataValidationError, match="must align"):
        wrong_shape.execute(PanelView(panel, store))
    wrong_stock_shape = runtime.NativeStockFeatureKernel(
        kernel_id="wrong_stock_shape",
        input_names=("close",),
        output_names=("feature",),
        builder=lambda values, stock_ids: {"feature": np.zeros((len(stock_ids), 1))},
    )
    with pytest.raises(DataValidationError, match="must align"):
        wrong_stock_shape.execute(view)
    bad_date_mapping = runtime.NativeDateFeatureKernel(
        kernel_id="bad_date_mapping",
        input_names=("close",),
        output_names=("date_feature",),
        builder=lambda values, date_ids: [],
    )
    with pytest.raises(DataValidationError, match="must return a mapping"):
        bad_date_mapping.execute(PanelView(panel, store))
    wrong_date_names = runtime.NativeDateFeatureKernel(
        kernel_id="wrong_date_names",
        input_names=("close",),
        output_names=("date_feature",),
        builder=lambda values, date_ids: {"other": np.zeros(len(date_ids))},
    )
    with pytest.raises(DataValidationError, match="expected"):
        wrong_date_names.execute(PanelView(panel, store))
    assert runtime._builder_hash(object(), "opaque", ())  # noqa: SLF001


def test_date_reductions_preserve_statistics_ranking_and_threshold_errors() -> None:
    values = np.asarray([np.nan, 1.0, 1.0, -1.0, 0.5])
    date_ids = np.asarray([0, 0, 0, 1, 1])
    executor = DateReductionExecutor({"value": values}, date_ids, date_statistic_oracle)
    specifications = tuple(
        (operation, "value", operation, threshold)
        for operation, threshold in (
            ("positive_ratio", None),
            ("threshold_ratio", 0.25),
            ("below_ratio", 0.0),
            ("median", None),
            ("mean", None),
        )
    )
    daily, ranks = executor.execute(specifications, (("rank", "value"),))
    assert daily["positive_ratio"][0] == pytest.approx(2.0 / 3.0)
    assert daily["threshold_ratio"][1] == daily["below_ratio"][1] == pytest.approx(0.5)
    assert daily["median"][0] == 1.0
    assert daily["mean"][1] == -0.25
    assert np.isnan(ranks["rank"][0]) and ranks["rank"][1] == ranks["rank"][2] == 0.75
    for operation in ("threshold_ratio", "below_ratio"):
        with pytest.raises(ValueError, match="threshold"):
            executor.execute((("ratio", "value", operation, None),))
    single_stock = np.zeros(3, dtype=np.int64)
    prior = runtime.stock_rolling(runtime.stock_shift([1.0, 2.0, 3.0], single_stock), single_stock, 2)
    np.testing.assert_array_equal(prior, [np.nan, np.nan, 1.5])
    missing = DateReductionExecutor({"value": np.asarray([np.nan])}, np.asarray([0]), date_statistic_oracle)
    assert np.isnan(missing.execute((("std", "value", "std", None),))[0]["std"][0])


def test_native_feature_graph_template_runs_oracle_graph_and_signal_contract() -> None:
    from strategies.templates import native_feature_graph_template as template

    frame = _panel_frame()
    panel, view, store = _panel_view(frame)
    oracle = template._compute_panel_features(frame)  # noqa: SLF001
    assert tuple(oracle.columns) == ("trade_date", "stock_code", "ret_20", "ma_20")

    strategy = template.Strategy()
    feature_batch = strategy.compute_features(view)
    assert tuple(feature_batch.columns) == ("ret_20", "ma_20")
    for name, actual in feature_batch.columns.items():
        np.testing.assert_array_equal(actual, oracle[name].to_numpy())
    store.register_features(feature_batch)
    signal_batch = strategy.compute_signals(PanelView(panel, store))
    assert signal_batch.buy_raw.dtype == bool
    assert signal_batch.sell_raw.dtype == bool
    assert signal_batch.columns["candidate_priority"].shape == (panel.row_count,)

    for node in template.FEATURE_GRAPH.topological_nodes():
        batch = node.kernel.execute(PanelView(panel, store))
        assert tuple(batch.columns) == node.output_names
