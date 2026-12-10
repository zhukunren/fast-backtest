from __future__ import annotations

import json

import pytest

from web import server

WORKSPACE_PATHS = ("/", "/strategies", "/strategies/", "/factors", "/factors/")


@pytest.fixture
def frontend_dist(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    manifest = dist / ".vite" / "manifest.json"
    manifest.parent.mkdir(parents=True)
    monkeypatch.setattr(server, "_frontend_dist_root", dist)
    monkeypatch.delenv("WEB_VUE_DEV_SERVER", raising=False)
    return dist


def test_server_entry_exposes_independent_strategy_and_factor_workspace_pages(frontend_dist) -> None:
    asset = frontend_dist / "assets" / "workspace.js"
    asset.parent.mkdir()
    asset.write_text("window.workspaceReady = true;", encoding="utf-8")
    (frontend_dist / ".vite" / "manifest.json").write_text(
        json.dumps({"index.html": {"isEntry": True, "file": "assets/workspace.js"}}), encoding="utf-8"
    )
    client = server.app.test_client()
    for path in WORKSPACE_PATHS:
        response = client.get(path)
        assert response.status_code == 200, path
        assert b"frontend" not in response.data.lower() or b"build not found" not in response.data.lower()
        assert b"/__frontend/assets/workspace.js" in response.data
    assert client.get("/__frontend/assets/workspace.js").data == asset.read_bytes()
    catalog = client.get("/api/factors")
    assert catalog.status_code == 200
    assert catalog.get_json()["schema_version"] == "factor-catalog-v1"
    assert catalog.get_json()["capabilities"]["evaluation"] is False
    assert client.post("/api/factor-runs", json={"target_names": ["factor_a"]}).status_code == 401


def test_workspace_pages_report_missing_frontend_build(frontend_dist) -> None:
    client = server.app.test_client()
    for path in WORKSPACE_PATHS:
        response = client.get(path)
        assert response.status_code == 503
        assert response.data == b"frontend build not found"
