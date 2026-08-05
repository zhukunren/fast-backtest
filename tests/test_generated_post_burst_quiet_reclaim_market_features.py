from __future__ import annotations

import numpy as np
import pandas as pd

from backtest.market_rank import (
    attach_market_rank_columns_to_panel,
    build_market_rank_store_from_feature_panel,
)
from strategies.spec import get_strategy_spec
from strategy_library.generated.codex_post_burst_quiet_reclaim import (
    MARKET_FEATURE_SOURCE_COLUMNS,
    Strategy,
    build_panel_features,
    build_panel_signals,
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
            volume = vol_base + idx * 1000.0
            rows.append(
                {
                    "trade_date": trade_date,
                    "stock_code": code,
                    "open": open_price,
                    "high": max(open_price, close) * (1.010 + (idx % 3) * 0.001),
                    "low": min(open_price, close) * (0.990 - (idx % 4) * 0.001),
                    "close": close,
                    "volume": volume,
                    "amount": volume * close / 1000.0,
                }
            )
    return pd.DataFrame(rows)


def _ranked_panel() -> tuple[pd.DataFrame, object]:
    panel_features = build_panel_features(_panel_fixture())
    spec = get_strategy_spec(module=Strategy)
    store = build_market_rank_store_from_feature_panel(
        feature_panel=panel_features,
        stock_code_list=panel_features["stock_code"].drop_duplicates().tolist(),
        spec=spec,
    )
    assert store is not None
    return attach_market_rank_columns_to_panel(panel_features, rank_store=store), store


def test_post_burst_panel_rank_store_produces_declared_features() -> None:
    ranked, store = _ranked_panel()

    assert tuple(item.feature_col for item in store.rank_specs) == (
        "pbqr_score_xs",
        "burst_score_xs",
    )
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
        assert col in ranked.columns


def test_post_burst_ranked_breadth_matches_panel_features() -> None:
    raw_features = build_panel_features(_panel_fixture())
    ranked, _store = _ranked_panel()

    expected = raw_features.sort_values(["stock_code", "trade_date"], kind="mergesort")
    actual = ranked.sort_values(["stock_code", "trade_date"], kind="mergesort")
    for col in BREADTH_COLUMNS:
        np.testing.assert_allclose(
            actual[col].to_numpy(dtype=float),
            expected[col].to_numpy(dtype=float),
            rtol=1e-12,
            atol=1e-12,
            equal_nan=True,
        )


def test_post_burst_panel_signals_are_deterministic() -> None:
    ranked, _store = _ranked_panel()

    first = build_panel_signals(ranked)
    second = build_panel_signals(ranked)

    pd.testing.assert_frame_equal(first, second)
    assert not first.duplicated(["trade_date", "stock_code"]).any()
    assert {"buy_signal_raw", "sell_signal_raw", "score", "direction"}.issubset(first.columns)
