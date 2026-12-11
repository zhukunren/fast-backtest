"""Frozen strategies keep their historical imports through ordinary Python files."""

from __future__ import annotations

from importlib import import_module
from importlib.machinery import PathFinder
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("previous", "current"),
    [
        ("core.array_ops", "core.numerics.array_ops"),
        ("core.dataframe_utils", "core.frames.utils"),
        ("core.date_reduction", "core.numerics.date_reduction"),
    ],
)
def test_frozen_strategy_imports_have_a_physical_module_and_share_the_owner(previous: str, current: str) -> None:
    import core

    package_dir = Path(core.__file__).resolve().parent
    spec = PathFinder.find_spec(previous, [str(package_dir)])
    assert spec is not None and spec.origin is not None
    assert Path(spec.origin).resolve() == package_dir / f"{previous.split('.')[-1]}.py"
    module = import_module(previous)
    assert module is import_module(current)
    assert module.__name__ == current


@pytest.mark.parametrize(
    "name",
    [
        "backtest.engine_batch",
        "core.panel_contracts",
        "web.library_cache",
        "web.codex.request_contract",
        "web.library.catalog",
        "web.shared.task_coordinator",
        "web.tasks.coordinator",
        "tools._support.quality_gate_plan",
    ],
)
def test_retired_module_names_are_absent(name: str) -> None:
    with pytest.raises(ModuleNotFoundError) as error:
        import_module(name)
    assert error.value.name == name or name.startswith(f"{error.value.name}.")


def test_task_progress_keeps_the_projection_and_lease_interfaces() -> None:
    from web.tasks import lease, progress, projection

    assert progress.TaskLease is lease.TaskLease
    for name in ("empty_progress", "snapshot_progress", "start_progress", "cancel_progress", "finish_progress"):
        assert getattr(progress, name) is getattr(projection, name)
