from __future__ import annotations

from collections.abc import Callable

import pandas as pd
import pytest

from strategies.api import create_template_runtime


pytestmark = pytest.mark.unit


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


def _runtime(
    signal_hook: Callable,
    feature_source_hook: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
):
    def _feature_sources(df: pd.DataFrame) -> pd.DataFrame:
        return df.loc[:, ["trade_date", "stock_code"]].copy()

    def _timing(df: pd.DataFrame) -> pd.Series:
        return pd.Series(True, index=df.index)

    return create_template_runtime(
        strategy_meta={"sort_spec": ["-score"]},
        build_signal_frame=signal_hook,
        build_panel_feature_sources=feature_source_hook or _feature_sources,
        build_index_timing_signal=_timing,
        build_board_timing_signal=_timing,
    )


def _conditions(out: pd.DataFrame):
    condition = pd.Series(False, index=out.index)
    out["score"] = 0.0
    return condition, condition, out


def test_template_runtime_accepts_feature_columns_without_mutating_prices() -> None:
    def _hook(df: pd.DataFrame):
        df["feature"] = df["close"].pct_change()
        return _conditions(df)

    out = _runtime(_hook).build_panel_signals(_frame())

    assert len(out) == 4
    assert "feature" in out.columns


def test_template_runtime_rejects_dropped_price_rows() -> None:
    def _hook(df: pd.DataFrame):
        return _conditions(df.iloc[[0, 2]].copy())

    with pytest.raises(ValueError, match="preserve input row count"):
        _runtime(_hook).build_panel_signals(_frame())


def test_template_runtime_rejects_rewritten_ohlcv() -> None:
    def _hook(df: pd.DataFrame):
        df["close"] = 999.0
        return _conditions(df)

    with pytest.raises(ValueError, match="preserve input OHLCV"):
        _runtime(_hook).build_panel_signals(_frame())


def test_template_runtime_rejects_market_feature_row_filtering() -> None:
    def _signals(df: pd.DataFrame):
        return _conditions(df)

    def _feature_sources(df: pd.DataFrame) -> pd.DataFrame:
        return df.loc[df.index[:-1], ["trade_date", "stock_code"]].copy()

    with pytest.raises(ValueError, match="preserve input row count"):
        _runtime(_signals, _feature_sources).build_panel_features(_frame())


def test_template_runtime_strategy_class_has_only_panel_signal_contract() -> None:
    strategy = _runtime(_conditions).create_strategy_class()()

    assert callable(strategy.build_panel_features)
    assert callable(strategy.build_panel_signals)
    assert not hasattr(strategy, "trade_function")
    assert not hasattr(strategy, "build_market_features")
