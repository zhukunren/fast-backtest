from __future__ import annotations

import numpy as np
import pandas as pd

from strategy_library.generated.codex_2024_2026_qualified_reclaim_chase import (
    FEATURE_COLUMNS,
    _compute_single_stock_features,
    _prepare_single_stock_frame,
    build_panel_features,
    build_panel_signals,
    trade_function,
)


def _panel_fixture() -> pd.DataFrame:
    dates = pd.date_range("2023-09-01", periods=150, freq="D")
    rows: list[dict[str, object]] = []
    for code, base, step, vol_base in (
        ("AAA.SZ", 10.0, 0.05, 1000.0),
        ("BBB.SZ", 20.0, 0.08, 2000.0),
    ):
        for idx, trade_date in enumerate(dates):
            close = base + idx * step + (idx % 7) * 0.03
            open_price = close * (0.99 + (idx % 5) * 0.002)
            high = max(open_price, close) * (1.01 + (idx % 3) * 0.001)
            low = min(open_price, close) * (0.99 - (idx % 4) * 0.001)
            rows.append(
                {
                    "trade_date": trade_date,
                    "stock_code": code,
                    "open": open_price,
                    "high": high,
                    "low": low,
                    "close": close,
                    "volume": vol_base + idx * (13.0 if code == "AAA.SZ" else 17.0),
                }
            )
    return pd.DataFrame(rows)


def test_build_panel_features_matches_single_stock_feature_builder() -> None:
    panel = _panel_fixture()
    enriched = build_panel_features(panel)

    for code, single in panel.groupby("stock_code", sort=False):
        expected = _compute_single_stock_features(_prepare_single_stock_frame(single))
        actual = (
            enriched.loc[enriched["stock_code"].eq(code), ["trade_date", "stock_code", *FEATURE_COLUMNS]]
            .reset_index(drop=True)
        )
        pd.testing.assert_series_equal(actual["trade_date"], expected["trade_date"], check_names=False)
        for col in FEATURE_COLUMNS:
            np.testing.assert_allclose(
                actual[col].to_numpy(dtype=float),
                expected[col].to_numpy(dtype=float),
                rtol=1e-12,
                atol=1e-12,
                equal_nan=True,
            )


def test_build_panel_signals_matches_single_stock_trade_function_raw_signals() -> None:
    panel = _panel_fixture()
    panel_signals = build_panel_signals(build_panel_features(panel))

    key_cols = ["buy_signal_raw", "sell_signal_raw", "score"]
    for code, single in panel.groupby("stock_code", sort=False):
        expected = trade_function(single.reset_index(drop=True))
        actual = (
            panel_signals.loc[panel_signals["stock_code"].eq(code), ["trade_date", "stock_code", *key_cols]]
            .reset_index(drop=True)
        )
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
