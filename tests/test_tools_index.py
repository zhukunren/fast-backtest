from __future__ import annotations

import re
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
TOOLS_ROOT = ROOT / "tools"
INDEX_PATH = TOOLS_ROOT / "INDEX.md"
PYTHON_LINK_RE = re.compile(r"\]\(([^)#?]+\.py)\)")
MAIN_GUARD_RE = re.compile(r"if __name__\s*==\s*[\"']__main__[\"']")

pytestmark = pytest.mark.unit


def _expected_python_targets() -> set[str]:
    return {
        path.relative_to(TOOLS_ROOT).as_posix()
        for path in sorted(TOOLS_ROOT.rglob("*.py"), key=lambda item: str(item).casefold())
    }


def _indexed_python_targets() -> set[str]:
    text = INDEX_PATH.read_text(encoding="utf-8")
    return {target.replace("\\", "/") for target in PYTHON_LINK_RE.findall(text)}


def test_tools_index_covers_every_python_file() -> None:
    expected = _expected_python_targets()
    indexed = _indexed_python_targets()

    assert sorted(expected - indexed, key=str.casefold) == []
    assert sorted(indexed - expected, key=str.casefold) == []


def test_tools_index_links_resolve() -> None:
    missing = [
        target
        for target in sorted(_indexed_python_targets(), key=str.casefold)
        if not (TOOLS_ROOT / target).is_file()
    ]

    assert missing == []


def test_tools_index_inventory_counts_stay_current() -> None:
    paths = sorted(TOOLS_ROOT.rglob("*.py"), key=lambda item: str(item).casefold())
    direct_count = sum(
        bool(MAIN_GUARD_RE.search(path.read_text(encoding="utf-8-sig")))
        for path in paths
    )
    index_text = INDEX_PATH.read_text(encoding="utf-8")

    assert f"覆盖 {len(paths)} 个 Python 文件" in index_text
    assert f"{direct_count} 个可直接执行入口" in index_text
    assert f"{len(paths) - direct_count} 个内部模块" in index_text
