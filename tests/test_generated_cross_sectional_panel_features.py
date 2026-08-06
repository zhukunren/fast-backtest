from __future__ import annotations

import numpy as np
import pandas as pd

from core.constants import SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW
from strategy_library.generated.codex_2024_2026_qualified_reclaim_chase import Strategy
from strategies.spec import get_strategy_spec
from tests_support.panel_native_fixtures import run_panel_strategy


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


def test_build_panel_signals_are_deterministic_and_key_preserving() -> None:
    strategy = Strategy()
    panel = _panel_fixture()
    spec = get_strategy_spec(module=strategy)
    first_run = run_panel_strategy(strategy, panel, spec=spec)
    second_run = run_panel_strategy(strategy, panel, spec=spec)
    first = first_run.signal_frame()
    second = second_run.signal_frame()

    pd.testing.assert_frame_equal(first, second, check_exact=True)
    pd.testing.assert_frame_equal(
        first.loc[:, ["trade_date", "stock_code"]],
        first_run.panel.quote_store().to_frame(columns=["trade_date", "stock_code"]),
        check_exact=True,
    )
    assert {
        "score",
        SIGNAL_COL_BUY_RAW,
        SIGNAL_COL_SELL_RAW,
    } <= set(first.columns)
    assert np.isfinite(first["score"].to_numpy(dtype=float, copy=False)).all()
    assert not hasattr(strategy, "trade_function")


def test_build_panel_features_keep_stock_groups_isolated() -> None:
    strategy = Strategy()
    panel = _panel_fixture()
    spec = get_strategy_spec(module=strategy)
    enriched = run_panel_strategy(strategy, panel, spec=spec).feature_frame()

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
        expected = run_panel_strategy(
            strategy,
            single.reset_index(drop=True),
            spec=spec,
        ).feature_frame()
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
