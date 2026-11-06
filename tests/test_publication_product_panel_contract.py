from __future__ import annotations

import configparser
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from core.constants import SIGNAL_COL_BUY_RAW, SIGNAL_COL_DIRECTION, SIGNAL_COL_SELL_RAW
from strategies.spec import get_strategy_spec
from strategies.strategy_loader import load_strategy_descriptor
from tests_support.panel_native_fixtures import run_panel_strategy
from tests_support.panel_native_fixtures import strategy_contract_panel as _panel
from tests_support.strategy_inventory import active_web_strategy_names

ROOT = Path(__file__).resolve().parents[1]
MIGRATED_PRODUCTS = frozenset(
    {
        "codex_chase_dd_control_breakout",
        "codex_chase_momentum_breakout",
        "codex_focus_medium_frontier_ge2",
        "codex_fresh_accel_chase_breakout",
    }
)
KEY_AND_OHLCV = ("trade_date", "stock_code", "open", "high", "low", "close", "volume")


def _canonical_cases() -> tuple[tuple[str, str], ...]:
    cases: list[tuple[str, str]] = []
    library_root = ROOT / "web" / "strategy_library"
    for name in sorted(active_web_strategy_names(ROOT), key=str.casefold):
        directory = library_root / name
        parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
        parser.read(directory / "config.ini", encoding="utf-8")
        module_name = parser.get("strategy", "module", fallback="").strip()
        assert module_name == "strategy.py", name
        source = directory / module_name
        assert source.is_file(), f"active strategy source missing: {name}"
        if parser.get("portfolio", "engine", fallback="slot_broker").strip().casefold() != "target_weight":
            cases.append((name, str(source.resolve())))
    return tuple(cases)


PRODUCT_CASES = _canonical_cases()


def _assert_price_contract(expected: pd.DataFrame, actual: pd.DataFrame) -> None:
    assert len(actual) == len(expected)
    pd.testing.assert_frame_equal(actual.loc[:, KEY_AND_OHLCV], expected.loc[:, KEY_AND_OHLCV], check_exact=True)


@pytest.mark.parametrize(("product_name", "module_name"), PRODUCT_CASES, ids=[name for name, _ in PRODUCT_CASES])
def test_publication_products_expose_stateless_panel_contract(product_name: str, module_name: str) -> None:
    strategy = load_strategy_descriptor(module_name, reload_module=True).strategy
    assert callable(getattr(strategy, "compute_features", None))
    assert callable(getattr(strategy, "compute_signals", None))
    assert not hasattr(strategy, "build_panel_features")
    assert not hasattr(strategy, "build_panel_signals")

    panel = _panel()
    spec = get_strategy_spec(module=strategy)
    first_run = run_panel_strategy(strategy, panel, spec=spec)
    first_features = first_run.feature_frame()
    _assert_price_contract(panel, first_features)

    changed_panel = panel.copy()
    changed_panel.loc[:, ["open", "high", "low", "close"]] *= 1.01
    run_panel_strategy(strategy, changed_panel, spec=spec)
    repeated_features = run_panel_strategy(strategy, panel, spec=spec).feature_frame()
    pd.testing.assert_frame_equal(first_features, repeated_features, check_exact=True)

    signals = first_run.signal_frame()
    _assert_price_contract(panel, signals)
    assert {SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW, SIGNAL_COL_DIRECTION} <= set(signals.columns)
    sort_columns = tuple(column for column, _ascending in spec.sort_spec)
    assert sort_columns
    assert set(sort_columns) <= set(signals.columns)
    assert set(signals[SIGNAL_COL_DIRECTION].unique()) <= {"", "buy", "sell"}
    for column in sort_columns:
        buy_scores = signals.loc[signals[SIGNAL_COL_BUY_RAW], column]
        assert np.isfinite(buy_scores.to_numpy(dtype="float64", copy=False)).all()
    assert product_name in {name for name, _ in PRODUCT_CASES}


@pytest.mark.parametrize(
    ("product_name", "module_name"),
    [case for case in PRODUCT_CASES if case[0] in MIGRATED_PRODUCTS],
    ids=[name for name, _ in PRODUCT_CASES if name in MIGRATED_PRODUCTS],
)
def test_migrated_panel_results_match_isolated_panel_groups(product_name: str, module_name: str) -> None:
    strategy = load_strategy_descriptor(module_name, reload_module=True).strategy
    spec = get_strategy_spec(module=strategy)
    panel = _panel()
    panel_run = run_panel_strategy(strategy, panel, spec=spec)
    features = panel_run.feature_frame()
    signals = panel_run.signal_frame()

    second_code = panel["stock_code"].drop_duplicates().iloc[1]
    second_first = features.loc[features["stock_code"].eq(second_code)].iloc[0]
    assert pd.isna(second_first["ret_1"]), product_name

    for stock_code, stock_frame in panel.groupby("stock_code", sort=False):
        isolated = run_panel_strategy(strategy, stock_frame.reset_index(drop=True).copy(), spec=spec).signal_frame()
        panel_stock = signals.loc[signals["stock_code"].eq(stock_code)].reset_index(drop=True)
        for column in ("score", SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW, SIGNAL_COL_DIRECTION):
            pd.testing.assert_series_equal(
                panel_stock[column], isolated[column], check_names=False, check_exact=False, rtol=1e-12, atol=1e-12
            )
