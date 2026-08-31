from __future__ import annotations

import ast
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from backtest.allocation.allocator import (
    _initialize_allocation_state,
    _prepare_allocation_inputs,
)
from backtest.allocation.state import AllocationResultProjector
from backtest.allocation.transition import AllocationTransitionOwner
from tests_support.panel_native_fixtures import make_panel_selection


ROOT = Path(__file__).resolve().parents[1]


def _runtime(*, allow_missing_stock_data: bool = False):
    cfg = SimpleNamespace(
        run=SimpleNamespace(
            allow_missing_stock_data=allow_missing_stock_data,
            quiet=True,
        ),
        portfolio=SimpleNamespace(
            diversify_group_by="none",
            enable_group_diversify=False,
            max_per_group_per_day=0,
            group_cap_fallback="relax",
            empty_reentry_mode="fill_all",
            slot_assignment_mode="fixed",
        ),
        trade_constraints=SimpleNamespace(
            enable_no_trade_day=False,
            enable_limit=False,
            limit_up_pct=0.098,
            limit_down_pct=0.098,
            require_next_bar=True,
        ),
    )
    execution_policy = SimpleNamespace(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    spec = SimpleNamespace(portfolio_num_j=1, portfolio_num_i=1)
    return cfg, execution_policy, spec


def _prepared_owner(*, allow_missing_stock_data: bool = False):
    trade_days = pd.date_range("2024-01-02", periods=3, freq="D")
    price_frame = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * len(trade_days),
            "open": [10.0, 10.1, 10.2],
            "high": [10.5, 10.6, 10.7],
            "low": [9.5, 9.6, 9.7],
            "close": [10.2, 10.3, 10.4],
            "volume": [1000.0, 1000.0, 1000.0],
            "direction": ["buy", "sell", ""],
        }
    )
    selected = pd.DataFrame(
        {
            "trade_date": [trade_days[0]],
            "stock_code": ["AAA.SZ"],
        }
    )
    panel, selection = make_panel_selection(
        {"AAA.SZ": price_frame},
        selected,
    )
    cfg, execution_policy, spec = _runtime(
        allow_missing_stock_data=allow_missing_stock_data
    )
    inputs = _prepare_allocation_inputs(
        selection=selection,
        quote_store=panel.quote_store(),
        trade_days=trade_days,
        execution_policy=execution_policy,
        cfg=cfg,
        spec=spec,
    )
    state, diagnostics = _initialize_allocation_state(inputs)
    return (
        AllocationTransitionOwner(inputs, state, diagnostics),
        state,
        diagnostics,
        trade_days,
    )


def test_transition_owner_assigns_segment_and_schedules_revisit() -> None:
    owner, state, diagnostics, trade_days = _prepared_owner()

    owner.process_trade_day(0)

    rows = state.rows_list[0]
    assert [pd.Timestamp(row["trade_date"]) for row in rows] == list(trade_days)
    assert [row["stock_code"] for row in rows] == ["AAA.SZ"] * 3
    assert [row["direction"] for row in rows] == ["buy", None, "sell"]
    assert state.avail_by_day_idx == [[], [], [0]]
    assert diagnostics.to_dict()["skip_missing_price"] == 0


def test_transition_owner_is_noop_when_no_slot_is_scheduled() -> None:
    owner, state, diagnostics, _trade_days = _prepared_owner()
    state.avail_by_day_idx = [[] for _ in state.avail_by_day_idx]
    rows_before = deepcopy(state.rows_list)
    diagnostics_before = diagnostics.to_dict()

    owner.process_trade_day(0)

    assert state.rows_list == rows_before
    assert state.avail_by_day_idx == [[], [], []]
    assert diagnostics.to_dict() == diagnostics_before


def test_transition_owner_rolls_forward_empty_slot_after_missing_price() -> None:
    owner, state, diagnostics, trade_days = _prepared_owner(
        allow_missing_stock_data=True
    )

    def missing_price(_code: str):
        raise KeyError("missing")

    state.get_price_meta = missing_price
    owner.process_trade_day(0)

    rows = state.rows_list[0]
    assert [pd.Timestamp(row["trade_date"]) for row in rows] == list(trade_days[:2])
    assert [row["stock_code"] for row in rows] == [None, None]
    assert state.avail_by_day_idx == [[], [0], []]
    assert diagnostics.skip_missing_price == 1
    assert diagnostics.warn_missing_price == 0


def test_allocation_result_projector_preserves_frames_and_diagnostics() -> None:
    owner, state, diagnostics, trade_days = _prepared_owner()
    owner.process_trade_day(0)

    result = AllocationResultProjector(owner.inputs, state, diagnostics).build()

    assert list(result.trading_dfs) == ["df_1_1"]
    frame = result.trading_dfs["df_1_1"]
    assert frame["trade_date"].tolist() == list(trade_days)
    assert frame["stock_code"].tolist() == ["AAA.SZ"] * 3
    assert frame["direction"].tolist() == ["buy", None, "sell"]
    assert result.diagnostics == diagnostics.to_dict()


def test_allocation_transition_owner_keeps_one_way_dependency() -> None:
    def imported_modules(relative_path: str) -> set[str]:
        tree = ast.parse((ROOT / relative_path).read_text(encoding="utf-8"))
        return {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }

    transition_imports = imported_modules("backtest/allocation/transition.py")
    state_imports = imported_modules("backtest/allocation/state.py")
    allocator_imports = imported_modules("backtest/allocation/allocator.py")

    assert "allocator" not in transition_imports
    assert "allocator" not in state_imports
    assert {"state", "transition"} <= allocator_imports


def test_allocation_implementation_files_stay_below_500_lines() -> None:
    relative_paths = (
        "backtest/allocation/allocator.py",
        "backtest/allocation/state.py",
        "backtest/allocation/transition.py",
    )
    line_counts = {
        path: len((ROOT / path).read_text(encoding="utf-8").splitlines())
        for path in relative_paths
    }

    assert {path: lines for path, lines in line_counts.items() if lines >= 500} == {}
