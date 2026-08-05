from __future__ import annotations

import importlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from core.constants import (
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_SELL_RAW,
)
from strategies.api import PANEL_SORTED_ATTR


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "web" / "strategy_publication_manifest.json"
MIGRATED_PRODUCTS = frozenset(
    {
        "codex_chase_dd_control_breakout",
        "codex_chase_momentum_breakout",
        "codex_focus_medium_frontier_ge2",
        "codex_fresh_accel_chase_breakout",
    }
)
KEY_AND_OHLCV = (
    "trade_date",
    "stock_code",
    "open",
    "high",
    "low",
    "close",
    "volume",
)


def _manifest_cases() -> tuple[tuple[str, str], ...]:
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    entries = payload["entries"]
    assert len(entries) == 7
    cases = []
    for entry in entries:
        module_name = str(Path(entry["source"]).with_suffix("")).replace("\\", ".").replace("/", ".")
        cases.append((entry["name"], module_name))
    return tuple(cases)


PRODUCT_CASES = _manifest_cases()


def _price_frame(*, rows: int, stock_code: str, scale: float) -> pd.DataFrame:
    step = np.arange(rows, dtype="float64")
    close = scale * (10.0 + step * 0.055 + np.sin(step / 6.0) * 0.12)
    open_ = close * (1.0 - 0.004 * np.cos(step / 5.0))
    volume = 1_000_000.0 + (step % 11) * 25_000.0
    return pd.DataFrame(
        {
            "trade_date": pd.bdate_range("2024-01-02", periods=rows),
            "stock_code": stock_code,
            "stock_name": f"synthetic-{stock_code}",
            "open": open_,
            "high": np.maximum(open_, close) * 1.025,
            "low": np.minimum(open_, close) * 0.975,
            "close": close,
            "volume": volume,
            "amount": close * volume / 1000.0,
        }
    )


def _panel(rows: int = 140) -> pd.DataFrame:
    panel = pd.concat(
        [
            _price_frame(rows=rows, stock_code="300001.SZ", scale=1.0),
            _price_frame(rows=rows, stock_code="301001.SZ", scale=1.35),
        ],
        ignore_index=True,
    )
    panel = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    panel.attrs[PANEL_SORTED_ATTR] = True
    return panel


def _assert_price_contract(expected: pd.DataFrame, actual: pd.DataFrame) -> None:
    assert len(actual) == len(expected)
    pd.testing.assert_frame_equal(
        actual.loc[:, KEY_AND_OHLCV],
        expected.loc[:, KEY_AND_OHLCV],
        check_exact=True,
    )


@pytest.mark.parametrize(
    ("product_name", "module_name"),
    PRODUCT_CASES,
    ids=[name for name, _ in PRODUCT_CASES],
)
def test_publication_products_expose_stateless_panel_contract(
    product_name: str,
    module_name: str,
) -> None:
    module = importlib.import_module(module_name)
    strategy = module.Strategy()
    assert callable(getattr(strategy, "build_panel_features", None))
    assert callable(getattr(strategy, "build_panel_signals", None))

    panel = _panel()
    first_features = strategy.build_panel_features(panel)
    _assert_price_contract(panel, first_features)

    changed_panel = panel.copy()
    changed_panel.loc[:, ["open", "high", "low", "close"]] *= 1.01
    strategy.build_panel_features(changed_panel)
    repeated_features = strategy.build_panel_features(panel)
    pd.testing.assert_frame_equal(first_features, repeated_features, check_exact=True)

    signals = strategy.build_panel_signals(first_features)
    _assert_price_contract(panel, signals)
    assert {
        "score",
        SIGNAL_COL_BUY_RAW,
        SIGNAL_COL_SELL_RAW,
        SIGNAL_COL_DIRECTION,
    } <= set(signals.columns)
    assert set(signals[SIGNAL_COL_DIRECTION].unique()) <= {"", "buy", "sell"}
    buy_scores = signals.loc[signals[SIGNAL_COL_BUY_RAW], "score"]
    assert np.isfinite(buy_scores.to_numpy(dtype="float64", copy=False)).all()
    assert product_name in {name for name, _ in PRODUCT_CASES}


@pytest.mark.parametrize(
    ("product_name", "module_name"),
    [case for case in PRODUCT_CASES if case[0] in MIGRATED_PRODUCTS],
    ids=[name for name, _ in PRODUCT_CASES if name in MIGRATED_PRODUCTS],
)
def test_migrated_panel_results_match_isolated_panel_groups(
    product_name: str,
    module_name: str,
) -> None:
    module = importlib.import_module(module_name)
    panel = _panel()
    features = module.build_panel_features(panel)
    signals = module.build_panel_signals(features)

    second_first = features.loc[features["stock_code"].eq("301001.SZ")].iloc[0]
    assert pd.isna(second_first["ret_1"]), product_name

    for stock_code, stock_frame in panel.groupby("stock_code", sort=False):
        isolated_features = module.build_panel_features(
            stock_frame.reset_index(drop=True).copy()
        )
        isolated = module.build_panel_signals(isolated_features)
        panel_stock = signals.loc[signals["stock_code"].eq(stock_code)].reset_index(drop=True)
        for column in (
            "score",
            SIGNAL_COL_BUY_RAW,
            SIGNAL_COL_SELL_RAW,
            SIGNAL_COL_DIRECTION,
        ):
            pd.testing.assert_series_equal(
                panel_stock[column],
                isolated[column],
                check_names=False,
                check_exact=False,
                rtol=1e-12,
                atol=1e-12,
            )
