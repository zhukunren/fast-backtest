from __future__ import annotations

import numpy as np
import pandas as pd

from backtest.market_rank import attach_market_rank_columns_to_panel, build_market_rank_store_from_feature_panel
from core.constants import SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW
from core.strategy_spec import get_strategy_spec
from strategy_library.generated.codex_cross_sectional_momentum_rank import Strategy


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


def test_build_panel_signals_matches_ranked_single_stock_trade_function_raw_signals() -> None:
    strategy = Strategy()
    panel = _panel_fixture()
    enriched = strategy.build_panel_features(panel)
    panel_signals = strategy.build_panel_signals(enriched)
    stock_codes = sorted(panel["stock_code"].unique().tolist(), key=str.casefold)
    rank_store = build_market_rank_store_from_feature_panel(
        feature_panel=enriched,
        stock_code_list=stock_codes,
        spec=get_strategy_spec(module=strategy),
    )
    ranked_panel = attach_market_rank_columns_to_panel(enriched, rank_store=rank_store)

    key_cols = [
        "cross_section_score",
        "cross_section_rank",
        "cross_section_rank_count",
        "cross_section_pct_rank",
        SIGNAL_COL_BUY_RAW,
        SIGNAL_COL_SELL_RAW,
    ]
    for code, single in ranked_panel.groupby("stock_code", sort=False):
        expected = strategy.trade_function(single.reset_index(drop=True))
        actual = (
            panel_signals.loc[panel_signals["stock_code"].eq(code), ["trade_date", "stock_code", *key_cols]]
            .reset_index(drop=True)
        )
        pd.testing.assert_series_equal(actual["trade_date"], expected["trade_date"], check_names=False)
        assert actual[SIGNAL_COL_BUY_RAW].tolist() == expected[SIGNAL_COL_BUY_RAW].tolist()
        assert actual[SIGNAL_COL_SELL_RAW].tolist() == expected[SIGNAL_COL_SELL_RAW].tolist()
        for col in ("cross_section_score", "cross_section_rank", "cross_section_rank_count", "cross_section_pct_rank"):
            np.testing.assert_allclose(
                actual[col].to_numpy(dtype=float),
                expected[col].to_numpy(dtype=float),
                rtol=1e-12,
                atol=1e-12,
                equal_nan=True,
            )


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
