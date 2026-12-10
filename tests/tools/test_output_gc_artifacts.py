from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

from core.runtime.output_lock import output_run_lock
from tools._support.storage import output_gc_artifacts as gc

pytestmark = pytest.mark.unit
NOW = 2_000_000_000.0


def _old_tree(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / "result.json").write_text("{}", encoding="utf-8")
    _age_tree(path)
    return path


def _age_tree(path: Path) -> None:
    for child in sorted(path.rglob("*"), key=lambda item: str(item).casefold()):
        if not child.is_symlink():
            os.utime(child, (NOW - 20 * 86400, NOW - 20 * 86400))
    os.utime(path, (NOW - 20 * 86400, NOW - 20 * 86400))


def _database(root: Path, task_ids: tuple[str, ...] = ()) -> Path:
    path = root / "web/data/task_state.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE web_task_state (task_id TEXT)")
        connection.executemany("INSERT INTO web_task_state VALUES (?)", [(task_id,) for task_id in task_ids])
    return path


def test_artifacts_expire_only_allowlisted_stale_unprotected_content(tmp_path: Path) -> None:
    old = _old_tree(tmp_path / "output/tools/old")
    recent = _old_tree(tmp_path / "output/tools/recent")
    os.utime(recent / "result.json", (NOW - 10, NOW - 10))
    pinned = _old_tree(tmp_path / "output/tools/pinned")
    (pinned / "nested").mkdir()
    (pinned / "nested/PIN").touch()
    _age_tree(pinned)
    active = _old_tree(tmp_path / "output/tools/active_run")
    (active / "ACTIVE").touch()
    _age_tree(active)
    retained = [
        _old_tree(tmp_path / "output" / name / "old")
        for name in (
            "paper_archive",
            "paper_experiments",
            "paper_release",
            "artifact_generations",
            "pipeline",
            "agent_strategy_runs",
        )
    ]
    plan = gc.prune_output_artifacts(repository_root=tmp_path, now=NOW)
    assert plan["summary"]["candidate_count"] == 1
    assert old.is_dir() and plan["removed"] == []

    report = gc.prune_output_artifacts(repository_root=tmp_path, now=NOW, apply=True)
    assert report["summary"]["removed_count"] == 1
    assert not old.exists()
    assert all(path.is_dir() for path in (recent, pinned, active, *retained))


def test_web_runs_keep_task_references_and_installed_strategies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("WEB_TASK_STATE_DB", raising=False)
    names = ["codex-" + digit * 32 for digit in "1234"] + ["test_" + "5" * 32]
    runs = [_old_tree(tmp_path / "output/codex_web_runs" / name) for name in names]
    _database(tmp_path, (names[0], names[1]))  # Both active and completed task records are retained.
    (tmp_path / "strategy_library/published" / names[2].replace("codex-", "codex_")).mkdir(parents=True)
    report = gc.prune_output_artifacts(repository_root=tmp_path, now=NOW, apply=True)
    assert report["summary"]["removed_count"] == 2
    assert all(path.exists() for path in runs[:3])
    assert not runs[3].exists()
    assert not runs[4].exists()


@pytest.mark.parametrize("database_state", ["missing", "corrupt"])
def test_web_state_unavailable_keeps_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, database_state: str) -> None:
    monkeypatch.delenv("WEB_TASK_STATE_DB", raising=False)
    run = _old_tree(tmp_path / "output/codex_web_runs" / ("codex-" + "a" * 32))
    if database_state == "corrupt":
        path = tmp_path / "web/data/task_state.sqlite3"
        path.parent.mkdir(parents=True)
        path.write_text("broken", encoding="utf-8")
    report = gc.prune_output_artifacts(repository_root=tmp_path, now=NOW, apply=True)
    assert run.is_dir()
    assert "web_task_state_unavailable" in report["items"][0]["reasons"]


def test_linked_tree_and_busy_backtest_are_protected(tmp_path: Path) -> None:
    outside = _old_tree(tmp_path / "outside")
    direct_link = tmp_path / "output/tools/direct_link"
    linked = _old_tree(tmp_path / "output/tools/linked")
    direct_link.symlink_to(outside, target_is_directory=True)
    (linked / "external").symlink_to(outside, target_is_directory=True)
    _age_tree(linked)
    busy = _old_tree(tmp_path / "output/tools/busy")
    with output_run_lock(busy):
        _age_tree(busy)
        report = gc.prune_output_artifacts(repository_root=tmp_path, now=NOW, apply=True)
    assert report["summary"]["removed_count"] == 1
    assert outside.exists() and direct_link.is_symlink() and busy.exists()
    assert not linked.exists()
    assert {reason for item in report["items"] for reason in item["reasons"]} >= {
        "source_is_link",
        "backtest_lock_held",
    }


def test_apply_rechecks_new_writes_and_task_references(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WEB_TASK_STATE_DB", raising=False)
    tool = _old_tree(tmp_path / "output/tools/old")
    run_id = "codex-" + "f" * 32
    run = _old_tree(tmp_path / "output/codex_web_runs" / run_id)
    database = _database(tmp_path)
    original = gc._inspect

    def inspect(path: Path, **kwargs):
        item = original(path, **kwargs)
        if item["status"] == "candidate":
            if path == tool:
                os.utime(path / "result.json", (NOW, NOW))
            elif path == run:
                with sqlite3.connect(database) as connection:
                    connection.execute("INSERT INTO web_task_state VALUES (?)", (run_id,))
        return item

    monkeypatch.setattr(gc, "_inspect", inspect)
    report = gc.prune_output_artifacts(repository_root=tmp_path, now=NOW, apply=True)
    assert report["summary"]["removed_count"] == 0
    assert tool.exists() and run.exists()


@pytest.mark.parametrize("retention", [0, -1, float("nan"), float("inf")])
def test_invalid_retention_is_rejected(tmp_path: Path, retention: float) -> None:
    with pytest.raises(ValueError, match="finite and positive"):
        gc.prune_output_artifacts(repository_root=tmp_path, retention_days=retention)


def test_linked_output_namespace_is_rejected(tmp_path: Path) -> None:
    outside = _old_tree(tmp_path / "outside")
    output = tmp_path / "output"
    output.mkdir()
    (output / "tools").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="linked output namespace"):
        gc.prune_output_artifacts(repository_root=tmp_path, now=NOW, apply=True)
    assert outside.is_dir()
