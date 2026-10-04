"""Exact contracts for migrated native strategy feature profiles."""

from __future__ import annotations

import importlib

import numpy as np
import pandas as pd
import pytest

from backtest.panel_native import ColumnStore, PanelView, PricePanel
from core.exceptions import DataValidationError
from strategies import native_feature_runtime as runtime
from strategies.native_kernels import StandardStockKernel
from web.strategy_features import cross_section_profiles as cross_profiles
from web.strategy_features import profiles
from web.strategy_features.bulk_profiles import build_bulk_rsi_signals

_BULK_STRATEGIES = ("bulk_0215_rsi_reclaim", "bulk_0312_rsi_reclaim", "bulk_0315_rsi_reclaim", "bulk_0316_rsi_reclaim")


def _panel_frame() -> pd.DataFrame:
    dates = pd.bdate_range("2025-01-02", periods=96)
    rows = []
    for stock_index, code in enumerate(("300001.SZ", "600001.SH")):
        step = np.arange(len(dates), dtype=float)
        close = 10.0 + stock_index + step * 0.02 + np.sin(step / 5.0) * 0.1
        rows.extend(
            {
                "trade_date": date,
                "stock_code": code,
                "open": value * 0.995,
                "high": value * 1.01,
                "low": value * 0.985,
                "close": value,
                "volume": 100_000.0 + stock_index * 1_000.0 + index * 10.0,
                "amount": value * 100.0,
            }
            for index, (date, value) in enumerate(zip(dates, close, strict=True))
        )
    return pd.DataFrame(rows)


def _long_panel_frame() -> pd.DataFrame:
    dates = pd.bdate_range("2024-01-02", periods=145)
    rows = []
    for stock_index, code in enumerate(("000001.SZ", "300001.SZ", "600001.SH")):
        step = np.arange(len(dates), dtype=float)
        close = 10.0 + stock_index + step * (0.025 + stock_index * 0.003)
        close += np.sin(step / 6.0) * 0.12
        if stock_index == 1:
            close[70] *= 1.12
        open_ = close * (0.998 + 0.001 * np.cos(step / 4.0))
        high = close * 1.005
        low = close * 0.98
        volume = 100_000.0 + stock_index * 3_000.0 + step * 20.0
        amount = 5_000.0 + stock_index * 100.0 + step * 2.0
        rows.extend(
            {
                "trade_date": date,
                "stock_code": code,
                "open": open_value,
                "high": high_value,
                "low": low_value,
                "close": close_value,
                "volume": volume_value,
                "amount": amount_value,
            }
            for date, open_value, high_value, low_value, close_value, volume_value, amount_value in zip(
                dates, open_, high, low, close, volume, amount, strict=True
            )
        )
    return pd.DataFrame(rows)


def _panel_view(frame: pd.DataFrame) -> tuple[PricePanel, PanelView, ColumnStore]:
    panel = PricePanel.from_frame(frame)
    store = ColumnStore(panel)
    return panel, PanelView(panel, store), store


def _panel_values(frame: pd.DataFrame) -> tuple[dict[str, np.ndarray], np.ndarray]:
    panel, view, _ = _panel_view(frame)
    values = {
        name: np.asarray(view.column(name))
        for name in ("stock_code", "open", "high", "low", "close", "volume", "amount")
    }
    return values, np.asarray(panel.index.stock_id_by_row, dtype=np.int64)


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
        actual = cross_profiles._date_stat(values, date_ids, operation=operation)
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
    np.testing.assert_array_equal(
        cross_profiles._repeat_by_date(date_ids, daily), [daily.get(int(date_id), np.nan) for date_id in date_ids]
    )


def test_standard_profile_only_computes_requested_dependencies(monkeypatch) -> None:
    values, stock_ids = _panel_values(_long_panel_frame())
    calls = []
    original = profiles.stock_pct_change

    def pct_change(values, ids, periods=1):
        calls.append(periods)
        return original(values, ids, periods)

    def unexpected_rolling(*args, **kwargs):
        pytest.fail("a return-only profile must not compute rolling indicators")

    monkeypatch.setattr(profiles, "stock_pct_change", pct_change)
    monkeypatch.setattr(profiles, "stock_rolling", unexpected_rolling)
    actual = profiles._standard_ohlcv_features(
        values, stock_ids, output_names=("ret_1", "mf_ret_1"), source_profile="none", range_denominator="close"
    )
    assert calls == [1]
    np.testing.assert_array_equal(actual["ret_1"], actual["mf_ret_1"])


@pytest.mark.parametrize("strategy_name", _BULK_STRATEGIES)
def test_bulk_native_feature_profile_matches_pandas_oracle(strategy_name: str) -> None:
    module = importlib.import_module(f"web.strategy_library.{strategy_name}.strategy")
    frame = _panel_frame()
    panel = PricePanel.from_frame(frame)
    old = module._build_panel_frame(frame.copy())[2]
    native = module.FEATURE_GRAPH.topological_nodes()[0].kernel.execute(PanelView(panel, ColumnStore(panel))).columns

    assert tuple(native) == module.FEATURE_GRAPH.topological_nodes()[0].output_names
    for name, values in native.items():
        expected = old[name].to_numpy(dtype=float)
        actual = np.asarray(values, dtype=float)
        assert np.array_equal(actual, expected, equal_nan=True), name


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


@pytest.mark.parametrize(
    ("source_profile", "output_names"),
    (
        ("none", profiles.COMMON_2021_OUTPUTS),
        ("opening", profiles.COMMON_2021_OPENING_OUTPUTS),
        ("acceptance", profiles.ACCEPTANCE_OUTPUTS),
        ("growth", profiles.ACCEPTANCE_OUTPUTS),
        ("momentum", profiles.TREND_MOMENTUM_OUTPUTS),
        ("fresh", profiles.FRESH_OUTPUTS),
    ),
)
def test_standard_native_profiles_materialize_all_declared_outputs(
    source_profile: str, output_names: tuple[str, ...]
) -> None:
    frame = _long_panel_frame()
    _, view, _ = _panel_view(frame)
    graph = profiles.make_standard_ohlcv_feature_graph(
        kernel_id=f"standard_{source_profile}", output_names=output_names, source_profile=source_profile, lookback=20
    )
    node = graph.topological_nodes()[0]
    batch = node.kernel.execute(view)
    assert tuple(batch.columns) == output_names
    assert all(np.asarray(values).shape == (len(frame),) for values in batch.columns.values())
    if source_profile == "growth":
        codes = np.asarray(view.column("stock_code")).astype(str)
        assert np.isnan(batch.columns["mf_growth_is_up"][codes == "000001.SZ"]).all()
        assert np.isfinite(batch.columns["mf_growth_is_up"][codes == "300001.SZ"]).any()


def test_shock_and_post_burst_profiles_execute_specialized_branches() -> None:
    frame = _long_panel_frame()
    _, view, _ = _panel_view(frame)
    shock = profiles.make_shock_feature_graph(kernel_id="shock_profile")
    post_burst = profiles.make_post_burst_feature_graph(kernel_id="post_burst_profile")
    shock_batch = shock.topological_nodes()[0].kernel.execute(view)
    post_burst_batch = post_burst.topological_nodes()[0].kernel.execute(view)
    assert tuple(shock_batch.columns) == profiles.SHOCK_OUTPUTS
    assert tuple(post_burst_batch.columns) == profiles.POST_BURST_OUTPUTS
    assert np.isfinite(shock_batch.columns["score"]).any()
    assert np.any(post_burst_batch.columns["burst_seed"] > 0.0)
    assert np.any(post_burst_batch.columns["burst_seed"] == 0.0)


def test_bulk_rsi_signal_stage_validates_and_finalizes_signals() -> None:
    frame = pd.DataFrame(
        {
            "stock_code": ["000001.SZ"] * 4 + ["000002.SZ"] * 4,
            "open": [10.0] * 8,
            "close": [10.0, 10.1, 10.2, 10.3, 20.0, 20.1, 20.2, 20.3],
            "em": [10.0] * 8,
            "es": [10.0] * 8,
            "rf": [45.0, 55.0, 55.0, 40.0, 45.0, 55.0, 55.0, 40.0],
            "rs": [50.0] * 8,
            "r5": [0.0] * 8,
            "ls": [0.01] * 8,
            "vr": [1.0] * 8,
            "r1": [0.0] * 8,
            "score": [0.0] * 8,
        }
    )
    buy, sell, result = build_bulk_rsi_signals(frame, fast_span=3, rsi_entry=50.0, rsi_exit=70.0, holding_period=2)
    assert buy.dtype == bool
    assert sell.dtype == bool
    assert buy.tolist() == [False, True, False, False, False, True, False, False]
    assert len(result) == len(frame)
    with pytest.raises(ValueError, match="missing columns"):
        build_bulk_rsi_signals(frame.drop(columns=["em"]), fast_span=3, rsi_entry=50.0, rsi_exit=70.0, holding_period=2)


@pytest.mark.parametrize(
    ("family", "factory", "stock_outputs", "date_outputs"),
    (
        (
            "breadth_rotation",
            cross_profiles.make_breadth_rotation_feature_graph,
            cross_profiles.BREADTH_ROTATION_STOCK_OUTPUTS,
            cross_profiles.BREADTH_ROTATION_DATE_OUTPUTS,
        ),
        (
            "acceleration",
            cross_profiles.make_acceleration_feature_graph,
            cross_profiles.ACCELERATION_STOCK_OUTPUTS,
            cross_profiles.ACCELERATION_DATE_OUTPUTS,
        ),
        (
            "intraday",
            cross_profiles.make_intraday_feature_graph,
            cross_profiles.INTRADAY_STOCK_OUTPUTS,
            cross_profiles.INTRADAY_DATE_OUTPUTS,
        ),
        (
            "trend_repair",
            cross_profiles.make_trend_repair_feature_graph,
            cross_profiles.TREND_REPAIR_STOCK_OUTPUTS,
            cross_profiles.TREND_REPAIR_DATE_OUTPUTS,
        ),
        (
            "compression",
            cross_profiles.make_compression_feature_graph,
            cross_profiles.COMPRESSION_STOCK_OUTPUTS,
            cross_profiles.COMPRESSION_OUTPUTS,
        ),
    ),
)
def test_cross_section_profiles_execute_stock_and_date_waves(
    family: str, factory, stock_outputs: tuple[str, ...], date_outputs: tuple[str, ...]
) -> None:
    frame = _long_panel_frame()
    panel, view, store = _panel_view(frame)
    graph = factory(kernel_id=f"{family}_profile")
    nodes = graph.topological_nodes()
    assert [node.scope for node in nodes] == ["stock", "date"]
    stock_batch = nodes[0].kernel.execute(view)
    assert tuple(stock_batch.columns) == stock_outputs
    for name, values in stock_batch.columns.items():
        store.register(name, np.asarray(values).copy(), owner=f"test:{family}")
    date_batch = nodes[1].kernel.execute(PanelView(panel, store))
    assert tuple(date_batch.columns) == date_outputs
    assert all(np.asarray(values).shape == (len(frame),) for values in date_batch.columns.values())


def test_cross_section_helpers_cover_statistics_ranking_and_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    values = np.asarray([np.nan, 1.0, 1.0, -1.0, 0.5], dtype=float)
    date_ids = np.asarray([0, 0, 0, 1, 1], dtype=np.int64)
    assert cross_profiles._date_stat(values, date_ids, operation="positive_ratio")[0] == pytest.approx(2.0 / 3.0)  # noqa: SLF001
    assert cross_profiles._date_stat(values, date_ids, operation="threshold_ratio", threshold=0.25)[1] == pytest.approx(
        0.5
    )  # noqa: SLF001
    assert cross_profiles._date_stat(values, date_ids, operation="below_ratio", threshold=0.0)[1] == pytest.approx(0.5)  # noqa: SLF001
    assert cross_profiles._date_stat(values, date_ids, operation="median")[0] == pytest.approx(1.0)  # noqa: SLF001
    assert np.isnan(cross_profiles._date_stat(np.asarray([np.nan]), np.asarray([0]), operation="std")[0])  # noqa: SLF001
    assert cross_profiles._date_stat(values, date_ids, operation="other")[1] == pytest.approx(-0.25)  # noqa: SLF001
    with pytest.raises(ValueError, match="threshold_ratio"):
        cross_profiles._date_stat(values, date_ids, operation="threshold_ratio")  # noqa: SLF001
    with pytest.raises(ValueError, match="below_ratio"):
        cross_profiles._date_stat(values, date_ids, operation="below_ratio")  # noqa: SLF001

    prior = cross_profiles._date_prior_mean({0: 1.0, 1: 2.0, 2: 3.0}, np.asarray([0, 1, 2]), 2)  # noqa: SLF001
    assert np.isnan(prior[0]) and np.isnan(prior[1]) and prior[2] == pytest.approx(1.5)
    ranks = cross_profiles._date_rank(  # noqa: SLF001
        np.asarray([np.nan, 2.0, 2.0, 1.0, np.nan]), date_ids
    )
    assert np.isnan(ranks[0]) and ranks[1] == ranks[2] == pytest.approx(0.75)
    assert np.isnan(ranks[4])
    with pytest.raises(ValueError, match="unsupported native date"):
        cross_profiles._date_state_features({}, np.asarray([], dtype=np.int64), family="unknown", output_names=())  # noqa: SLF001
    values, stock_ids = _panel_values(_panel_frame())
    monkeypatch.setattr(cross_profiles, "_STANDARD_FEATURE_BUILDER", None)  # noqa: SLF001
    with pytest.raises(RuntimeError, match="not configured"):
        cross_profiles._cross_section_stock_features(  # noqa: SLF001
            values, stock_ids, output_names=(), family="unknown"
        )
    monkeypatch.setattr(cross_profiles, "_STANDARD_FEATURE_BUILDER", profiles._standard_ohlcv_features)  # noqa: SLF001
    with pytest.raises(ValueError, match="unsupported native stock"):
        cross_profiles._cross_section_stock_features(  # noqa: SLF001
            values, stock_ids, output_names=(), family="unknown"
        )


def test_native_feature_graph_template_runs_oracle_graph_and_signal_contract() -> None:
    from strategies.templates import native_feature_graph_template as template

    frame = _long_panel_frame()
    panel, view, store = _panel_view(frame)
    oracle = template._compute_panel_features(frame)  # noqa: SLF001
    assert tuple(oracle.columns) == ("trade_date", "stock_code", "ret_20", "ma_20")

    strategy = template.Strategy()
    feature_batch = strategy.compute_features(view)
    assert tuple(feature_batch.columns) == ("ret_20", "ma_20")
    store.register_features(feature_batch)
    signal_batch = strategy.compute_signals(PanelView(panel, store))
    assert signal_batch.buy_raw.dtype == bool
    assert signal_batch.sell_raw.dtype == bool
    assert signal_batch.columns["candidate_priority"].shape == (panel.row_count,)

    for node in template.FEATURE_GRAPH.topological_nodes():
        batch = node.kernel.execute(PanelView(panel, store))
        assert tuple(batch.columns) == node.output_names
