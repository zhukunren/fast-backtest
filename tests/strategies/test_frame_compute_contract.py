from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import numpy as np
import pandas as pd
import pytest

from backtest.panel_native import ColumnStore, PanelView, PricePanel
from core.exceptions import StrategyError
from strategies.frame_compute import _isolated_builder_frame, compute_feature_batch, compute_signal_batch

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("initial", [False, True])
def test_overlapping_builders_keep_isolation_until_last_exit(initial: bool) -> None:
    first_in, second_in, first_out = Event(), Event(), Event()
    source = pd.DataFrame({"value": [1.0, 2.0]})

    def first() -> None:
        with _isolated_builder_frame(source):
            first_in.set()
            assert second_in.wait(5)
        first_out.set()

    def second() -> None:
        assert first_in.wait(5)
        with _isolated_builder_frame(source) as isolated:
            second_in.set()
            assert first_out.wait(5)
            assert pd.get_option("mode.copy_on_write") is True
            isolated.loc[0, "value"] = 99.0
            assert source.loc[0, "value"] == 1.0

    with pd.option_context("mode.copy_on_write", initial):
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(first), executor.submit(second)]
            for future in futures:
                future.result(timeout=10)
        assert pd.get_option("mode.copy_on_write") is initial


def test_nested_builder_exception_restores_copy_on_write() -> None:
    source = pd.DataFrame({"value": [1.0]})
    with pd.option_context("mode.copy_on_write", False):
        with _isolated_builder_frame(source):
            with pytest.raises(RuntimeError, match="builder failure"):
                with _isolated_builder_frame(source):
                    raise RuntimeError("builder failure")
            assert pd.get_option("mode.copy_on_write") is True
        assert pd.get_option("mode.copy_on_write") is False


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.date_range("2024-01-02", periods=4),
            "stock_code": ["000001.SZ"] * 4,
            "open": [10.0, 10.5, 11.0, 11.5],
            "high": [10.2, 10.7, 11.2, 11.7],
            "low": [9.8, 10.3, 10.8, 11.3],
            "close": [10.1, 10.6, 11.1, 11.6],
            "volume": [1000.0, 1100.0, 1200.0, 1300.0],
        }
    )


def _panel_frame() -> pd.DataFrame:
    first = _frame()
    second = first.copy()
    second["stock_code"] = "000002.SZ"
    second["close"] = second["close"] + 20.0
    second["open"] = second["open"] + 20.0
    second["high"] = second["high"] + 20.0
    second["low"] = second["low"] + 20.0
    return pd.concat([first, second], ignore_index=True)


def _view() -> tuple[PanelView, ColumnStore]:
    panel = PricePanel.from_frame(_frame())
    store = ColumnStore(panel)
    return PanelView(panel, store), store


def _panel_view() -> tuple[PanelView, ColumnStore]:
    panel = PricePanel.from_frame(_panel_frame())
    store = ColumnStore(panel)
    return PanelView(panel, store), store


def _conditions(out: pd.DataFrame):
    condition = pd.Series(False, index=out.index, dtype=bool)
    out["score"] = 0.0
    return condition, condition, out


def _signals(hook: Callable[[pd.DataFrame], object]):
    view, store = _view()
    batch = compute_signal_batch(view, hook)
    return store.register_signals(batch), batch


def test_frame_compute_accepts_feature_columns_without_mutating_prices() -> None:
    def hook(df: pd.DataFrame):
        df["feature"] = df["close"].pct_change()
        return _conditions(df)

    (_buy, _sell), batch = _signals(hook)

    assert len(batch.columns["feature"]) == 4


def test_frame_compute_rejects_dropped_price_rows() -> None:
    def hook(df: pd.DataFrame):
        return _conditions(df.iloc[[0, 2]].copy())

    with pytest.raises(StrategyError, match="preserve row count"):
        _signals(hook)


def test_frame_compute_rejects_rewritten_ohlcv() -> None:
    def hook(df: pd.DataFrame):
        df["close"] = 999.0
        return _conditions(df)

    with pytest.raises(StrategyError, match="changed input column 'close'"):
        _signals(hook)


def test_frame_compute_rejects_feature_row_filtering() -> None:
    def feature_sources(df: pd.DataFrame) -> pd.DataFrame:
        return df.loc[df.index[:-1], ["trade_date", "stock_code"]].copy()

    view, _store = _view()
    with pytest.raises(StrategyError, match="preserve row count"):
        compute_feature_batch(view, feature_sources, strategy_meta={"sort_spec": ["-score"]})


def test_feature_builder_runs_once_and_returns_panel_aligned_values() -> None:
    view, _store = _panel_view()
    calls: list[tuple[int, tuple[str, ...]]] = []

    def builder(frame: pd.DataFrame) -> pd.DataFrame:
        calls.append((len(frame), tuple(frame["stock_code"].unique())))
        out = frame.copy()
        out["panel_feature"] = np.arange(len(out), dtype="float64")
        return out

    batch = compute_feature_batch(view, builder, strategy_meta={})

    assert calls == [(view.row_count, ("000001.SZ", "000002.SZ"))]
    np.testing.assert_array_equal(batch.columns["panel_feature"], np.arange(view.row_count, dtype="float64"))


def test_signal_builder_runs_once_and_preserves_row_alignment() -> None:
    view, store = _panel_view()
    calls: list[int] = []

    def builder(frame: pd.DataFrame):
        calls.append(len(frame))
        out = frame.copy()
        out["score"] = out["close"].to_numpy(copy=False)
        buy = out["stock_code"].eq("000002.SZ")
        sell = pd.Series(False, index=out.index, dtype=bool)
        return buy, sell, out

    batch = compute_signal_batch(view, builder)
    buy, sell = store.register_signals(batch)

    assert calls == [view.row_count]
    assert buy.tolist() == [False] * 4 + [True] * 4
    assert not sell.any()
    np.testing.assert_array_equal(batch.columns["score"], view.column("close"))


def test_panel_builder_rejects_rewritten_price_columns() -> None:
    view, _store = _panel_view()
    original_close = view.column("close").copy()

    def builder(frame: pd.DataFrame) -> pd.DataFrame:
        frame["close"] = 0.0
        return frame

    with pytest.raises(StrategyError, match="changed input column 'close'"):
        compute_feature_batch(view, builder, strategy_meta={})

    np.testing.assert_array_equal(view.column("close"), original_close)


def test_panel_formula_grouping_resets_at_each_stock_boundary() -> None:
    """The one-call contract must not make ordinary time-series formulas bleed rows."""
    view, _store = _panel_view()
    calls: list[int] = []

    def builder(frame: pd.DataFrame) -> pd.DataFrame:
        calls.append(len(frame))
        out = frame.copy()
        codes = out["stock_code"]
        out["grouped_ret"] = out["close"].groupby(codes, sort=False).pct_change()
        out["grouped_prev"] = out["close"].groupby(codes, sort=False).shift(1)
        return out

    batch = compute_feature_batch(view, builder, strategy_meta={})

    assert calls == [view.row_count]
    grouped_ret = batch.columns["grouped_ret"]
    grouped_prev = batch.columns["grouped_prev"]
    assert np.isnan(grouped_ret[[0, 4]]).all()
    np.testing.assert_allclose(grouped_prev[[1, 5]], [10.1, 30.1])


@pytest.mark.parametrize("legacy_column", ["direction", "buy_signal_raw"])
def test_panel_signals_reject_legacy_dataframe_results(legacy_column) -> None:
    def builder(frame):
        out = frame.copy()
        if legacy_column == "direction":
            out["direction"] = "buy"
        else:
            out["buy_signal_raw"] = True
            out["sell_signal_raw"] = False
        return out

    with pytest.raises(StrategyError, match=r"must return \(buy_cond, sell_cond, frame\)"):
        _signals(builder)


@pytest.mark.parametrize("buy,sell", [(None, None), (None, True), (True, None)])
def test_panel_signals_require_both_explicit_conditions(buy, sell) -> None:
    with pytest.raises(StrategyError, match="both buy and sell conditions"):
        _signals(lambda frame: (buy, sell, frame))
