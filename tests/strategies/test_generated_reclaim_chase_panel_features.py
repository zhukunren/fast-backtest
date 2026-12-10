from __future__ import annotations

import numpy as np
import pandas as pd

from tests_support.panel_native_fixtures import run_panel_strategy
from tests_support.panel_native_fixtures import strategy_contract_panel as _panel_fixture
from tests_support.strategy_cases.reclaim import FEATURE_COLUMNS, Strategy


def test_build_panel_features_is_stock_group_isolated() -> None:
    panel = _panel_fixture()
    enriched = run_panel_strategy(Strategy(), panel).feature_frame()

    for code, single in panel.groupby("stock_code", sort=False):
        expected = run_panel_strategy(Strategy(), single.reset_index(drop=True)).feature_frame()
        actual = enriched.loc[
            enriched["stock_code"].eq(code), ["trade_date", "stock_code", *FEATURE_COLUMNS]
        ].reset_index(drop=True)
        pd.testing.assert_series_equal(actual["trade_date"], expected["trade_date"], check_names=False)
        for col in FEATURE_COLUMNS:
            np.testing.assert_allclose(
                actual[col].to_numpy(dtype=float),
                expected[col].to_numpy(dtype=float),
                rtol=1e-12,
                atol=1e-12,
                equal_nan=True,
            )


def test_build_panel_signals_is_deterministic_and_keyed() -> None:
    first_run = run_panel_strategy(Strategy(), _panel_fixture())
    second_run = run_panel_strategy(Strategy(), _panel_fixture())
    first = first_run.signal_frame()
    second = second_run.signal_frame()

    pd.testing.assert_frame_equal(first, second)
    assert not first.duplicated(["trade_date", "stock_code"]).any()
    assert {"buy_signal_raw", "sell_signal_raw", "score"}.issubset(first.columns)
    assert first_run.buy_raw.dtype == bool
    assert first_run.sell_raw.dtype == bool
