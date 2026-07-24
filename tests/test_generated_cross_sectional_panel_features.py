from __future__ import annotations

import numpy as np
import pandas as pd

from core.constants import SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW
from strategy_library.generated.codex_2024_2026_qualified_reclaim_chase import Strategy


def _panel_fixture() -> pd.DataFrame:
    dates = pd.date_range("2024-01-02", periods=150, freq="D")
    rows: list[dict[str, object]] = []
    for code, base in (("AAA.SZ", 10.0), ("BBB.SZ", 20.0)):
        for idx, trade_date in enumerate(dates):
            close = base + idx * (0.08 if code == "AAA.SZ" else 0.12)
            rows.append(
                {
                    "trade_date": trade_date,
                    "stock_code": code,
                    "open": close - 0.1,
                    "high": close + 0.2,
                    "low": close - 0.2,
                    "close": close,
                    "volume": 1000.0 + idx * (3.0 if code == "AAA.SZ" else 5.0),
                }
            )
    return pd.DataFrame(rows)


def test_build_panel_signals_matches_single_stock_trade_function_raw_signals() -> None:
    strategy = Strategy()
    panel = _panel_fixture()
    enriched = strategy.build_panel_features(panel)
    panel_signals = strategy.build_panel_signals(enriched)

    key_cols = [
        "score",
        SIGNAL_COL_BUY_RAW,
        SIGNAL_COL_SELL_RAW,
    ]
    for code, single in enriched.groupby("stock_code", sort=False):
        expected = strategy.trade_function(single.reset_index(drop=True))
        actual = (
            panel_signals.loc[panel_signals["stock_code"].eq(code), ["trade_date", "stock_code", *key_cols]]
            .reset_index(drop=True)
        )
        pd.testing.assert_series_equal(actual["trade_date"], expected["trade_date"], check_names=False)
        assert actual[SIGNAL_COL_BUY_RAW].tolist() == expected[SIGNAL_COL_BUY_RAW].tolist()
        assert actual[SIGNAL_COL_SELL_RAW].tolist() == expected[SIGNAL_COL_SELL_RAW].tolist()
        np.testing.assert_allclose(
            actual["score"].to_numpy(dtype=float),
            expected["score"].to_numpy(dtype=float),
            rtol=1e-12,
            atol=1e-12,
            equal_nan=True,
        )


def test_build_panel_features_matches_single_stock_market_features() -> None:
    strategy = Strategy()
    panel = _panel_fixture()
    enriched = strategy.build_panel_features(panel)

    key_cols = [
        "ret_20",
        "ret_60",
        "ma20",
        "ma60",
        "vol_ratio20",
        "close_pos",
        "body_pct",
    ]
    for code, single in panel.groupby("stock_code", sort=False):
        expected = strategy.trade_function(single.reset_index(drop=True))
        actual = (
            enriched.loc[enriched["stock_code"].eq(code), ["trade_date", "stock_code", *key_cols]]
            .reset_index(drop=True)
        )
        pd.testing.assert_series_equal(actual["trade_date"], expected["trade_date"], check_names=False)
        for col in key_cols:
            np.testing.assert_allclose(
                actual[col].to_numpy(dtype=float),
                expected[col].to_numpy(dtype=float),
                rtol=1e-12,
                atol=1e-12,
                equal_nan=True,
            )
