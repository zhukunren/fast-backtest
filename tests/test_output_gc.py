from __future__ import annotations

import os
from pathlib import Path

import pytest

from tools import output_gc


pytestmark = pytest.mark.unit


def _make_file(path: Path, content: str = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_migration_plan_uses_safe_destinations_and_skips_paper_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_root = tmp_path / "output"
    cache_root = tmp_path / "cache"
    temp_root = tmp_path / "temp"
    monkeypatch.setenv("JSHS_CACHE_ROOT", str(cache_root))
    monkeypatch.setenv("JSHS_TMP_ROOT", str(temp_root))
    _make_file(
        output_root / "paper_models" / "Qwen2.5-Coder-1.5B-Instruct" / "weights.bin",
        "weights",
    )
    _make_file(output_root / "agent_runs" / "run-1" / ".worker_cache" / "x", "x")
    _make_file(output_root / "npm-cache" / "index-v5" / "entry", "cache")
    _make_file(output_root / "tools" / "perf_smoke" / "_tmp" / "profile.json", "profile")
    _make_file(output_root / "public_repo_release_check" / "README.md", "copy")
    _make_file(
        output_root / "paper_experiments" / "run-1" / ".worker_cache" / "x",
        "evidence",
    )
    _make_file(output_root / "paper_archive" / "2026-09-01" / "paper_release" / ".worker_cache" / "x", "archived evidence")
    output_root.mkdir(parents=True, exist_ok=True)
    report = output_gc.plan_migration(output_root, stale_seconds=0.0, now=2_000_000_000.0)
    sources = {item["relative_source"] for item in report["items"]}
    assert "paper_models/Qwen2.5-Coder-1.5B-Instruct" in sources
    assert "agent_runs/run-1/.worker_cache" in sources
    assert "npm-cache" in sources
    assert "tools/perf_smoke/_tmp" in sources
    assert "public_repo_release_check" in sources
    assert "paper_experiments/run-1/.worker_cache" not in sources
    assert "paper_archive/2026-09-01/paper_release/.worker_cache" not in sources
    assert all(
        not item["destination"]
        or Path(item["destination"]).resolve().is_relative_to(cache_root.resolve())
        or Path(item["destination"]).resolve().is_relative_to(temp_root.resolve())
        for item in report["items"]
    )


def test_migration_apply_moves_only_candidates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    output_root = tmp_path / "output"
    cache_root = tmp_path / "cache"
    temp_root = tmp_path / "temp"
    monkeypatch.setenv("JSHS_CACHE_ROOT", str(cache_root))
    monkeypatch.setenv("JSHS_TMP_ROOT", str(temp_root))
    source = output_root / "paper_models" / "Qwen2.5-Coder-1.5B-Instruct"
    _make_file(source / "weights.bin", "weights")

    report = output_gc.plan_migration(output_root, stale_seconds=0.0, now=2_000_000_000.0)
    applied = output_gc.apply_migration(report)

    destination = cache_root / "models" / "Qwen2.5-Coder-1.5B-Instruct" / "2e1fd397ee46e1388853d2af2c993145b0f1098a"
    assert not source.exists()
    assert (destination / "weights.bin").read_text(encoding="utf-8") == "weights"
    assert applied["summary"]["moved_count"] == 1

    cleanup = output_gc.plan_migration(output_root, stale_seconds=0.0, now=2_000_000_001.0)
    cleanup_items = {
        item["relative_source"]: item
        for item in cleanup["items"]
    }
    assert cleanup_items["paper_models"]["action"] == "remove"
    output_gc.apply_migration(cleanup)
    assert not (output_root / "paper_models").exists()


def test_temporary_prune_respects_age_pin_active_and_dry_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache_root = tmp_path / "cache"
    temp_root = tmp_path / "temp"
    monkeypatch.setenv("JSHS_CACHE_ROOT", str(cache_root))
    monkeypatch.setenv("JSHS_TMP_ROOT", str(temp_root))
    old = temp_root / "comparisons" / "old"
    fresh = temp_root / "comparisons" / "fresh"
    pinned = temp_root / "comparisons" / "pinned"
    active = temp_root / "comparisons" / "active"
    for path in (old, fresh, pinned, active):
        path.mkdir(parents=True)
    (pinned / "PIN").write_text("", encoding="utf-8")
    (active / "ACTIVE").write_text("", encoding="utf-8")
    old_partial = cache_root / "models" / "weights.incomplete"
    fresh_partial = cache_root / "models" / "fresh.incomplete"
    _make_file(old_partial)
    _make_file(fresh_partial)
    now = 2_000_000_000.0
    for path in (old, pinned, active):
        os.utime(path, (now - 10_000, now - 10_000))
    os.utime(fresh, (now - 10, now - 10))
    os.utime(old_partial, (now - 10_000, now - 10_000))
    os.utime(fresh_partial, (now - 10, now - 10))

    dry_run = output_gc.prune_temporary_storage(
        older_than_seconds=100.0,
        now=now,
        repository_root=tmp_path / "repo",
    )
    candidates = {Path(item["path"]).name for item in dry_run["items"] if item["status"] == "candidate"}
    assert candidates == {"old", "weights.incomplete"}
    assert dry_run["removed"] == []
    assert old.exists() and old_partial.exists()

    applied = output_gc.prune_temporary_storage(
        older_than_seconds=100.0,
        apply=True,
        now=now,
        repository_root=tmp_path / "repo",
    )
    assert not old.exists()
    assert not old_partial.exists()
    assert fresh.exists() and pinned.exists() and active.exists()
    assert applied["summary"]["removed_count"] == 2


def test_temporary_prune_covers_allowlisted_repository_scratch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository_root = tmp_path / "repo"
    cache_root = tmp_path / "cache"
    temp_root = tmp_path / "temp"
    monkeypatch.setenv("JSHS_CACHE_ROOT", str(cache_root))
    monkeypatch.setenv("JSHS_TMP_ROOT", str(temp_root))
    candidates = (
        repository_root / ".ruff_cache",
        repository_root / ".pytest_tmp_case",
        repository_root / "build",
        repository_root / "package.egg-info",
        repository_root / "web" / ".pytest_tmp_case",
        repository_root / "web" / "tmpabcd1234",
        repository_root / "web" / "data" / "pytest_policy",
        repository_root / "app" / "__pycache__",
        repository_root / "backtest" / "artifacts" / "__pycache__",
        repository_root / "tools" / "nested" / ".ruff_cache",
        repository_root / ".tmp" / "scratch",
        temp_root / "perf-smoke" / "old-run",
    )
    for path in candidates:
        _make_file(path / "data.bin")
    pinned = repository_root / ".tmp" / "pinned"
    _make_file(pinned / "PIN")
    ignored = repository_root / "output" / "paper_experiments" / ".pytest_tmp_evidence"
    _make_file(ignored / "evidence.json")
    ignored_cache = repository_root / "web" / "data" / "audit" / "__pycache__"
    _make_file(ignored_cache / "evidence.pyc")
    now = 2_000_000_000.0
    for path in (*candidates, pinned):
        os.utime(path, (now - 10_000, now - 10_000))

    dry_run = output_gc.prune_temporary_storage(
        older_than_seconds=100.0,
        now=now,
        repository_root=repository_root,
    )

    candidate_paths = {
        Path(item["path"])
        for item in dry_run["items"]
        if item["status"] == "candidate"
    }
    assert candidate_paths == {path.resolve() for path in candidates}
    assert dry_run["protected"][0]["path"] == str(pinned.resolve())

    applied = output_gc.prune_temporary_storage(
        older_than_seconds=100.0,
        apply=True,
        now=now,
        repository_root=repository_root,
    )
    assert all(not path.exists() for path in candidates)
    assert pinned.is_dir()
    assert ignored.is_dir()
    assert ignored_cache.is_dir()
    assert applied["summary"]["removed_count"] == len(candidates)


def test_log_cleanup_consolidates_recent_logs_and_removes_expired_logs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository_root = tmp_path / "repo"
    output_root = repository_root / "output"
    legacy_web_root = repository_root / "web" / "data" / "logs"
    central_root = tmp_path / "central-logs"
    monkeypatch.setenv("JSHS_LOG_ROOT", str(central_root))
    now = 2_000_000_000.0
    retention = 30 * 24 * 60 * 60.0

    stale_debug = repository_root / "debug.log"
    recent_web_event = legacy_web_root / "web-20330518.jsonl"
    recent_process = output_root / "web" / "strategy-library-server.stdout.log"
    stale_central = central_root / "misc" / "old.log"
    stale_run_log = central_root / "backtest_old-run.log"
    recent_central = central_root / "web" / "web-20330519.jsonl"
    for path in (
        stale_debug,
        recent_web_event,
        recent_process,
        stale_central,
        stale_run_log,
        recent_central,
    ):
        _make_file(path, path.name)
    for path in (stale_debug, stale_central, stale_run_log):
        os.utime(path, (now - retention - 100, now - retention - 100))
    for path in (recent_web_event, recent_process, recent_central):
        os.utime(path, (now - 10, now - 10))

    plan = output_gc.plan_log_cleanup(
        retention_seconds=retention,
        now=now,
        repository_root=repository_root,
        output_root=output_root,
        legacy_web_log_root=legacy_web_root,
    )

    candidates = {
        (Path(item["source"]).name, item["action"])
        for item in plan["items"]
        if item["status"] == "candidate"
    }
    assert candidates == {
        ("debug.log", "remove"),
        ("old.log", "remove"),
        ("strategy-library-server.stdout.log", "move"),
        ("web-20330518.jsonl", "move"),
    }
    assert any(
        Path(item["source"]).name == "web-20330519.jsonl"
        and "within_retention" in item["reasons"]
        for item in plan["protected"]
    )
    assert stale_debug.is_file() and recent_web_event.is_file()
    assert stale_run_log.is_file()

    applied = output_gc.apply_log_cleanup(plan)

    assert not stale_debug.exists()
    assert not stale_central.exists()
    assert stale_run_log.is_file()
    assert (central_root / "web" / "web-20330518.jsonl").is_file()
    assert (
        central_root
        / "web"
        / "process"
        / "strategy-library-server.stdout.log"
    ).is_file()
    assert recent_central.is_file()
    assert applied["summary"]["moved_count"] == 2
    assert applied["summary"]["removed_count"] == 2


def test_log_cleanup_protects_pinned_central_logs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository_root = tmp_path / "repo"
    output_root = repository_root / "output"
    central_root = tmp_path / "central-logs"
    monkeypatch.setenv("JSHS_LOG_ROOT", str(central_root))
    pinned_dir = central_root / "web" / "pinned"
    pinned_log = pinned_dir / "old.log"
    _make_file(pinned_log)
    (pinned_dir / "PIN").write_text("keep\n", encoding="utf-8")
    now = 2_000_000_000.0
    os.utime(pinned_log, (now - 10_000, now - 10_000))

    report = output_gc.plan_log_cleanup(
        retention_seconds=100.0,
        now=now,
        repository_root=repository_root,
        output_root=output_root,
        legacy_web_log_root=repository_root / "web" / "data" / "logs",
    )

    assert report["summary"]["candidate_count"] == 0
    assert report["protected"][0]["reasons"] == ["pin_marker"]


def test_log_cleanup_removes_only_quiet_identical_migration_duplicates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository_root = tmp_path / "repo"
    output_root = repository_root / "output"
    legacy_web_root = repository_root / "web" / "data" / "logs"
    central_root = tmp_path / "central-logs"
    monkeypatch.setenv("JSHS_LOG_ROOT", str(central_root))
    source = legacy_web_root / "web-20330518.jsonl"
    destination = central_root / "web" / source.name
    divergent_source = output_root / "web" / "server.stdout.log"
    divergent_destination = central_root / "web" / "process" / divergent_source.name
    _make_file(source, "same\n")
    _make_file(destination, "same\n")
    _make_file(divergent_source, "source\n")
    _make_file(divergent_destination, "destination\n")
    now = 2_000_000_000.0
    for path in (source, destination, divergent_source, divergent_destination):
        os.utime(path, (now - 1_000, now - 1_000))

    report = output_gc.plan_log_cleanup(
        retention_seconds=30 * 24 * 60 * 60.0,
        now=now,
        repository_root=repository_root,
        output_root=output_root,
        legacy_web_log_root=legacy_web_root,
    )

    duplicate = next(item for item in report["items"] if item["source"] == str(source.resolve()))
    divergent = next(
        item
        for item in report["items"]
        if item["source"] == str(divergent_source.resolve())
    )
    assert duplicate["status"] == "candidate"
    assert duplicate["action"] == "remove_duplicate"
    assert divergent["status"] == "protected"
    assert divergent["reasons"] == ["destination_exists"]

    applied = output_gc.apply_log_cleanup(report)

    assert not source.exists()
    assert destination.read_text(encoding="utf-8") == "same\n"
    assert divergent_source.is_file()
    assert applied["summary"]["removed_count"] == 1
