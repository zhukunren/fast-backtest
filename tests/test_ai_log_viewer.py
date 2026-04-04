from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai.log_viewer import LogViewer


pytestmark = pytest.mark.unit


def test_list_log_files_sorts_case_insensitively(tmp_path: Path) -> None:
    (tmp_path / "z-last.log").write_text("", encoding="utf-8")
    (tmp_path / "Alpha.log").write_text("", encoding="utf-8")
    (tmp_path / "beta.log").write_text("", encoding="utf-8")
    (tmp_path / "ignore.txt").write_text("", encoding="utf-8")

    viewer = LogViewer(tmp_path)

    assert viewer.list_log_files() == [
        "Alpha.log",
        "beta.log",
        "z-last.log",
    ]


def test_list_log_files_returns_empty_for_missing_directory(tmp_path: Path) -> None:
    viewer = LogViewer(tmp_path / "missing")

    assert viewer.list_log_files() == []
