from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

import backtest.artifacts.generation_pruning as artifact_generation_pruning
from backtest.artifacts import (
    ArtifactSource,
    current_pointer_path,
    publish_artifact_generation,
    resolve_current_generation,
    stage_artifact_generation,
)
from backtest.artifacts.generation_pruning import (
    plan_generation_prune,
    prune_artifact_generations,
)
from tools import manage_artifact_generations
from tools.inspect_run_artifacts import inspect_artifact_generation


pytestmark = pytest.mark.unit


def _source(
    tmp_path: Path,
    relative_path: str,
    content: str,
    *,
    catalog_key: str,
) -> ArtifactSource:
    source = tmp_path / "sources" / Path(*Path(relative_path).parts)
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(content, encoding="utf-8")
    return ArtifactSource(
        path=source,
        relative_path=relative_path,
        catalog_key=catalog_key,
    )


def test_generation_management_cli_lists_and_atomically_activates(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    output_root = tmp_path / "output"
    for generation_id, content in (("run-a", "first"), ("run-b", "second")):
        source = _source(
            tmp_path,
            "signal_data/merged_signals.csv",
            content,
            catalog_key="decision_artifacts",
        )
        stage_artifact_generation(output_root, generation_id, [source])
        publish_artifact_generation(output_root, generation_id)

    list_rc = manage_artifact_generations.main(
        ["--output-root", str(output_root), "list"]
    )
    listed = json.loads(capsys.readouterr().out)
    activate_rc = manage_artifact_generations.main(
        ["--output-root", str(output_root), "activate", "run-a"]
    )
    activated = json.loads(capsys.readouterr().out)

    assert list_rc == 0
    assert listed["current_generation_id"] == "run-b"
    assert [item["generation_id"] for item in listed["generations"]] == [
        "run-a",
        "run-b",
    ]
    assert activate_rc == 0
    assert activated["activated_generation_id"] == "run-a"
    assert activated["current_pointer_verified"] is True
    assert resolve_current_generation(output_root).generation_id == "run-a"


def test_generation_inspector_accepts_hash_valid_run_result_only_scope(
    tmp_path: Path,
) -> None:
    output_root = tmp_path / "output"
    source = _source(
        tmp_path,
        "signal_data/merged_signals.csv",
        "trade_date,stock_code\n",
        catalog_key="decision_artifacts",
    )
    stage_artifact_generation(output_root, "run-a", [source])
    publish_artifact_generation(output_root, "run-a")

    inspection = inspect_artifact_generation(output_root)

    assert inspection["ok"] is True
    assert inspection["summary"] == {"pass": 1, "warn": 1, "fail": 0}
    assert inspection["artifact_generation"]["scope"] == "run_result_only"


def _publish_prune_fixture(
    tmp_path: Path,
    output_root: Path,
    generation_id: str,
    ready_at: str,
):
    source = _source(
        tmp_path / generation_id,
        "signal_data/merged_signals.csv",
        generation_id,
        catalog_key="decision_artifacts",
    )
    stage_artifact_generation(output_root, generation_id, [source])
    snapshot = publish_artifact_generation(output_root, generation_id)
    ready_path = snapshot.generation_dir / "READY.json"
    ready = json.loads(ready_path.read_text(encoding="utf-8"))
    ready["ready_at"] = ready_at
    ready_path.write_text(
        json.dumps(ready, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return snapshot


def test_generation_prune_protects_current_pin_and_keep_last_deterministically(
    tmp_path: Path,
) -> None:
    output_root = tmp_path / "output"
    for index in range(1, 5):
        _publish_prune_fixture(
            tmp_path,
            output_root,
            f"run-{index}",
            f"2026-01-0{index}T00:00:00+00:00",
        )

    pin_path = (
        output_root
        / "artifact_generations"
        / "v1-schema-v2"
        / "generations"
        / "run-1"
        / "PIN"
    )
    pin_path.write_text("manual pin\n", encoding="utf-8")
    report = plan_generation_prune(
        output_root,
        keep_last=2,
        now=1_800_000_000.0,
    )

    assert report["dry_run"] is True
    assert [item["generation_id"] for item in report["candidates"]] == ["run-2"]
    protected = {
        item["generation_id"]: set(item["reasons"])
        for item in report["protected"]
        if item["kind"] == "generation"
    }
    assert "pin_marker" in protected["run-1"]
    assert "keep_last" in protected["run-3"]
    assert "current" in protected["run-4"]


def test_generation_prune_protects_active_and_fresh_staging(tmp_path: Path) -> None:
    output_root = tmp_path / "output"
    release_root = output_root / "artifact_generations" / "v1-schema-v2"
    staging_root = release_root / ".staging"
    old = staging_root / "old-run"
    fresh = staging_root / "fresh-run"
    active = staging_root / "active-run"
    for path in (old, fresh, active):
        path.mkdir(parents=True)
        (path / ".pending.json").write_text("{}", encoding="utf-8")
    (active / "ACTIVE").write_text("", encoding="utf-8")
    now = 1_800_000_000.0
    os.utime(old / ".pending.json", (now - 10_000, now - 10_000))
    os.utime(fresh / ".pending.json", (now - 10, now - 10))
    os.utime(active / ".pending.json", (now - 10_000, now - 10_000))

    report = plan_generation_prune(
        output_root,
        keep_last=0,
        stale_staging_seconds=100.0,
        now=now,
    )
    staging_candidates = [
        item["generation_id"]
        for item in report["candidates"]
        if item["kind"] == "staging"
    ]
    assert staging_candidates == ["old-run"]
    protected = {
        item["generation_id"]: set(item["reasons"])
        for item in report["protected"]
        if item["kind"] == "staging"
    }
    assert "staging_not_stale" in protected["fresh-run"]
    assert "active_marker" in protected["active-run"]


def test_generation_prune_dry_run_and_apply_have_expected_effect(
    tmp_path: Path,
) -> None:
    output_root = tmp_path / "output"
    for index in range(1, 4):
        _publish_prune_fixture(
            tmp_path,
            output_root,
            f"run-{index}",
            f"2026-02-0{index}T00:00:00+00:00",
        )

    dry_run = prune_artifact_generations(
        output_root,
        keep_last=1,
        now=1_800_000_000.0,
    )
    assert dry_run["dry_run"] is True
    assert dry_run["removed"] == []
    generation_root = (
        output_root / "artifact_generations" / "v1-schema-v2" / "generations"
    )
    assert all(
        (generation_root / item).is_dir()
        for item in ("run-1", "run-2", "run-3")
    )

    applied = prune_artifact_generations(
        output_root,
        keep_last=1,
        apply=True,
        now=1_800_000_000.0,
    )
    assert applied["dry_run"] is False
    assert [Path(item["path"]).name for item in applied["removed"]] == [
        "run-1",
        "run-2",
    ]
    assert not (generation_root / "run-1").exists()
    assert not (generation_root / "run-2").exists()
    assert (generation_root / "run-3").is_dir()


def test_generation_management_cli_prune_dry_run_returns_success(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    output_root = tmp_path / "output"
    _publish_prune_fixture(
        tmp_path,
        output_root,
        "run-1",
        "2026-02-01T00:00:00+00:00",
    )

    return_code = manage_artifact_generations.main(
        [
            "--output-root",
            str(output_root),
            "prune",
            "--keep-last",
            "1",
        ]
    )
    report = json.loads(capsys.readouterr().out)

    assert return_code == 0
    assert report["ok"] is True
    assert report["dry_run"] is True
    assert report["removed"] == []


def test_generation_prune_fails_safe_when_current_pointer_is_corrupt(
    tmp_path: Path,
) -> None:
    output_root = tmp_path / "output"
    for index in range(1, 3):
        _publish_prune_fixture(
            tmp_path,
            output_root,
            f"run-{index}",
            f"2026-03-0{index}T00:00:00+00:00",
        )
    current_path = current_pointer_path(output_root)
    current_path.write_text("not json", encoding="utf-8")

    report = plan_generation_prune(
        output_root,
        keep_last=0,
        now=1_800_000_000.0,
    )
    assert report["candidates"] == []
    assert report["current_pointer_error"]
    assert all(
        "current_pointer_unreadable" in item["reasons"]
        for item in report["protected"]
        if item["kind"] == "generation"
    )


def test_generation_prune_fails_safe_when_current_and_ready_hashes_differ(
    tmp_path: Path,
) -> None:
    output_root = tmp_path / "output"
    for index in range(1, 3):
        _publish_prune_fixture(
            tmp_path,
            output_root,
            f"run-{index}",
            f"2026-04-0{index}T00:00:00+00:00",
        )
    current_path = current_pointer_path(output_root)
    current = json.loads(current_path.read_text(encoding="utf-8"))
    current["manifest_sha256"] = "0" * 64
    current_path.write_text(json.dumps(current), encoding="utf-8")

    report = plan_generation_prune(output_root, keep_last=0)

    assert report["candidates"] == []
    assert "hashes differ" in report["current_pointer_error"]
    assert all(
        "current_pointer_unreadable" in item["reasons"]
        for item in report["protected"]
        if item["kind"] == "generation"
    )


def test_generation_prune_rechecks_staging_freshness_before_apply(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_root = tmp_path / "output"
    staging = (
        output_root
        / "artifact_generations"
        / "v1-schema-v2"
        / ".staging"
        / "run-old"
    )
    staging.mkdir(parents=True)
    old_epoch = time.time() - 10_000.0
    os.utime(staging, (old_epoch, old_epoch))
    planned = plan_generation_prune(
        output_root,
        keep_last=0,
        stale_staging_seconds=3_600.0,
    )
    assert [item["generation_id"] for item in planned["candidates"]] == [
        "run-old"
    ]

    os.utime(staging, None)
    monkeypatch.setattr(
        artifact_generation_pruning,
        "plan_generation_prune",
        lambda *args, **kwargs: planned,
    )
    applied = artifact_generation_pruning.prune_artifact_generations(
        output_root,
        keep_last=0,
        stale_staging_seconds=3_600.0,
        apply=True,
    )

    assert staging.is_dir()
    assert applied["removed"] == []
    assert any(
        "staging_not_stale_at_apply" in item["reasons"]
        for item in applied["protected"]
    )
