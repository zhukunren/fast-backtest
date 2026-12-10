"""Legacy imports and their domain packages share one module instance."""

from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path

import pytest


@pytest.mark.parametrize("package", ["backtest", "core", "web"])
def test_each_historical_name_resolves_to_one_domain_source(package):
    root = Path(importlib.import_module(package).__file__).resolve().parent
    moves = importlib.import_module(f"{package}._module_moves").MOVED_MODULES
    assert moves
    for previous, current in moves.items():
        canonical = importlib.util.find_spec(current)
        alias = importlib.util.find_spec(f"{package}.{previous}")
        assert canonical is not None and alias is not None, previous
        assert Path(canonical.origin) == Path(alias.origin)
        assert Path(canonical.origin).resolve().is_relative_to(root)
        assert not (root / f"{previous}.py").exists()


@pytest.mark.parametrize(
    ("previous", "current"),
    [
        ("backtest.engine_batch", "backtest.runners.batch"),
        ("backtest.risk_control", "backtest.risk.control"),
        ("backtest.static_allocation", "backtest.allocation.static"),
        ("backtest.slot_broker_risk_fills", "backtest.broker.slot_risk_fills"),
        ("core.panel_contracts", "core.panel.contracts"),
        ("core.local_artifact_paths", "core.runtime.artifact_paths"),
        ("web.codex_request_contract", "web.domains.codex.requests.request_contract"),
        ("web.library_cache", "web.library.cache"),
        ("web.task_states", "web.tasks.states"),
        ("web.codex.request_contract", "web.domains.codex.requests.request_contract"),
        ("web.library.catalog", "web.domains.library.catalog"),
        ("web.tasks.coordinator", "web.tasks.progress"),
        ("web.shared.task_coordinator", "web.shared.research_tasks"),
        ("tools._support.quality_gate_plan", "tools._support.validation.quality_gate_plan"),
    ],
)
def test_previous_module_path_resolves_the_same_owner(previous, current):
    old_spec = importlib.util.find_spec(previous)
    new_spec = importlib.util.find_spec(current)
    assert old_spec is not None and new_spec is not None
    assert Path(old_spec.origin) == Path(new_spec.origin)
    old = importlib.import_module(previous)
    new = importlib.import_module(current)
    assert old is new
    assert old.__name__ == current


def test_task_progress_keeps_the_projection_and_lease_interfaces():
    from web import progress_state, task_coordinator
    from web.tasks import progress

    assert progress.SharedProgressState is task_coordinator.SharedProgressState
    for name in ("empty_progress", "snapshot_progress", "start_progress", "cancel_progress", "finish_progress"):
        assert getattr(progress, name) is getattr(progress_state, name)
