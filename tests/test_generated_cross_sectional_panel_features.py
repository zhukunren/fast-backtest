from __future__ import annotations

import numpy as np
import pandas as pd

from core.constants import SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW
from strategies.spec import get_strategy_spec
from tests_support.panel_native_fixtures import run_panel_strategy
from tests_support.panel_native_fixtures import strategy_contract_panel as _panel_fixture
from tests_support.strategy_cases.reclaim import Strategy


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
    assert {"score", SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW} <= set(first.columns)
    assert np.isfinite(first["score"].to_numpy(dtype=float, copy=False)).all()
    assert not hasattr(strategy, "trade_function")


def test_build_panel_features_keep_stock_groups_isolated() -> None:
    strategy = Strategy()
    panel = _panel_fixture()
    spec = get_strategy_spec(module=strategy)
    enriched = run_panel_strategy(strategy, panel, spec=spec).feature_frame()

    key_cols = ["ret_20", "ret_60", "ma20", "ma60", "vol_ratio20", "close_pos", "body_pct"]
    for code, single in panel.groupby("stock_code", sort=False):
        expected = run_panel_strategy(strategy, single.reset_index(drop=True), spec=spec).feature_frame()
        actual = enriched.loc[enriched["stock_code"].eq(code), ["trade_date", "stock_code", *key_cols]].reset_index(
            drop=True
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
