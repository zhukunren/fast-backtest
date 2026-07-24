from __future__ import annotations

import json
from pathlib import Path

from tools.audit_frontend_bundle import audit_frontend_bundle


def _write_manifest(root: Path, files: dict[str, bytes]) -> None:
    assets = root / "assets"
    assets.mkdir(parents=True)
    manifest = {}
    for index, (name, content) in enumerate(files.items()):
        (assets / name).write_bytes(content)
        manifest[f"entry-{index}"] = {"file": f"assets/{name}"}
    manifest_root = root / ".vite"
    manifest_root.mkdir()
    (manifest_root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_frontend_bundle_audit_accepts_chunks_within_limit(tmp_path) -> None:
    _write_manifest(tmp_path, {"small.js": b"x" * 10})

    payload = audit_frontend_bundle(tmp_path, max_js_bytes=10)

    assert payload["ok"] is True
    assert payload["largest_chunk_bytes"] == 10


def test_frontend_bundle_audit_rejects_oversized_chunk(tmp_path) -> None:
    _write_manifest(tmp_path, {"large.js": b"x" * 11})

    payload = audit_frontend_bundle(tmp_path, max_js_bytes=10)

    assert payload["ok"] is False
    assert payload["violations"][0]["kind"] == "javascript_chunk_too_large"


def test_frontend_bundle_audit_rejects_missing_build(tmp_path) -> None:
    payload = audit_frontend_bundle(tmp_path / "missing")

    assert payload["ok"] is False
    assert payload["violations"][0]["kind"] == "frontend_manifest_invalid"


def test_frontend_bundle_audit_rejects_missing_manifest_asset(tmp_path) -> None:
    manifest_root = tmp_path / ".vite"
    manifest_root.mkdir()
    (manifest_root / "manifest.json").write_text(
        json.dumps({"entry": {"file": "assets/missing.js"}}),
        encoding="utf-8",
    )

    payload = audit_frontend_bundle(tmp_path)

    assert payload["ok"] is False
    assert payload["violations"][0]["kind"] == "frontend_manifest_asset_missing"
