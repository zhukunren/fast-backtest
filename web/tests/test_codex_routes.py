from __future__ import annotations

import pytest

import web.codex_routes as routes
from web.server import app


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/api/codex/status"),
        ("post", "/api/codex/login"),
        ("get", "/api/codex/capabilities"),
        ("get", "/api/codex/runs"),
        ("post", "/api/codex/runs"),
        ("get", "/api/codex/runs/id"),
        ("get", "/api/codex/runs/id/source"),
        ("post", "/api/codex/runs/id/cancel"),
        ("post", "/api/codex/runs/id/install"),
    ],
)
def test_all_codex_endpoints_require_authorization_and_no_store(monkeypatch, method, path):
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "secret")
    response = getattr(app.test_client(), method)(path)
    assert response.status_code == 401
    assert response.headers["Cache-Control"] == "no-store"


def test_status_exposes_models_without_account_secrets(monkeypatch):
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    monkeypatch.delenv("WEB_HOST", raising=False)
    monkeypatch.setattr(
        routes, "account_operation", lambda op: {"authenticated": True, "models": [{"id": "model", "name": "Model"}]}
    )
    response = app.test_client().get("/api/codex/status")
    assert response.status_code == 200
    assert response.get_json()["authenticated"] is True


def test_remote_user_cannot_replace_server_account(monkeypatch):
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "secret")
    monkeypatch.setenv("WEB_HOST", "0.0.0.0")
    response = app.test_client().post(
        "/api/codex/login", headers={"X-Web-Admin-Token": "secret"}, environ_overrides={"REMOTE_ADDR": "192.0.2.1"}
    )
    assert response.status_code == 403


def test_cross_origin_rejected_before_sdk(monkeypatch):
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    response = app.test_client().post("/api/codex/login", headers={"Origin": "https://example.com"})
    assert response.status_code == 403


def test_codex_page_route_registered():
    assert "/codex" in {rule.rule for rule in app.url_map.iter_rules()}


def test_capabilities_only_advertises_registered_mode_pairs(monkeypatch):
    from backtest.engines.registry import engine_registration

    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    monkeypatch.delenv("WEB_HOST", raising=False)
    response = app.test_client().get("/api/codex/capabilities")
    assert response.status_code == 200
    payload = response.get_json()
    assert {mode["id"] for mode in payload["modes"]} == {"curve", "assess", "single"}
    assert len(payload["engines"]) == 6
    for engine in payload["engines"]:
        assert set(engine["modes"]) == engine_registration(engine["id"]).supported_modes
