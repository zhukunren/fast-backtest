from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.generated.codex_cross_sectional_momentum_rank import Strategy


def _panel_fixture() -> pd.DataFrame:
    dates = pd.date_range("2024-01-02", periods=90, freq="D")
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


def test_build_panel_features_matches_single_stock_market_features() -> None:
    strategy = Strategy()
    panel = _panel_fixture()
    enriched = strategy.build_panel_features(panel)

    key_cols = [
        "cross_section_score",
        "mom_20",
        "mom_60",
        "ma_20",
        "ma_60",
        "volume_ratio_20",
    ]
    for code, single in panel.groupby("stock_code", sort=False):
        expected = strategy.build_market_features(single.reset_index(drop=True))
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

