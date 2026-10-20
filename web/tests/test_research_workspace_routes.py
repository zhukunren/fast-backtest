from __future__ import annotations

import json

from web import server


def test_server_entry_exposes_independent_strategy_and_factor_workspace_pages(tmp_path, monkeypatch) -> None:
    dist_root = tmp_path / "frontend_dist"
    manifest = dist_root / ".vite" / "manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"index.html": {"file": "assets/app.js", "isEntry": True}}), encoding="utf-8")
    assets = dist_root / "assets"
    assets.mkdir()
    (assets / "app.js").write_text("// fixture application entry", encoding="utf-8")
    monkeypatch.setattr(server, "_frontend_dist_root", dist_root)
    monkeypatch.delenv("WEB_VUE_DEV_SERVER", raising=False)

    client = server.app.test_client()
    for path in ("/", "/strategies", "/strategies/", "/factors", "/factors/"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert b"/__frontend/assets/app.js" in response.data
        assert b"frontend" not in response.data.lower() or b"build not found" not in response.data.lower()
    catalog = client.get("/api/factors")
    assert catalog.status_code == 200
    assert catalog.get_json()["schema_version"] == "factor-catalog-v1"
    assert catalog.get_json()["capabilities"]["evaluation"] is False
    assert client.post("/api/factor-runs", json={"target_names": ["factor_a"]}).status_code == 401
