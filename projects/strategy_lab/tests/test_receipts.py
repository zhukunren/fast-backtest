"""Portable evidence verifies relocated bytes without running/migrating a strategy."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from strategy_lab.candidates import open_candidates
from strategy_lab.cli import fixture, scaffold
from strategy_lab.engine import EngineSession, input_identity, load_profile
from strategy_lab.generation import generate
from strategy_lab.identity import digest, file_sha256, write_json
from strategy_lab.ledger import RunLedger
from strategy_lab.receipts import verify_receipt, write_receipt


def _complete(tmp_path, scope="all"):
    profile = Path(fixture(tmp_path / "data")["profile"])
    source = tmp_path / "batch.py"
    scaffold("panel", source)
    batch = tmp_path / "batch"
    generate(source, batch, count=2, seed=42)
    catalog = open_candidates(batch)
    with catalog.snapshot() as db:
        first = next(catalog.records(db)).candidate_id
    run = tmp_path / "run"
    cfg, _ = load_profile(profile, output_root=run / "runtime")
    ledger = RunLedger(
        run,
        identity={
            "source": catalog.program.source_sha256,
            "input_identity": input_identity(cfg),
            "runtime": {"fixture": True},
            "account_observations": "account-observations-v1",
        },
        candidates=batch / "candidates.sqlite",
        expected_count=2 if scope == "all" else 1,
        selected_candidate_id=first if scope == "single" else None,
        selected_candidates={first} if scope == "selection" else None,
        catalog_source=catalog,
    )
    session = EngineSession(
        cfg,
        catalog.program,
        run,
        feature_cache_bytes=0,
        raw_cache_bytes=1,
        use_raw_cache=False,
        export_observations=True,
    )
    try:
        while task := ledger.claim():
            ledger.complete(task, session.execute(task))
        assert ledger.counts["done"] == ledger.total
    finally:
        session.close()
        ledger.close()
    return run, tmp_path


@pytest.fixture
def completed(tmp_path):
    return _complete(tmp_path)


def test_receipt_verifies_relocated_bundle_without_original_file_access(completed):
    run, root = completed
    target, bundle = root / "evidence/receipt.json", root / "relocated"
    result = write_receipt(run, target, artifact_root=root, bundle=bundle)
    assert result["bundle"]["ok"]
    assert result["bundle"]["task_set_verified"]
    assert verify_receipt(bundle / "receipt.json", artifact_root=bundle)["files_verified"] > 5
    content = target.read_text(encoding="utf-8")
    assert str(root) not in content
    original = root / "data/panel.parquet"
    original.write_bytes(original.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="missing or changed"):
        verify_receipt(target, artifact_root=root)
    assert verify_receipt(bundle / "receipt.json", artifact_root=bundle)["ok"]


@pytest.mark.parametrize("scope", ["single", "selection"])
def test_receipt_requires_the_selected_task_set(tmp_path, scope):
    run, root = _complete(tmp_path, scope)
    target = root / "receipt.json"
    write_receipt(run, target, artifact_root=root)
    assert verify_receipt(target, artifact_root=root)["task_set_verified"]
    receipt = json.loads(target.read_text(encoding="utf-8"))
    assert receipt["task_set"]["count"] == 1
    assert receipt["candidate_catalog"]["count"] == 2


def test_receipt_rejects_deleted_task_and_allows_retry_after_repair(completed):
    run, root = completed
    target = root / "receipt.json"
    with closing(sqlite3.connect(run / "run.sqlite")) as db:
        row = db.execute("SELECT * FROM tasks WHERE seq=1").fetchone()
        with db:
            db.execute("DELETE FROM tasks WHERE seq=1")
        with pytest.raises(ValueError, match="expected task count"):
            write_receipt(run, target, artifact_root=root)
        assert not target.exists()
        with db:
            db.execute("INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?)", row)
    write_receipt(run, target, artifact_root=root)
    assert verify_receipt(target, artifact_root=root)["task_set_verified"]


def test_verify_receipt_rejects_changed_task_with_same_count_and_fresh_file_hash(completed):
    run, root = completed
    target = root / "receipt.json"
    write_receipt(run, target, artifact_root=root)
    receipt = json.loads(target.read_text(encoding="utf-8"))
    entry = next(item for item in receipt["files"] if item["role"] == "complete_ledger_snapshot")
    archive = root / entry["path"]
    with closing(sqlite3.connect(archive)) as db, db:
        db.execute("UPDATE tasks SET parameters_json='{}' WHERE seq=1")
    entry.update(bytes=archive.stat().st_size, sha256=file_sha256(archive))
    receipt.pop("identity")
    receipt["identity"] = digest(receipt)
    write_json(target, receipt)
    with pytest.raises(ValueError, match="frozen task set"):
        verify_receipt(target, artifact_root=root)


def test_receipt_rejects_missing_declared_observation_content(completed):
    run, root = completed
    with closing(sqlite3.connect(run / "observations.sqlite")) as db, db:
        db.execute("DELETE FROM observations")
    with pytest.raises(ValueError, match="observation evidence is missing"):
        write_receipt(run, root / "receipt.json", artifact_root=root)


def test_legacy_receipt_still_checks_counts_with_historical_scope(completed):
    run, root = completed
    path = run / "run_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest.pop("task_set")
    manifest["schema_version"] = 2
    write_json(path, manifest)
    with closing(sqlite3.connect(run / "run.sqlite")) as db, db:
        db.execute("DELETE FROM metadata WHERE key='task_set'")
    target = root / "receipt.json"
    write_receipt(run, target, artifact_root=root)
    checked = verify_receipt(target, artifact_root=root)
    assert checked["ok"] and not checked["task_set_verified"]
    with closing(sqlite3.connect(run / "run.sqlite")) as db, db:
        db.execute("DELETE FROM tasks WHERE seq=1")
    with pytest.raises(ValueError, match="expected task count"):
        write_receipt(run, root / "short.json", artifact_root=root)


def test_receipt_rejects_path_escape_and_declared_ledger_mismatch(completed):
    run, root = completed
    target = root / "evidence/receipt.json"
    write_receipt(run, target, artifact_root=root)
    record = json.loads(target.read_text(encoding="utf-8"))
    record["files"][0]["path"] = "../outside"
    record.pop("identity")
    record["identity"] = digest(record)
    write_json(root / "bad_path.json", record)
    with pytest.raises(ValueError, match="escapes"):
        verify_receipt(root / "bad_path.json", artifact_root=root)
    record = json.loads(target.read_text(encoding="utf-8"))
    record["counts"] = {"done": 999}
    record.pop("identity")
    record["identity"] = digest(record)
    write_json(root / "bad_binding.json", record)
    with pytest.raises(ValueError, match="declared binding"):
        verify_receipt(root / "bad_binding.json", artifact_root=root)


def test_receipt_refuses_unfinished_run_or_output_inside_inputs(completed):
    run, root = completed
    with pytest.raises(ValueError, match="overlap immutable"):
        write_receipt(run, root / "data/receipt.json", artifact_root=root)
    assert not (root / "data/receipt.files").exists()
    with sqlite3.connect(run / "run.sqlite") as db:
        db.execute("UPDATE tasks SET state='pending' WHERE seq=1")
    with pytest.raises(ValueError, match="complete run"):
        write_receipt(run, root / "evidence/receipt.json", artifact_root=root)


@pytest.mark.parametrize("name", [".ENV", "identity.p12", "config.local.ini"])
def test_private_configuration_names_cannot_enter_receipts(completed, name):
    run, root = completed
    private = root / name
    private.write_text("private test fixture", encoding="utf-8")
    with pytest.raises(ValueError, match="private configuration"):
        write_receipt(run, root / "evidence/receipt.json", artifact_root=root, extras=[private])
