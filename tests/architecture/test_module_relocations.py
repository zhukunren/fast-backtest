"""Legacy imports and their domain packages share one module instance."""

from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("previous", "current"),
    [
        ("core.panel_contracts", "core.panel.contracts"),
        ("core.local_artifact_paths", "core.runtime.artifact_paths"),
        ("web.codex_request_contract", "web.codex.request_contract"),
        ("web.library_cache", "web.library.cache"),
        ("web.task_states", "web.tasks.states"),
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
