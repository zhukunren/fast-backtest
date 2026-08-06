from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from strategies.spec import get_strategy_spec
from strategies.templates import factor_template, iterative_template, template
from tests_support.panel_native_fixtures import run_panel_strategy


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
    assert module.STRATEGY_META["strategy_contract_version"] == "2.0"
    assert callable(strategy.compute_features)
    assert callable(strategy.compute_signals)
    assert not hasattr(strategy, "trade_function")
    assert not hasattr(strategy, "build_market_features")


@pytest.mark.parametrize("module", [template, iterative_template])
def test_standard_templates_preserve_panel_and_emit_standard_signals(module) -> None:
    source = _panel().sample(frac=1.0, random_state=20260805).reset_index(drop=True)
    expected = _canonical(source)

    run = run_panel_strategy(
        module.Strategy(),
        source,
        spec=get_strategy_spec(module=module),
    )
    features = run.feature_frame()
    signals = run.signal_frame()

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
    assert {"buy_signal_raw", "sell_signal_raw", "direction"} <= set(signals)
    assert signals["buy_signal_raw"].dtype == bool
    assert signals["sell_signal_raw"].dtype == bool


def test_factor_template_features_are_group_isolated_and_prefix_causal() -> None:
    panel = _panel(rows=300)
    spec = get_strategy_spec(module=factor_template)
    full = run_panel_strategy(
        factor_template.Strategy(),
        panel,
        spec=spec,
    ).feature_frame()

    first_rows = full.groupby("stock_code", sort=False).head(1)
    assert first_rows["factor_value"].isna().all()

    prefix_dates = sorted(panel["trade_date"].unique())[:200]
    prefix_panel = panel.loc[panel["trade_date"].isin(prefix_dates)].copy()
    prefix = run_panel_strategy(
        factor_template.Strategy(),
        prefix_panel,
        spec=spec,
    ).feature_frame()
    full_prefix = full.loc[full["trade_date"].isin(prefix_dates)].reset_index(drop=True)

    pd.testing.assert_frame_equal(
        prefix.loc[:, ["trade_date", "stock_code", "factor_value"]],
        full_prefix.loc[:, ["trade_date", "stock_code", "factor_value"]],
    )
