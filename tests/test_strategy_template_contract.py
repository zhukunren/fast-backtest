from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from core.constants import (
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_SELL_RAW,
)
from strategies.api import PANEL_SORTED_ATTR
from strategies.templates import factor_template, iterative_template, template


pytestmark = pytest.mark.unit

KEY_AND_OHLCV = (
    "trade_date",
    "stock_code",
    "open",
    "high",
    "low",
    "close",
    "volume",
)


def _panel(*, rows: int = 140) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for stock_code, scale in (("300001.SZ", 1.0), ("600001.SH", 1.4)):
        step = np.arange(rows, dtype="float64")
        close = scale * (10.0 + step * 0.06 + np.sin(step / 5.0) * 0.1)
        open_ = close * (1.0 - 0.003 * np.cos(step / 4.0))
        frames.append(
            pd.DataFrame(
                {
                    "trade_date": pd.bdate_range("2024-01-02", periods=rows),
                    "stock_code": stock_code,
                    "open": open_,
                    "high": np.maximum(open_, close) * 1.02,
                    "low": np.minimum(open_, close) * 0.98,
                    "close": close,
                    "volume": 1_000_000.0 + (step % 13) * 10_000.0,
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def _canonical(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.sort_values(
        ["stock_code", "trade_date"],
        kind="mergesort",
    ).reset_index(drop=True)


@pytest.mark.parametrize("module", [template, iterative_template, factor_template])
def test_templates_expose_panel_only_strategy_contract(module) -> None:
    strategy = module.Strategy()

    assert module.STRATEGY_META["execution_mode"] == "panel"
    assert callable(strategy.build_panel_features)
    assert callable(strategy.build_panel_signals)
    assert not hasattr(strategy, "trade_function")
    assert not hasattr(strategy, "build_market_features")


@pytest.mark.parametrize("module", [template, iterative_template])
def test_standard_templates_preserve_panel_and_emit_standard_signals(module) -> None:
    source = _panel().sample(frac=1.0, random_state=20260805).reset_index(drop=True)
    expected = _canonical(source)

    features = module.build_panel_features(source)
    signals = module.build_panel_signals(features)

    pd.testing.assert_frame_equal(
        features.loc[:, KEY_AND_OHLCV],
        expected.loc[:, KEY_AND_OHLCV],
        check_exact=True,
    )
    pd.testing.assert_frame_equal(
        signals.loc[:, KEY_AND_OHLCV],
        expected.loc[:, KEY_AND_OHLCV],
        check_exact=True,
    )
    assert features.attrs[PANEL_SORTED_ATTR] is True
    assert signals.attrs[PANEL_SORTED_ATTR] is True
    assert {SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW, SIGNAL_COL_DIRECTION} <= set(signals)
    assert set(signals[SIGNAL_COL_DIRECTION].unique()) <= {"", "buy", "sell"}


def test_factor_template_features_are_group_isolated_and_prefix_causal() -> None:
    panel = _panel(rows=300)
    full = factor_template.build_panel_features(panel)

    first_rows = full.groupby("stock_code", sort=False).head(1)
    assert first_rows["factor_value"].isna().all()

    prefix_dates = sorted(panel["trade_date"].unique())[:200]
    prefix_panel = panel.loc[panel["trade_date"].isin(prefix_dates)].copy()
    prefix = factor_template.build_panel_features(prefix_panel)
    full_prefix = full.loc[full["trade_date"].isin(prefix_dates)].reset_index(drop=True)

    pd.testing.assert_frame_equal(
        prefix.loc[:, ["trade_date", "stock_code", "factor_value"]],
        full_prefix.loc[:, ["trade_date", "stock_code", "factor_value"]],
    )
