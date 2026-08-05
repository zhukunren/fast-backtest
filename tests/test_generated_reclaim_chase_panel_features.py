from __future__ import annotations

import numpy as np
import pandas as pd

from strategy_library.generated.codex_2024_2026_qualified_reclaim_chase import (
    FEATURE_COLUMNS,
    build_panel_features,
    build_panel_signals,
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
            rows.append(
                {
                    "trade_date": trade_date,
                    "stock_code": code,
                    "open": open_price,
                    "high": max(open_price, close) * (1.01 + (idx % 3) * 0.001),
                    "low": min(open_price, close) * (0.99 - (idx % 4) * 0.001),
                    "close": close,
                    "volume": vol_base + idx * (13.0 if code == "AAA.SZ" else 17.0),
                }
            )
    return pd.DataFrame(rows)


def test_build_panel_features_is_stock_group_isolated() -> None:
    panel = _panel_fixture()
    enriched = build_panel_features(panel)

    for code, single in panel.groupby("stock_code", sort=False):
        expected = build_panel_features(single.reset_index(drop=True))
        actual = enriched.loc[
            enriched["stock_code"].eq(code),
            ["trade_date", "stock_code", *FEATURE_COLUMNS],
        ].reset_index(drop=True)
        pd.testing.assert_series_equal(
            actual["trade_date"],
            expected["trade_date"],
            check_names=False,
        )
        for col in FEATURE_COLUMNS:
            np.testing.assert_allclose(
                actual[col].to_numpy(dtype=float),
                expected[col].to_numpy(dtype=float),
                rtol=1e-12,
                atol=1e-12,
                equal_nan=True,
            )


def test_build_panel_signals_is_deterministic_and_keyed() -> None:
    features = build_panel_features(_panel_fixture())

    first = build_panel_signals(features)
    second = build_panel_signals(features)

    pd.testing.assert_frame_equal(first, second)
    assert not first.duplicated(["trade_date", "stock_code"]).any()
    assert {"buy_signal_raw", "sell_signal_raw", "score", "direction"}.issubset(first.columns)
    assert first["buy_signal_raw"].dtype == bool
    assert first["sell_signal_raw"].dtype == bool
