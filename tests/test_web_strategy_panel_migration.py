from __future__ import annotations

import ast
import configparser
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from strategies.api import load_strategy_descriptor
from strategies.spec import get_strategy_spec
from tests_support.panel_native_fixtures import run_panel_strategy


ROOT = Path(__file__).resolve().parents[1]
WEB_STRATEGY_ROOT = ROOT / "web" / "strategy_library"
STRATEGY_ROOT = ROOT / "strategy_library"
PRICE_COLUMNS = (
    "trade_date",
    "stock_code",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "amount",
)

pytestmark = pytest.mark.integration


def _active_web_panel_modules() -> tuple[str, ...]:
    modules: list[str] = []
    config_paths = sorted(
        WEB_STRATEGY_ROOT.glob("*/config.ini"),
        key=lambda path: str(path).casefold(),
    )
    for config_path in config_paths:
        parser = configparser.ConfigParser(
            interpolation=None,
            inline_comment_prefixes=("#", ";"),
        )
        parser.read(config_path, encoding="utf-8")
        configured_module = parser.get("strategy", "module", fallback="").strip()
        if configured_module.startswith("strategy_library."):
            modules.append(configured_module)
            continue
        source_path = config_path.parent / Path(configured_module.replace("\\", "/"))
        if not source_path.is_file():
            continue
        tree = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
        if not any(
            isinstance(node, ast.ClassDef) and node.name == "Strategy"
            for node in tree.body
        ):
            continue
        modules.append(".".join(source_path.relative_to(ROOT).with_suffix("").parts))
    return tuple(sorted(modules, key=str.casefold))


ACTIVE_WEB_PANEL_STRATEGIES = _active_web_panel_modules()

_LEGACY_MODULE_OVERRIDES = {
    "codex_2021_now_star_chinext_3x2": (
        "strategy_library.generated.codex_2021_now_star_chinext_3x2"
    ),
}


def _legacy_strategy_module(web_module: str) -> str:
    name = web_module.split(".")[-2]
    override = _LEGACY_MODULE_OVERRIDES.get(name)
    if override:
        return override
    candidates = sorted(
        (
            path
            for path in STRATEGY_ROOT.rglob(f"{name}.py")
            if path.is_file()
        ),
        key=lambda path: str(path).casefold(),
    )
    if len(candidates) != 1:
        raise AssertionError(
            f"legacy strategy mapping for {name!r} is ambiguous: {candidates}"
        )
    return ".".join(candidates[0].relative_to(ROOT).with_suffix("").parts)


def _all_active_v1_strategy_modules() -> tuple[str, ...]:
    modules: set[str] = set(ACTIVE_WEB_PANEL_STRATEGIES)
    paths = sorted(
        STRATEGY_ROOT.rglob("*.py"),
        key=lambda path: str(path).casefold(),
    )
    for source_path in paths:
        tree = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
        if not any(
            isinstance(node, ast.ClassDef) and node.name == "Strategy"
            for node in tree.body
        ):
            continue
        modules.add(".".join(source_path.relative_to(ROOT).with_suffix("").parts))
    return tuple(sorted(modules, key=str.casefold))


ALL_ACTIVE_V1_STRATEGIES = _all_active_v1_strategy_modules()


def _panel_frame(*, periods: int = 180) -> pd.DataFrame:
    dates = pd.bdate_range("2024-01-02", periods=periods)
    step = np.arange(periods, dtype=np.float64)
    frames: list[pd.DataFrame] = []
    for offset, stock_code in enumerate(("300001.SZ", "600001.SH", "688001.SH")):
        close = (
            12.0
            + offset * 3.0
            + step * (0.020 + offset * 0.003)
            + np.sin(step / (4.0 + offset) + offset) * 0.35
        )
        open_ = close * (1.0 + 0.006 * np.cos(step / 5.0 + offset))
        volume = 800_000.0 + offset * 100_000.0 + (step % 13) * 25_000.0
        frames.append(
            pd.DataFrame(
                {
                    "trade_date": dates,
                    "stock_code": stock_code,
                    "open": open_,
                    "high": np.maximum(open_, close) * 1.02,
                    "low": np.minimum(open_, close) * 0.98,
                    "close": close,
                    "volume": volume,
                    "amount": close * volume / 1000.0,
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def test_active_web_strategy_inventory_is_config_owned_and_complete() -> None:
    assert len(ACTIVE_WEB_PANEL_STRATEGIES) == 27
    assert len(set(ACTIVE_WEB_PANEL_STRATEGIES)) == 27
    assert sum(
        module.startswith("strategy_library.")
        for module in ACTIVE_WEB_PANEL_STRATEGIES
    ) == 0
    assert sum(
        module.startswith("web.strategy_library.")
        for module in ACTIVE_WEB_PANEL_STRATEGIES
    ) == 27


@pytest.mark.parametrize(
    "web_module",
    ACTIVE_WEB_PANEL_STRATEGIES,
    ids=lambda module: module.replace("web.strategy_library.", "", 1),
)
def test_web_strategy_migration_preserves_features_and_signals(web_module: str) -> None:
    """Compare each local Web owner with the module it replaced."""
    legacy_module = _legacy_strategy_module(web_module)
    legacy = load_strategy_descriptor(legacy_module, reload_module=True)
    current = load_strategy_descriptor(web_module, reload_module=True)
    legacy_run = run_panel_strategy(
        legacy.strategy,
        _panel_frame(),
        spec=get_strategy_spec(module=legacy.strategy),
    )
    current_run = run_panel_strategy(
        current.strategy,
        _panel_frame(),
        spec=get_strategy_spec(module=current.strategy),
    )

    pd.testing.assert_frame_equal(
        legacy_run.feature_frame(),
        current_run.feature_frame(),
        check_dtype=False,
    )
    pd.testing.assert_frame_equal(
        legacy_run.signal_frame(),
        current_run.signal_frame(),
        check_dtype=False,
    )


def test_active_v1_strategy_modes_and_capabilities_are_fully_inventoried() -> None:
    modes: Counter[str] = Counter()
    capabilities: Counter[str] = Counter()
    for module_name in ALL_ACTIVE_V1_STRATEGIES:
        descriptor = load_strategy_descriptor(module_name, reload_module=True)
        modes.update(
            [
                str(
                    descriptor.strategy.STRATEGY_META.get("execution_mode", "panel")
                ).casefold()
            ]
        )
        capabilities.update(descriptor.requirements.capabilities)

    assert len(ALL_ACTIVE_V1_STRATEGIES) == 74
    assert modes == Counter({"panel": 72, "single": 1, "fixed_rebalance": 1})
    assert capabilities == Counter(
        {
            "time_series_rules": 73,
            "panel_features": 72,
            "panel_signals": 72,
            "extra_price_columns": 40,
            "market_features": 30,
            "market_breadth": 30,
            "index_timing": 23,
            "market_rank": 13,
            "drawdown_risk": 2,
            "board_membership": 1,
            "single_signals": 1,
        }
    )


@pytest.mark.parametrize(
    "module_name",
    ALL_ACTIVE_V1_STRATEGIES,
    ids=lambda module_name: module_name.replace("strategy_library.", "", 1),
)
def test_each_active_v1_panel_strategy_executes_the_full_panel_pipeline(
    module_name: str,
) -> None:
    descriptor = load_strategy_descriptor(module_name, reload_module=True)
    strategy = descriptor.strategy
    spec = get_strategy_spec(module=strategy)
    mode = str(strategy.STRATEGY_META.get("execution_mode", "panel")).casefold()
    if mode != "panel":
        pytest.skip(f"{mode} uses a separate V1 execution contract")

    ordered = _panel_frame()
    untouched = ordered.copy(deep=True)
    shuffled = ordered.sample(frac=1.0, random_state=20260807).reset_index(drop=True)

    expected_run = run_panel_strategy(strategy, ordered, spec=spec)
    actual_run = run_panel_strategy(strategy, shuffled, spec=spec)
    solo_input = ordered.loc[ordered["stock_code"].eq("300001.SZ")].reset_index(drop=True)
    solo_run = run_panel_strategy(strategy, solo_input, spec=spec)
    prefix_dates = set(sorted(ordered["trade_date"].unique())[:140])
    prefix_input = ordered.loc[ordered["trade_date"].isin(prefix_dates)].reset_index(drop=True)
    prefix_run = run_panel_strategy(strategy, prefix_input, spec=spec)
    expected = expected_run.signal_frame()
    actual = actual_run.signal_frame()

    pd.testing.assert_frame_equal(ordered, untouched)
    pd.testing.assert_frame_equal(actual, expected)
    assert len(expected) == len(ordered)
    assert not expected.duplicated(["stock_code", "trade_date"]).any()
    assert expected_run.feature_names
    assert expected["buy_signal_raw"].dtype == bool
    assert expected["sell_signal_raw"].dtype == bool

    normalized_input = untouched.sort_values(
        ["stock_code", "trade_date"],
        kind="mergesort",
    ).reset_index(drop=True)
    pd.testing.assert_frame_equal(
        expected.loc[:, PRICE_COLUMNS],
        normalized_input.loc[:, PRICE_COLUMNS],
        check_dtype=False,
    )

    if spec.feature_scope == "stock":
        combined_features = expected_run.feature_frame()
        combined_features = combined_features.loc[
            combined_features["stock_code"].eq("300001.SZ")
        ].reset_index(drop=True)
        pd.testing.assert_frame_equal(
            combined_features,
            solo_run.feature_frame(),
            check_dtype=False,
        )

    full_prefix_features = expected_run.feature_frame().loc[
        expected_run.feature_frame()["trade_date"].isin(prefix_dates)
    ].reset_index(drop=True)
    pd.testing.assert_frame_equal(
        full_prefix_features,
        prefix_run.feature_frame(),
        check_dtype=False,
    )

    causal_signal_columns = ["trade_date", "stock_code", "buy_signal_raw", "sell_signal_raw"]
    causal_signal_columns.extend(
        column
        for column, _ascending in spec.sort_spec
        if column in expected.columns and column not in causal_signal_columns
    )
    full_prefix_signals = expected.loc[
        expected["trade_date"].isin(prefix_dates),
        causal_signal_columns,
    ].reset_index(drop=True)
    pd.testing.assert_frame_equal(
        full_prefix_signals,
        prefix_run.signal_frame().loc[:, causal_signal_columns],
        check_dtype=False,
    )

    if (
        spec.feature_scope == "stock"
        and not spec.use_market_features
        and not descriptor.advanced.cross_section_transforms
    ):
        combined_signals = expected.loc[
            expected["stock_code"].eq("300001.SZ")
        ].reset_index(drop=True)
        pd.testing.assert_frame_equal(
            combined_signals,
            solo_run.signal_frame(),
            check_dtype=False,
        )
