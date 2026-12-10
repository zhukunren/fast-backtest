from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import core.panel.identity as panel_identity
from core.panel.identity import (
    DataIdentityError,
    canonical_manifest_hash,
    dataset_id_for_manifest,
    panel_data_identity,
    semantic_fingerprint,
    source_config_hash,
)
from core.panel.snapshot import publish_panel_snapshot
from core.research_identity import strategy_source_identity

pytestmark = pytest.mark.unit


def _cfg(path: Path) -> SimpleNamespace:
    return SimpleNamespace(
        panel=SimpleNamespace(source="parquet", path=str(path)), paths=SimpleNamespace(repo_root=path.parent)
    )


def _write_panel_pair(root: Path, *, created_at: str, output: str) -> Path:
    root.mkdir(parents=True)
    panel_path = root / "stock_daily.parquet"
    panel_path.write_bytes(b"same logical panel bytes")
    content_sha256 = hashlib.sha256(panel_path.read_bytes()).hexdigest()
    manifest = {
        "format": "parquet",
        "schema_version": 3,
        "created_at_utc": created_at,
        "dataset_type": "daily_a_share_price_panel",
        "source": "mysql_tables",
        "source_table": "mysql_stock_tables",
        "source_db": "stock_data",
        "source_config": {
            "source": "mysql_tables",
            "source_table": "mysql_stock_tables",
            "source_db": "stock_data",
            "output": output,
            "path": output,
            "columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        },
        "output": output,
        "file_sha256": content_sha256,
        "rows": 1,
        "stocks": 1,
        "min_trade_date": "2024-01-02",
        "max_trade_date": "2024-01-02",
        "duplicate_keys": 0,
        "columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    }
    manifest["source_config_hash"] = source_config_hash(manifest)
    manifest["semantic_fingerprint"] = semantic_fingerprint(manifest)
    manifest["dataset_id"] = dataset_id_for_manifest(manifest)
    manifest["canonical_manifest_sha256"] = canonical_manifest_hash(manifest)
    panel_path.with_suffix(".manifest.json").write_text(json.dumps(manifest, ensure_ascii=True), encoding="utf-8")
    return panel_path


def test_panel_identity_ignores_manifest_timestamp_and_absolute_path(tmp_path: Path) -> None:
    first = _write_panel_pair(
        tmp_path / "first", created_at="2026-08-18T00:00:00+00:00", output="D:/first/stock_daily.parquet"
    )
    second = _write_panel_pair(
        tmp_path / "second", created_at="2026-08-19T12:34:56+00:00", output="E:/moved/stock_daily.parquet"
    )

    first_identity = panel_data_identity(_cfg(first), verify_content=False)
    second_identity = panel_data_identity(_cfg(second), verify_content=False)

    for key in (
        "dataset_id",
        "content_sha256",
        "semantic_fingerprint",
        "source_config_hash",
        "manifest_sha256",
        "identity_hash",
    ):
        assert first_identity[key] == second_identity[key]
    assert first_identity["provenance"]["path"] != second_identity["provenance"]["path"]


def test_strategy_source_identity_keeps_path_as_provenance(tmp_path: Path) -> None:
    first_root = tmp_path / "first-repo"
    second_root = tmp_path / "second-repo"
    for root in (first_root, second_root):
        root.mkdir()
        (root / "strategy.py").write_text("VALUE = 1\n", encoding="utf-8")

    first = strategy_source_identity("strategy.py", repo_root=first_root)
    second = strategy_source_identity("strategy.py", repo_root=second_root)

    assert first["path"] == second["path"] == "strategy.py"
    assert first["provenance_path"] != second["provenance_path"]
    assert first["sha256"] == second["sha256"]


def test_normal_panel_identity_does_not_hash_panel_content(monkeypatch, tmp_path: Path) -> None:
    panel_path = _write_panel_pair(
        tmp_path / "panel",
        created_at="2026-08-18T00:00:00+00:00",
        output=str(tmp_path / "panel" / "stock_daily.parquet"),
    )

    monkeypatch.setattr(
        panel_identity,
        "sha256_file",
        lambda _path: (_ for _ in ()).throw(AssertionError("full content hash must not run")),
    )

    identity = panel_data_identity(_cfg(panel_path), verify_content=False)

    assert identity["content_verified"] is False
    assert identity["content_sha256"]


def test_obsolete_manifest_warns_for_normal_run_and_fails_strict(tmp_path: Path) -> None:
    panel_path = _write_panel_pair(
        tmp_path / "panel", created_at="2026-08-18T00:00:00+00:00", output="stock_daily.parquet"
    )
    manifest_path = panel_path.with_suffix(".manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["schema_version"] = 2
    manifest.pop("source_config")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=True), encoding="utf-8")

    with pytest.warns(RuntimeWarning, match="schema is unsupported"):
        identity = panel_data_identity(_cfg(panel_path), verify_content=False)

    assert identity["manifest_consistent"] is False
    assert identity["manifest_sha256"] == ""
    assert identity["source_config_hash"] == ""
    assert identity["content_sha256"] == manifest["file_sha256"]
    assert identity["content_verified"] is False

    with pytest.raises(DataIdentityError, match="schema is unsupported"):
        panel_data_identity(_cfg(panel_path), verify_content=True)


def test_strict_panel_identity_detects_content_change(tmp_path: Path) -> None:
    panel_path = _write_panel_pair(
        tmp_path / "panel",
        created_at="2026-08-18T00:00:00+00:00",
        output=str(tmp_path / "panel" / "stock_daily.parquet"),
    )
    panel_path.write_bytes(b"changed panel content")

    with pytest.raises(DataIdentityError, match="does not match panel content"):
        panel_data_identity(_cfg(panel_path), verify_content=True)


def test_strict_panel_identity_rejects_missing_panel_or_manifest(tmp_path: Path) -> None:
    missing_panel = tmp_path / "missing" / "stock_daily.parquet"
    with pytest.raises(DataIdentityError, match="panel file is missing"):
        panel_data_identity(_cfg(missing_panel), verify_content=True)

    panel_path = tmp_path / "unmanifested" / "stock_daily.parquet"
    panel_path.parent.mkdir(parents=True)
    panel_path.write_bytes(b"panel without manifest")
    with pytest.raises(DataIdentityError, match="manifest is missing or invalid"):
        panel_data_identity(_cfg(panel_path), verify_content=True)


def test_strict_panel_identity_rejects_missing_declared_content_hash(tmp_path: Path) -> None:
    panel_path = _write_panel_pair(
        tmp_path / "panel", created_at="2026-08-18T00:00:00+00:00", output="stock_daily.parquet"
    )
    manifest_path = panel_path.with_suffix(".manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest.pop("file_sha256")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=True), encoding="utf-8")

    with pytest.raises(DataIdentityError, match="file_sha256 is required"):
        panel_data_identity(_cfg(panel_path), verify_content=True)


def test_strict_panel_identity_rejects_missing_stable_manifest_fields(tmp_path: Path) -> None:
    panel_path = _write_panel_pair(
        tmp_path / "panel", created_at="2026-08-18T00:00:00+00:00", output="stock_daily.parquet"
    )
    manifest_path = panel_path.with_suffix(".manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest.pop("dataset_id")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=True), encoding="utf-8")

    with pytest.raises(DataIdentityError, match="dataset_id is required"):
        panel_data_identity(_cfg(panel_path), verify_content=True)


def test_manifest_stable_identity_mismatch_warns_normally_and_fails_strict(tmp_path: Path) -> None:
    panel_path = _write_panel_pair(
        tmp_path / "panel", created_at="2026-08-18T00:00:00+00:00", output="stock_daily.parquet"
    )
    manifest_path = panel_path.with_suffix(".manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["dataset_id"] = "0" * 64
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=True), encoding="utf-8")

    with pytest.warns(RuntimeWarning, match="stable identity fields disagree"):
        identity = panel_data_identity(_cfg(panel_path), verify_content=False)
    assert identity["manifest_consistent"] is False

    with pytest.raises(DataIdentityError, match="stable identity fields disagree"):
        panel_data_identity(_cfg(panel_path), verify_content=True)


def test_strict_panel_identity_rejects_malformed_manifest(tmp_path: Path) -> None:
    panel_path = tmp_path / "panel" / "stock_daily.parquet"
    panel_path.parent.mkdir(parents=True)
    panel_path.write_bytes(b"panel")
    panel_path.with_suffix(".manifest.json").write_text("{not-json", encoding="utf-8")

    with pytest.raises(DataIdentityError, match="manifest is invalid"):
        panel_data_identity(_cfg(panel_path), verify_content=True)


def test_strict_panel_identity_requires_canonical_parquet_source(tmp_path: Path) -> None:
    cfg = SimpleNamespace(
        panel=SimpleNamespace(source="summary_table", path="summary_table"), paths=SimpleNamespace(repo_root=tmp_path)
    )

    with pytest.raises(DataIdentityError, match="requires panel.source=parquet"):
        panel_data_identity(cfg, verify_content=True)


def test_snapshot_current_is_resolved_and_invalid_pointer_fails_closed(tmp_path: Path) -> None:
    source = _write_panel_pair(
        tmp_path / "source", created_at="2026-08-18T00:00:00+00:00", output="stock_daily.parquet"
    )
    snapshot = publish_panel_snapshot(source, source.with_suffix(".manifest.json"), tmp_path / "snapshots")
    cfg = _cfg(tmp_path / "snapshots")
    identity = panel_data_identity(cfg, verify_content=False)
    assert identity["dataset_id"] == snapshot.dataset_id
    assert identity["path"] == str(snapshot.panel_path)

    (tmp_path / "snapshots" / "current.json").write_text("{}", encoding="utf-8")
    with pytest.raises(DataIdentityError, match="current pointer is invalid"):
        panel_data_identity(cfg, verify_content=False)


@pytest.mark.parametrize(
    "extra",
    [
        {"nested": {"z": [None, -0.0, 1.25], "a": {"count": 9}}},
        {"rows_by_stock": {"BBB.SZ": 7, "AAA.SZ": 8}, "columns": ["close", "stock_code"]},
        {"provenance": {"path": "ignored"}, "statistics": {"path": "ignored", "valid": True}},
    ],
)
def test_manifest_identity_matches_public_hashes_with_one_canonicalization(tmp_path, monkeypatch, extra):
    panel = _write_panel_pair(tmp_path / "panel", created_at="2026-08-18", output="panel.parquet")
    manifest_path = panel.with_suffix(".manifest.json")
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload.update(extra)
    expected = {
        "source_config_hash": source_config_hash(payload),
        "semantic_fingerprint": semantic_fingerprint(payload),
        "dataset_id": dataset_id_for_manifest(payload),
        "manifest_sha256": canonical_manifest_hash(payload),
    }
    payload.update({key: value for key, value in expected.items() if key != "manifest_sha256"})
    payload["canonical_manifest_sha256"] = expected["manifest_sha256"]
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")
    unchanged = manifest_path.read_bytes()
    original = panel_identity.canonical_manifest_payload
    calls = []

    def canonical_once(actual):
        calls.append(1)
        return original(actual)

    monkeypatch.setattr(panel_identity, "canonical_manifest_payload", canonical_once)
    identity = panel_data_identity(_cfg(panel), verify_content=True)
    assert calls == [1]
    assert {key: identity[key] for key in expected} == expected
    assert identity["manifest_consistent"] is True
    assert identity["content_verified"] is True
    assert manifest_path.read_bytes() == unchanged
    calls.clear()
    assert panel_identity.validate_manifest_identity_contract(payload) == panel_identity.canonical_source_config(
        payload
    )
    assert calls == [1]


@pytest.mark.parametrize(
    "field", ["source_config_hash", "semantic_fingerprint", "dataset_id", "canonical_manifest_sha256"]
)
def test_shared_identity_derivation_still_checks_every_declared_field(tmp_path, field):
    panel = _write_panel_pair(tmp_path / "panel", created_at="2026-08-18", output="panel.parquet")
    manifest_path = panel.with_suffix(".manifest.json")
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload[field] = "0" * 64
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(DataIdentityError, match=field):
        panel_identity.validate_manifest_identity_contract(payload)
    with pytest.warns(RuntimeWarning, match="stable identity fields disagree"):
        identity = panel_data_identity(_cfg(panel), verify_content=False)
    assert identity["manifest_consistent"] is False
    with pytest.raises(DataIdentityError, match=field):
        panel_data_identity(_cfg(panel), verify_content=True)


def test_single_pass_identity_preserves_case_insensitive_declared_hashes(tmp_path):
    panel = _write_panel_pair(tmp_path / "panel", created_at="2026-08-18", output="panel.parquet")
    manifest_path = panel.with_suffix(".manifest.json")
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected = panel_data_identity(_cfg(panel), verify_content=True)
    for field in ("source_config_hash", "semantic_fingerprint", "dataset_id", "canonical_manifest_sha256"):
        payload[field] = payload[field].upper()
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")
    actual = panel_data_identity(_cfg(panel), verify_content=True)
    for field in ("source_config_hash", "semantic_fingerprint", "dataset_id", "manifest_sha256", "identity_hash"):
        assert actual[field] == expected[field]
