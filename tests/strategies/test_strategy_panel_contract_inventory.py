from __future__ import annotations

import ast
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from core.strategy_catalog import library_sources, strategy_module_from_path
from strategies.api import load_strategy_descriptor
from strategies.spec import get_strategy_spec
from tests.support.panel_native_fixtures import run_panel_strategy, strategy_contract_panel

ROOT = Path(__file__).resolve().parents[2]
RETIRED_PANEL_NAMES = frozenset(
    {
        "TemplateRuntime",
        "build_panel_features",
        "build_panel_signals",
        "create_strategy_class",
        "create_template_runtime",
        "finalize_signals",
    }
)

pytestmark = pytest.mark.integration


@cache
def _strategy_modules(include_experiments: bool) -> tuple[tuple[str, Path], ...]:
    entries: list[tuple[str, Path]] = []
    for path in library_sources(ROOT / "strategy_library", include_experiments=include_experiments):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        if not any(isinstance(node, ast.ClassDef) and node.name == "Strategy" for node in tree.body):
            continue
        module = strategy_module_from_path(path, ROOT)
        assert module is not None, path
        entries.append((module, path))
    return tuple(sorted(entries, key=lambda item: item[0].casefold()))


def pytest_generate_tests(metafunc):
    if "source_path" in metafunc.fixturenames:
        modules = _strategy_modules(metafunc.config.getoption("--include-research-experiments"))
        metafunc.parametrize(("module_name", "source_path"), modules, ids=[name for name, _ in modules])


STABLE_PANEL_STRATEGIES = (
    "strategies.templates.template",
    "strategies.templates.native_feature_graph_template",
    "strategy_library.builtin.offline_smoke",
    "tests.support.strategy_cases.reclaim",
)


def test_active_strategy_inventory_is_sorted_and_nonempty(pytestconfig) -> None:
    modules = [module for module, _ in _strategy_modules(pytestconfig.getoption("--include-research-experiments"))]
    assert modules
    assert modules == sorted(modules, key=str.casefold)
    assert len(modules) == len(set(modules))


def test_active_strategies_load_through_the_v2_contract(module_name: str, source_path: Path) -> None:
    descriptor = load_strategy_descriptor(module_name, reload_module=True)
    strategy = descriptor.strategy
    mode = str(strategy.STRATEGY_META.get("execution_mode", "panel")).strip().casefold()

    assert str(strategy.STRATEGY_META.get("strategy_contract_version")) == "2.0"
    if mode == "panel":
        dynamic = bool(getattr(descriptor.plan, "uses_target_weights", False))
        expected_hooks = {"compute_features"}
        if not dynamic:
            expected_hooks.add("compute_signals")
        assert expected_hooks <= set(descriptor.hooks)
        if dynamic:
            assert "compute_signals" not in descriptor.hooks
            assert descriptor.plan.output_boundaries.selection == ("target_weights",)
            assert descriptor.plan.mode_contract["kind"] == "target_weight_program"
        assert not any(hasattr(strategy, name) for name in RETIRED_PANEL_NAMES)
        tree = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
        referenced_names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        assert not (referenced_names & RETIRED_PANEL_NAMES)
    elif mode == "single":
        assert "build_single_signals" in descriptor.hooks
    elif mode == "fixed_rebalance":
        assert "compute_features" not in descriptor.hooks
        assert "compute_signals" not in descriptor.hooks
    else:
        pytest.fail(f"unsupported active strategy execution_mode={mode!r}")


@pytest.mark.parametrize("module_name", STABLE_PANEL_STRATEGIES)
def test_stable_panel_profiles_execute_formulas_deterministically(module_name: str) -> None:
    descriptor = load_strategy_descriptor(module_name, reload_module=True)
    strategy = descriptor.strategy
    spec = get_strategy_spec(module=strategy)
    ordered = strategy_contract_panel(periods=96)
    shuffled = ordered.sample(frac=1.0, random_state=20260806).reset_index(drop=True)

    expected = run_panel_strategy(strategy, ordered, spec=spec).signal_frame()
    actual = run_panel_strategy(strategy, shuffled, spec=spec).signal_frame()

    pd.testing.assert_frame_equal(actual, expected)
    assert len(actual) == len(ordered)
    score_columns = [name for name, _ascending in spec.sort_spec]
    assert score_columns
    assert {*score_columns, "buy_signal_raw", "sell_signal_raw", "direction"} <= set(actual.columns)
    assert np.isfinite(actual[score_columns].to_numpy(dtype="float64")).all()
    assert actual["buy_signal_raw"].dtype == bool
    assert actual["sell_signal_raw"].dtype == bool
