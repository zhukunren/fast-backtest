from __future__ import annotations

import configparser
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backtest.engines.decision_program_executor import DecisionProgramExecutor
from backtest.panel_native import PricePanel
from strategies.api import load_strategy_descriptor
from strategies.shared_feature_adapter import CompiledPanelHookPlan
from strategies.spec import get_strategy_spec
from tests_support.panel_native_fixtures import run_panel_strategy
from tests_support.panel_native_fixtures import strategy_contract_panel as _panel_frame
from tests_support.strategy_inventory import active_web_strategy_names

ROOT = Path(__file__).resolve().parents[1]
WEB_STRATEGY_ROOT = ROOT / "web" / "strategy_library"
pytestmark = pytest.mark.integration


def _active_web_panel_modules() -> tuple[str, ...]:
    modules = []
    for name in sorted(active_web_strategy_names(ROOT), key=str.casefold):
        directory = WEB_STRATEGY_ROOT / name
        parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
        parser.read(directory / "config.ini", encoding="utf-8")
        assert parser.get("strategy", "module") == "strategy.py", name
        assert (directory / "strategy.py").is_file(), f"active strategy source missing: {name}"
        if parser.get("portfolio", "engine", fallback="slot_broker") != "target_weight":
            modules.append(f"web.strategy_library.{name}.strategy")
    return tuple(modules)


ACTIVE_WEB_PANEL_STRATEGIES = _active_web_panel_modules()
# Framework coverage must still execute when the user empties the catalog.
STABLE_PANEL_CASES = ("strategies.templates.template", "strategies.templates.native_feature_graph_template")


def test_active_web_strategy_inventory_has_no_duplicate_owners() -> None:
    assert len(ACTIVE_WEB_PANEL_STRATEGIES) == len(set(ACTIVE_WEB_PANEL_STRATEGIES))


@pytest.mark.parametrize("module_name", (*STABLE_PANEL_CASES, *ACTIVE_WEB_PANEL_STRATEGIES))
def test_shared_executor_preserves_each_current_owner_outputs(module_name: str) -> None:
    """Compare paths for the same owner; a similarly named strategy is independent."""
    descriptor = load_strategy_descriptor(module_name, reload_module=True)
    frame = _panel_frame()
    untouched = frame.copy(deep=True)
    spec = get_strategy_spec(module=descriptor.strategy)
    reference = run_panel_strategy(descriptor.strategy, frame, spec=spec)
    panel = PricePanel.from_frame(frame.sort_values(["stock_code", "trade_date"], kind="mergesort"))
    timings = {}
    result = DecisionProgramExecutor(
        descriptor=descriptor, strategy=descriptor.strategy, spec=spec, profile_timing=True, timings=timings
    ).execute(panel)

    feature_plan = descriptor.plan.shared_plan.feature_plan
    if isinstance(feature_plan, CompiledPanelHookPlan):
        assert result.feature_execution_path == "strategy_owned_panel_hook"
        assert result.feature_node_count == 0
    else:
        assert result.feature_execution_path == "shared"
        assert result.feature_node_count == len(feature_plan.nodes)
        assert timings["batch_shared_feature_node_count"] == float(result.feature_node_count)
    assert result.feature_names == reference.feature_names
    for name in reference.feature_names:
        np.testing.assert_array_equal(result.column_store.column(name), reference.store.column(name), err_msg=name)
    np.testing.assert_array_equal(result.buy_raw, reference.buy_raw)
    np.testing.assert_array_equal(result.sell_raw, reference.sell_raw)
    pd.testing.assert_frame_equal(frame, untouched, check_exact=True)
