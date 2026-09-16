from __future__ import annotations

import ast
import configparser
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backtest.engines.decision_program_executor import DecisionProgramExecutor
from backtest.panel_native import PricePanel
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
        if parser.get("portfolio", "engine", fallback="slot_broker").strip().casefold() == "target_weight":
            continue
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


def test_bulk_0215_shared_executor_preserves_panel_outputs() -> None:
    descriptor = load_strategy_descriptor(
        "web.strategy_library.bulk_0215_rsi_reclaim.strategy",
        reload_module=True,
    )
    frame = _panel_frame()
    spec = get_strategy_spec(module=descriptor.strategy)
    legacy_run = run_panel_strategy(descriptor.strategy, frame, spec=spec)
    ordered = frame.sort_values(
        ["stock_code", "trade_date"],
        kind="mergesort",
    ).reset_index(drop=True)
    panel = PricePanel.from_frame(ordered)
    timings: dict[str, float] = {}

    result = DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=descriptor.strategy,
        spec=spec,
        profile_timing=True,
        timings=timings,
    ).execute(panel)

    assert result.feature_execution_path == "shared"
    assert result.feature_node_count == len(descriptor.plan.shared_plan.feature_plan.nodes)
    assert timings["batch_shared_feature_node_count"] == float(result.feature_node_count)
    assert result.feature_names == legacy_run.feature_names
    for name in legacy_run.feature_names:
        assert np.array_equal(
            result.column_store.column(name),
            legacy_run.store.column(name),
            equal_nan=True,
        ), name
    np.testing.assert_array_equal(result.buy_raw, legacy_run.buy_raw)
    np.testing.assert_array_equal(result.sell_raw, legacy_run.sell_raw)
@pytest.mark.parametrize(
    "owner",
    (
        "bulk_0312_rsi_reclaim",
        "bulk_0315_rsi_reclaim",
        "bulk_0316_rsi_reclaim",
        "codex_2021_now_star_chinext_3x2",
    ),
)
def test_group_a_shared_executor_preserves_owner_outputs(owner: str) -> None:
    descriptor = load_strategy_descriptor(
        f"web.strategy_library.{owner}.strategy",
        reload_module=True,
    )
    frame = _panel_frame()
    spec = get_strategy_spec(module=descriptor.strategy)
    legacy_run = run_panel_strategy(descriptor.strategy, frame, spec=spec)
    panel = PricePanel.from_frame(
        frame.sort_values(["stock_code", "trade_date"], kind="mergesort")
    )

    result = DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=descriptor.strategy,
        spec=spec,
        profile_timing=False,
        timings={},
    ).execute(panel)

    assert result.feature_execution_path == "shared"
    assert result.feature_node_count == len(legacy_run.feature_names)
    assert tuple(sorted(result.feature_names, key=str.casefold)) == tuple(
        sorted(legacy_run.feature_names, key=str.casefold)
    )
    for name in legacy_run.feature_names:
        np.testing.assert_allclose(
            result.column_store.column(name),
            legacy_run.store.column(name),
            equal_nan=True,
        )
    np.testing.assert_array_equal(result.buy_raw, legacy_run.buy_raw)
    np.testing.assert_array_equal(result.sell_raw, legacy_run.sell_raw)

@pytest.mark.parametrize(
    "owner",
    (
        "codex_2021_now_breadth_rotation_leaders_3x2",
        "codex_2021_now_breadth_thrust_leaders_3x2",
        "codex_2021_now_deep_gap_reversal_3x2",
        "codex_2021_now_dormant_range_breakout_3x2",
        "codex_2021_now_dual_horizon_restart_3x2",
        "codex_2021_now_failed_floor_reclaim_3x2",
        "codex_2021_now_gap_repair_impulse_3x2",
        "codex_2021_now_growth_acceptance_3x2",
    ),
)
def test_group_b_shared_executor_preserves_owner_outputs(owner: str) -> None:
    descriptor = load_strategy_descriptor(
        f"web.strategy_library.{owner}.strategy",
        reload_module=True,
    )
    frame = _panel_frame()
    spec = get_strategy_spec(module=descriptor.strategy)
    legacy_run = run_panel_strategy(descriptor.strategy, frame, spec=spec)
    panel = PricePanel.from_frame(
        frame.sort_values(["stock_code", "trade_date"], kind="mergesort")
    )

    result = DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=descriptor.strategy,
        spec=spec,
        profile_timing=False,
        timings={},
    ).execute(panel)

    assert result.feature_execution_path == "shared"
    assert result.feature_node_count == len(descriptor.plan.shared_plan.feature_plan.nodes)
    assert result.feature_names == legacy_run.feature_names
    for name in legacy_run.feature_names:
        assert np.array_equal(
            result.column_store.column(name),
            legacy_run.store.column(name),
            equal_nan=True,
        ), name
    np.testing.assert_array_equal(result.buy_raw, legacy_run.buy_raw)
    np.testing.assert_array_equal(result.sell_raw, legacy_run.sell_raw)


@pytest.mark.parametrize(
    "owner",
    (
        "codex_2021_now_growth_pullback_rebound_3x2",
        "codex_2021_now_index_confirmed_acceleration_3x2",
        "codex_2021_now_intraday_repair_reclaim_3x2",
        "codex_2021_now_opening_gap_rejection_3x2",
        "codex_2021_now_post_burst_flag_reclaim_3x2",
        "codex_2021_now_trend_pullback_reentry_3x2",
        "codex_2024_2025_shock_reclaim_confirm",
    ),
)
def test_group_c_shared_executor_preserves_owner_outputs(owner: str) -> None:
    descriptor = load_strategy_descriptor(
        f"web.strategy_library.{owner}.strategy",
        reload_module=True,
    )
    frame = _panel_frame()
    spec = get_strategy_spec(module=descriptor.strategy)
    legacy_run = run_panel_strategy(descriptor.strategy, frame, spec=spec)
    panel = PricePanel.from_frame(
        frame.sort_values(["stock_code", "trade_date"], kind="mergesort")
    )

    result = DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=descriptor.strategy,
        spec=spec,
        profile_timing=False,
        timings={},
    ).execute(panel)

    assert result.feature_execution_path == "shared"
    assert result.feature_node_count == len(descriptor.plan.shared_plan.feature_plan.nodes)
    assert result.feature_names == legacy_run.feature_names
    for name in legacy_run.feature_names:
        assert np.array_equal(
            result.column_store.column(name),
            legacy_run.store.column(name),
            equal_nan=True,
        ), name
    np.testing.assert_array_equal(result.buy_raw, legacy_run.buy_raw)
    np.testing.assert_array_equal(result.sell_raw, legacy_run.sell_raw)


@pytest.mark.parametrize(
    "owner",
    (
        "codex_2024_2026_qualified_reclaim_chase",
        "codex_2024_now_ret400_win55_2x2",
        "codex_chase_dd_control_breakout",
        "codex_chase_momentum_breakout",
        "codex_focus_medium_frontier_ge2",
        "codex_fresh_accel_chase_breakout",
        "codex_post_burst_quiet_reclaim",
    ),
)
def test_group_d_shared_executor_preserves_owner_outputs(owner: str) -> None:
    descriptor = load_strategy_descriptor(
        f"web.strategy_library.{owner}.strategy",
        reload_module=True,
    )
    frame = _panel_frame()
    spec = get_strategy_spec(module=descriptor.strategy)
    legacy_run = run_panel_strategy(descriptor.strategy, frame, spec=spec)
    panel = PricePanel.from_frame(
        frame.sort_values(["stock_code", "trade_date"], kind="mergesort")
    )

    result = DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=descriptor.strategy,
        spec=spec,
        profile_timing=False,
        timings={},
    ).execute(panel)

    assert result.feature_execution_path == "shared"
    assert result.feature_node_count == len(descriptor.plan.shared_plan.feature_plan.nodes)
    assert result.feature_names == legacy_run.feature_names
    for name in legacy_run.feature_names:
        assert np.array_equal(
            result.column_store.column(name),
            legacy_run.store.column(name),
            equal_nan=True,
        ), name
    np.testing.assert_array_equal(result.buy_raw, legacy_run.buy_raw)
    np.testing.assert_array_equal(result.sell_raw, legacy_run.sell_raw)
