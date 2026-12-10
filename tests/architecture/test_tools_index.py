from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from tools._support.module_inventory import render_tools_index, workspace_python_paths

ROOT = Path(__file__).resolve().parents[2]
TOOLS_ROOT = ROOT / "tools"
INDEX_PATH = TOOLS_ROOT / "INDEX.md"
PYTHON_LINK_RE = re.compile(r"\]\(([^)#?]+\.py)\)")

pytestmark = pytest.mark.unit


def _expected_python_targets() -> set[str]:
    return {
        Path(os.path.relpath(ROOT / path, TOOLS_ROOT)).as_posix()
        for path in workspace_python_paths(ROOT)
        if path.startswith(("tools/", "research/paper_q2_study/", "research/eswa_experiments/"))
    }


def _indexed_python_targets() -> set[str]:
    text = INDEX_PATH.read_text(encoding="utf-8")
    return {target.replace("\\", "/") for target in PYTHON_LINK_RE.findall(text)}


def test_tools_index_covers_every_python_file() -> None:
    expected = _expected_python_targets()
    indexed = _indexed_python_targets()

    assert sorted(expected - indexed, key=str.casefold) == []
    assert sorted(indexed - expected, key=str.casefold) == []


def test_tools_index_matches_registry_and_module_documentation() -> None:
    assert INDEX_PATH.read_text(encoding="utf-8") == render_tools_index(ROOT)


def test_tools_index_links_resolve() -> None:
    missing = [
        target for target in sorted(_indexed_python_targets(), key=str.casefold) if not (TOOLS_ROOT / target).is_file()
    ]

    assert missing == []
