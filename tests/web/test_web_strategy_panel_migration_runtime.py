from __future__ import annotations

from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backtest.engines.decision_program_executor import DecisionProgramExecutor
from backtest.panel_native import PricePanel
from core.caching.plan_cache import ExecutionCache
from core.constants import COL_UNIVERSE_ELIGIBLE
from strategies.api import load_strategy_descriptor
from strategies.spec import get_strategy_spec
from strategies.strategy_loader import import_strategy_module
from tests.support.panel_native_fixtures import run_panel_strategy
from tests.support.panel_native_fixtures import strategy_contract_panel as _panel_frame
from tests.support.web_strategy_inventory import all_active_v1_strategy_modules
from tools.audit_module_inventory import audit_inventory

ROOT = Path(__file__).resolve().parents[2]
PRICE_COLUMNS = ("trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount")

pytestmark = pytest.mark.integration


ALL_ACTIVE_V1_STRATEGIES = all_active_v1_strategy_modules(ROOT, include_session_drafts=True)
PUBLISHED_PANEL_MODULES = tuple(
    name for name in ALL_ACTIVE_V1_STRATEGIES if name.startswith("strategy_library.published.")
)


def test_template_shared_executor_node_cache_cold_warm_input_edit_exact() -> None:
    descriptor = load_strategy_descriptor("strategies.templates.native_feature_graph_template", reload_module=True)
    frame = _panel_frame()
    spec = get_strategy_spec(module=descriptor.strategy)
    panel = PricePanel.from_frame(frame.sort_values(["stock_code", "trade_date"], kind="mergesort"))
    baseline = DecisionProgramExecutor(
        descriptor=descriptor, strategy=descriptor.strategy, spec=spec, profile_timing=False, timings={}
    ).execute(panel)
    identity = {
        "snapshot_identity": {
            "dataset_id": "fixture-native-template",
            "content_sha256": "a" * 64,
            "manifest_sha256": "b" * 64,
            "semantic_fingerprint": "c" * 64,
            "source_config_hash": "d" * 64,
            "pit_identity": "pit-fixture",
            "sidecar_hash": "e" * 64,
            "row_space_hash": "rows-fixture",
        },
        "row_space_identity": "rows-fixture",
        "window": {"start_date": "2024-01-02", "end_date": "2024-09-06"},
    }
    cache = ExecutionCache(max_node_entries=64)

    cold = DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=descriptor.strategy,
        spec=spec,
        profile_timing=False,
        timings={},
        execution_cache=cache,
        node_cache_identity=identity,
    ).execute(panel)
    cold_stats = cache.stats()
    assert cold_stats["node_computations"] == cold.feature_node_count
    assert cold_stats["node_misses"] == cold.feature_node_count

    warm = DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=descriptor.strategy,
        spec=spec,
        profile_timing=False,
        timings={},
        execution_cache=cache,
        node_cache_identity=identity,
    ).execute(panel)
    warm_stats = cache.stats()
    assert warm_stats["node_computations"] == cold.feature_node_count
    assert warm_stats["node_hits"] == cold.feature_node_count
    assert warm_stats["node_hit_bytes"] > 0

    edited_identity = dict(identity)
    edited_identity["row_space_identity"] = "rows-fixture-edited"
    edited_identity["snapshot_identity"] = {**identity["snapshot_identity"], "row_space_hash": "rows-fixture-edited"}
    edited = DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=descriptor.strategy,
        spec=spec,
        profile_timing=False,
        timings={},
        execution_cache=cache,
        node_cache_identity=edited_identity,
    ).execute(panel)
    assert cache.stats()["node_computations"] == cold.feature_node_count * 2

    for candidate in (cold, warm, edited):
        for name in baseline.feature_names:
            np.testing.assert_allclose(
                candidate.column_store.column(name), baseline.column_store.column(name), equal_nan=True
            )
        np.testing.assert_array_equal(candidate.buy_raw, baseline.buy_raw)
        np.testing.assert_array_equal(candidate.sell_raw, baseline.sell_raw)


def test_active_v1_strategy_modes_and_capabilities_are_fully_inventoried() -> None:
    modes: Counter[str] = Counter()
    capabilities: Counter[str] = Counter()
    for module_name in ALL_ACTIVE_V1_STRATEGIES:
        descriptor = load_strategy_descriptor(module_name, reload_module=True)
        modes.update([str(descriptor.strategy.STRATEGY_META.get("execution_mode", "panel")).casefold()])
        capabilities.update(descriptor.requirements.capabilities)

    inventory = audit_inventory(root=ROOT)
    assert inventory["ok"], inventory["failures"]
    expected = inventory["counts"]["strategies"]
    assert len(ALL_ACTIVE_V1_STRATEGIES) == expected["loaded_owners"]
    assert modes == Counter({mode: expected[mode] for mode in ("panel", "single", "fixed_rebalance")})
    assert capabilities == Counter(expected["capabilities"])


@pytest.mark.parametrize("stock_count", [1, 3])
def test_generated_family_range_is_row_aligned_and_matches_direct_price_windows(stock_count):
    from tests.support.strategy_cases.family_features import compute_family_features

    frame = _panel_frame(periods=9).iloc[: stock_count * 9].copy()
    frame.index = np.arange(len(frame)) * 7 + 101
    frame = frame.sample(frac=1.0, random_state=17)
    untouched = frame.copy(deep=True)
    actual = compute_family_features(frame, "post_burst_flag")
    expected = pd.Series(np.nan, index=frame.index, name="range_5")
    for code in sorted(frame["stock_code"].unique()):
        stock = frame.loc[frame["stock_code"].eq(code)].sort_values("trade_date")
        for offset in range(4, len(stock)):
            window = stock.iloc[offset - 4 : offset + 1]
            expected.loc[stock.index[offset]] = max(window["high"]) / min(window["low"]) - 1.0
    pd.testing.assert_series_equal(actual["range_5"], expected, check_exact=True)
    pd.testing.assert_frame_equal(frame, untouched)


def test_published_stock_episodes_reset_waiting_periods_at_each_stock() -> None:
    stock_ids = np.repeat([0, 1], [5, 4])
    entries = np.array([True, True, False, True, True, True, True, False, True])
    phases = np.array([0, 0, 0, 1, 1, 0, 0, 0, 0])
    horizons = np.array([2, 1])
    expected = np.array([True, False, False, True, False, True, False, False, True])
    for module_name in PUBLISHED_PANEL_MODULES:
        guard = getattr(import_strategy_module(module_name), "stock_episode_guard", None)
        if guard is not None:
            np.testing.assert_array_equal(guard(entries, phases, stock_ids, horizons), expected, err_msg=module_name)


@pytest.mark.parametrize(
    "module_name", ALL_ACTIVE_V1_STRATEGIES, ids=lambda module_name: module_name.replace("strategy_library.", "", 1)
)
def test_each_active_v1_panel_strategy_executes_the_full_panel_pipeline(module_name: str) -> None:
    descriptor = load_strategy_descriptor(module_name, reload_module=True)
    strategy = descriptor.strategy
    spec = get_strategy_spec(module=strategy)
    mode = str(strategy.STRATEGY_META.get("execution_mode", "panel")).casefold()
    if mode != "panel":
        pytest.skip(f"{mode} uses a separate V1 execution contract")
    if descriptor.plan.uses_target_weights:
        pytest.skip("target_weight uses the dedicated close-decision/next-open ledger contract")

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
    if module_name in PUBLISHED_PANEL_MODULES:
        eligible = ordered.assign(**{COL_UNIVERSE_ELIGIBLE: True})
        explicit = run_panel_strategy(strategy, eligible, spec=spec).signal_frame()
        pd.testing.assert_frame_equal(explicit.drop(columns=COL_UNIVERSE_ELIGIBLE), expected)
    assert len(expected) == len(ordered)
    assert not expected.duplicated(["stock_code", "trade_date"]).any()
    assert expected_run.feature_names
    assert expected["buy_signal_raw"].dtype == bool
    assert expected["sell_signal_raw"].dtype == bool

    normalized_input = untouched.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    pd.testing.assert_frame_equal(
        expected.loc[:, PRICE_COLUMNS], normalized_input.loc[:, PRICE_COLUMNS], check_dtype=False
    )

    if spec.feature_scope == "stock":
        combined_features = expected_run.feature_frame()
        combined_features = combined_features.loc[combined_features["stock_code"].eq("300001.SZ")].reset_index(
            drop=True
        )
        pd.testing.assert_frame_equal(combined_features, solo_run.feature_frame(), check_dtype=False)

    full_prefix_features = (
        expected_run.feature_frame()
        .loc[expected_run.feature_frame()["trade_date"].isin(prefix_dates)]
        .reset_index(drop=True)
    )
    pd.testing.assert_frame_equal(full_prefix_features, prefix_run.feature_frame(), check_dtype=False)

    causal_signal_columns = ["trade_date", "stock_code", "buy_signal_raw", "sell_signal_raw"]
    causal_signal_columns.extend(
        column
        for column, _ascending in spec.sort_spec
        if column in expected.columns and column not in causal_signal_columns
    )
    full_prefix_signals = expected.loc[expected["trade_date"].isin(prefix_dates), causal_signal_columns].reset_index(
        drop=True
    )
    pd.testing.assert_frame_equal(
        full_prefix_signals, prefix_run.signal_frame().loc[:, causal_signal_columns], check_dtype=False
    )

    if spec.feature_scope == "stock" and not descriptor.advanced.cross_section_specs:
        combined_signals = expected.loc[expected["stock_code"].eq("300001.SZ")].reset_index(drop=True)
        pd.testing.assert_frame_equal(combined_signals, solo_run.signal_frame(), check_dtype=False)
