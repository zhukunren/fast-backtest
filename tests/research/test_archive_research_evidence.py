"""Test archive_research_evidence.py tool."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from tools.archive_research_evidence import (
    _dir_file_count,
    _dir_size,
    _list_evidence_subdirs,
    apply_cleanup,
    plan_cleanup,
)


@pytest.fixture
def mock_evidence_dir(tmp_path: Path) -> Path:
    """Create mock evidence directory structure."""
    evidence = tmp_path / "evidence"
    evidence.mkdir()

    # Create some fake experiment directories with files
    for i, name in enumerate(["exp_old", "exp_recent", "exp_newest"]):
        exp_dir = evidence / name
        exp_dir.mkdir()
        (exp_dir / "result.json").write_text('{"value": 42}')
        (exp_dir / "data.csv").write_text("a,b,c\n1,2,3\n")

        # Set different modification times
        timestamp = time.time() - (i * 86400)  # Each 1 day apart
        os.utime(exp_dir, (timestamp, timestamp))

    return evidence


def test_dir_size_and_count(tmp_path: Path):
    """Test directory size and file count helpers."""
    test_dir = tmp_path / "test"
    test_dir.mkdir()

    (test_dir / "file1.txt").write_text("x" * 100)
    (test_dir / "file2.txt").write_text("y" * 200)
    subdir = test_dir / "sub"
    subdir.mkdir()
    (subdir / "file3.txt").write_text("z" * 50)

    assert _dir_size(test_dir) == 350
    assert _dir_file_count(test_dir) == 3


def test_list_evidence_subdirs(mock_evidence_dir: Path):
    """Test listing evidence subdirectories with metadata."""
    items = _list_evidence_subdirs(mock_evidence_dir)

    assert len(items) == 3
    # Should be sorted by modification time, newest first
    names = [item["name"] for item in items]
    assert "exp_newest" in names
    assert "exp_recent" in names
    assert "exp_old" in names
    # Verify newest is first (smallest timestamp value = most recent)
    assert items[0]["modified"] >= items[-1]["modified"]

    # Check metadata structure
    for item in items:
        assert "name" in item
        assert "path" in item
        assert "modified" in item
        assert "size_bytes" in item
        assert "file_count" in item
        assert item["file_count"] == 2


def test_list_evidence_subdirs_nonexistent(tmp_path: Path):
    """Test listing nonexistent directory returns empty list."""
    items = _list_evidence_subdirs(tmp_path / "nonexistent")
    assert items == []


def test_plan_cleanup_keep_recent(tmp_path: Path):
    """Test planning cleanup with keep-recent strategy."""
    output_root = tmp_path / "output"
    output_root.mkdir()

    # Create mock evidence dirs
    for evidence_name in ["paper_archive", "paper_experiments", "agent_strategy_runs"]:
        evidence_dir = output_root / evidence_name
        evidence_dir.mkdir()
        for i in range(5):
            exp_dir = evidence_dir / f"exp_{i}"
            exp_dir.mkdir()
            (exp_dir / "data.txt").write_text("x" * 1000)
            timestamp = time.time() - (i * 86400)
            os.utime(exp_dir, (timestamp, timestamp))

    # Monkey-patch OUTPUT_ROOT
    import tools.archive_research_evidence as module

    original = module.OUTPUT_ROOT
    try:
        module.OUTPUT_ROOT = output_root

        plan = plan_cleanup(keep_recent=2)

        # 3 evidence dirs * 2 kept each = 6 total kept
        assert plan["summary"]["total_kept"] == 6
        # 3 evidence dirs * 3 removed each = 9 total removed
        assert plan["summary"]["total_removed"] == 9

        for evidence_name, evidence_data in plan["evidence_dirs"].items():
            if evidence_data["exists"]:
                assert len(evidence_data["kept"]) == 2, f"{evidence_name} should keep 2"
                assert len(evidence_data["removed"]) == 3, f"{evidence_name} should remove 3"

    finally:
        module.OUTPUT_ROOT = original


def test_plan_cleanup_keep_names(tmp_path: Path):
    """Test planning cleanup with keep-names strategy."""
    output_root = tmp_path / "output"
    output_root.mkdir()

    evidence_dir = output_root / "paper_archive"
    evidence_dir.mkdir()

    for name in ["baseline", "candidate1", "candidate2", "old_exp"]:
        exp_dir = evidence_dir / name
        exp_dir.mkdir()
        (exp_dir / "data.txt").write_text("x" * 500)

    import tools.archive_research_evidence as module

    original = module.OUTPUT_ROOT
    try:
        module.OUTPUT_ROOT = output_root

        plan = plan_cleanup(keep_names=["baseline", "candidate2"])

        archive_data = plan["evidence_dirs"]["paper_archive"]
        kept_names = {item["name"] for item in archive_data["kept"]}
        removed_names = {item["name"] for item in archive_data["removed"]}

        assert "baseline" in kept_names
        assert "candidate2" in kept_names
        assert "candidate1" in removed_names
        assert "old_exp" in removed_names

    finally:
        module.OUTPUT_ROOT = original


def test_apply_cleanup_removes_directories(tmp_path: Path):
    """Test applying cleanup actually removes directories."""
    output_root = tmp_path / "output"
    output_root.mkdir()

    evidence_dir = output_root / "paper_archive"
    evidence_dir.mkdir()

    keep_dir = evidence_dir / "keep_me"
    keep_dir.mkdir()
    (keep_dir / "data.txt").write_text("important")

    remove_dir = evidence_dir / "remove_me"
    remove_dir.mkdir()
    (remove_dir / "data.txt").write_text("disposable")

    import tools.archive_research_evidence as module

    original = module.OUTPUT_ROOT
    try:
        module.OUTPUT_ROOT = output_root

        plan = plan_cleanup(keep_names=["keep_me"])
        result = apply_cleanup(plan)

        assert keep_dir.exists()
        assert not remove_dir.exists()
        assert len(result["removed_paths"]) == 1
        assert str(remove_dir) in result["removed_paths"]
        assert len(result["errors"]) == 0

    finally:
        module.OUTPUT_ROOT = original


def test_plan_cleanup_combined_strategies(tmp_path: Path):
    """Test combining keep-recent and keep-names."""
    output_root = tmp_path / "output"
    output_root.mkdir()

    evidence_dir = output_root / "paper_archive"
    evidence_dir.mkdir()

    for i, name in enumerate(["baseline", "exp_1", "exp_2", "exp_3", "exp_4"]):
        exp_dir = evidence_dir / name
        exp_dir.mkdir()
        (exp_dir / "data.txt").write_text("x" * 100)
        timestamp = time.time() - (i * 86400)
        os.utime(exp_dir, (timestamp, timestamp))

    import tools.archive_research_evidence as module

    original = module.OUTPUT_ROOT
    try:
        module.OUTPUT_ROOT = output_root

        # Keep 2 most recent + always keep baseline
        plan = plan_cleanup(keep_recent=2, keep_names=["baseline"])

        archive_data = plan["evidence_dirs"]["paper_archive"]
        kept_names = {item["name"] for item in archive_data["kept"]}

        # Should keep: baseline (named) + exp_4, exp_3 (2 most recent after baseline)
        # Note: if baseline is already in top 2, result is 2 total; otherwise 3
        assert "baseline" in kept_names
        assert len(kept_names) >= 2  # At least baseline + 1 recent

    finally:
        module.OUTPUT_ROOT = original
