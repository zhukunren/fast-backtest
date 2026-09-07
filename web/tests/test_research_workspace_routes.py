from __future__ import annotations

from web.server import app


def test_server_entry_exposes_independent_strategy_and_factor_workspace_pages() -> None:
    client = app.test_client()
    for path in ("/", "/strategies", "/strategies/", "/factors", "/factors/"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert b"frontend" not in response.data.lower() or b"build not found" not in response.data.lower()
    catalog = client.get("/api/factors")
    assert catalog.status_code == 200
    assert catalog.get_json()["schema_version"] == "factor-catalog-v1"
    assert catalog.get_json()["capabilities"]["evaluation"] is False
    assert client.post("/api/factor-runs", json={"target_names": ["factor_a"]}).status_code == 401
