"""The public strategy page uses a neutral route with legacy-link compatibility."""

import pytest

from web import server


@pytest.mark.parametrize("path", ("/strategy-production", "/strategy-production/", "/codex", "/codex/"))
def test_strategy_page_routes_serve_the_same_protected_frontend(path, monkeypatch):
    monkeypatch.setattr(
        server, "_resolve_vue_entry", lambda: {"mode": "prod", "css_urls": [], "js_url": "/__frontend/assets/main.js"}
    )
    with server.app.test_client() as client:
        response = client.get(f"{path}?portfolio_demo=fixed_rebalance")
    assert response.status_code == 200
    assert b"/__frontend/assets/main.js" in response.data
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
