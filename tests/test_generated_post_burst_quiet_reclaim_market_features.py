from __future__ import annotations

import numpy as np
import pandas as pd

from backtest.market_rank import (
    attach_market_rank_columns,
    build_market_rank_store,
    build_market_rank_store_from_feature_panel,
)
from core.strategy_spec import get_strategy_spec
from strategy_library.generated.codex_post_burst_quiet_reclaim import (
    MARKET_FEATURE_SOURCE_COLUMNS,
    Strategy,
    build_panel_features,
    build_panel_signals,
    trade_function,
)


BREADTH_COLUMNS = ("pos_ratio", "strong_ratio", "limit_ratio", "median_ret_5", "median_ret_20")


def _panel_fixture() -> pd.DataFrame:
    dates = pd.date_range("2024-01-02", periods=150, freq="D")
    rows: list[dict[str, object]] = []
    for code, base, drift, wave, vol_base in (
        ("300001.SZ", 10.0, 0.045, 0.18, 1_000_000.0),
        ("688001.SH", 20.0, 0.030, -0.12, 1_500_000.0),
        ("600000.SH", 15.0, 0.020, 0.08, 2_000_000.0),
    ):
        for idx, trade_date in enumerate(dates):
            close = base + idx * drift + np.sin(idx / 5.0) * wave
            open_price = close * (0.995 + (idx % 5) * 0.001)
            high = max(open_price, close) * (1.010 + (idx % 3) * 0.001)
            low = min(open_price, close) * (0.990 - (idx % 4) * 0.001)
            rows.append(
                {
                    "trade_date": trade_date,
                    "stock_code": code,
                    "open": open_price,
                    "high": high,
                    "low": low,
                    "close": close,
                    "volume": vol_base + idx * 1000.0,
                    "amount": (vol_base + idx * 1000.0) * close / 1000.0,
                }
            )
    return pd.DataFrame(rows)


def _price_cache(panel: pd.DataFrame) -> dict[str, pd.DataFrame]:
    return {
        str(code): group.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        for code, group in panel.groupby("stock_code", sort=False)
    }


def _assert_breadth_matches_panel(store, panel_features: pd.DataFrame, raw_panel: pd.DataFrame) -> None:
    for code, raw in _price_cache(raw_panel).items():
        injected = attach_market_rank_columns(raw, stock_code=code, rank_store=store)
        expected = (
            panel_features.loc[panel_features["stock_code"].eq(code), ["trade_date", *BREADTH_COLUMNS]]
            .sort_values("trade_date", kind="mergesort")
            .reset_index(drop=True)
        )
        actual = injected.loc[:, ["trade_date", *BREADTH_COLUMNS]].reset_index(drop=True)
        pd.testing.assert_series_equal(actual["trade_date"], expected["trade_date"], check_names=False)
        for col in BREADTH_COLUMNS:
            np.testing.assert_allclose(
                actual[col].to_numpy(dtype=float),
                expected[col].to_numpy(dtype=float),
                rtol=1e-12,
                atol=1e-12,
                equal_nan=True,
            )


def test_post_burst_market_aggregate_store_matches_panel_breadth_from_feature_panel() -> None:
    panel = _panel_fixture()
    panel_features = build_panel_features(panel)
    spec = get_strategy_spec(module=Strategy)

    store = build_market_rank_store_from_feature_panel(
        feature_panel=panel_features,
        stock_code_list=tuple(_price_cache(panel).keys()),
        spec=spec,
    )

    assert store is not None
    assert tuple(spec.feature_col for spec in store.rank_specs) == ("pbqr_score_xs", "burst_score_xs")
    assert store.rank_output_cols == (
        "pbqr_rank",
        "pbqr_pct_rank",
        "pbqr_rank_count",
        "burst_rank",
        "burst_pct_rank",
        "burst_rank_count",
    )
    assert store.aggregate_output_cols == BREADTH_COLUMNS
    for col in MARKET_FEATURE_SOURCE_COLUMNS:
        assert col in panel_features.columns
    _assert_breadth_matches_panel(store, panel_features, panel)


def test_post_burst_source_off_market_aggregate_store_matches_panel_breadth() -> None:
    panel = _panel_fixture()
    panel_features = build_panel_features(panel)
    spec = get_strategy_spec(module=Strategy)

    store = build_market_rank_store(
        stock_code_list=tuple(_price_cache(panel).keys()),
        start_time_read="20240102",
        end_time_read="20240530",
        strategy=Strategy,
        spec=spec,
        cfg=None,
        price_cache=_price_cache(panel),
    )

    assert store is not None
    _assert_breadth_matches_panel(store, panel_features, panel)


def test_post_burst_panel_signals_match_single_stock_with_injected_breadth() -> None:
    panel = _panel_fixture()
    panel_features = build_panel_features(panel)
    panel_signals = build_panel_signals(panel_features)
    spec = get_strategy_spec(module=Strategy)
    store = build_market_rank_store_from_feature_panel(
        feature_panel=panel_features,
        stock_code_list=tuple(_price_cache(panel).keys()),
        spec=spec,
    )

    for code, raw in _price_cache(panel).items():
        injected = attach_market_rank_columns(raw, stock_code=code, rank_store=store)
        expected = (
            panel_signals.loc[
                panel_signals["stock_code"].eq(code),
                ["trade_date", "buy_signal_raw", "sell_signal_raw", "score"],
            ]
            .sort_values("trade_date", kind="mergesort")
            .reset_index(drop=True)
        )
        actual = trade_function(injected).loc[:, ["trade_date", "buy_signal_raw", "sell_signal_raw", "score"]]
        pd.testing.assert_series_equal(actual["trade_date"], expected["trade_date"], check_names=False)
        assert actual["buy_signal_raw"].tolist() == expected["buy_signal_raw"].tolist()
        assert actual["sell_signal_raw"].tolist() == expected["sell_signal_raw"].tolist()
        np.testing.assert_allclose(
            actual["score"].to_numpy(dtype=float),
            expected["score"].to_numpy(dtype=float),
            rtol=1e-12,
            atol=1e-12,
            equal_nan=True,
        )
