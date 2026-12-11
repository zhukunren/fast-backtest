from __future__ import annotations

import pytest

import web.domains.codex.routes as routes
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
        ("delete", "/api/codex/runs/id"),
        ("get", "/api/codex/runs/id/config"),
        ("post", "/api/codex/runs/id/cancel"),
        ("post", "/api/codex/runs/id/resume"),
        ("post", "/api/codex/runs/id/install"),
        ("get", "/api/codex/conversations"),
        ("post", "/api/codex/conversations"),
        ("get", "/api/codex/conversations/id"),
        ("post", "/api/codex/conversations/id/messages"),
        ("post", "/api/codex/conversations/id/cancel"),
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


def test_run_configuration_does_not_expose_strategy_source(monkeypatch):
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "secret")
    monkeypatch.setattr(routes, "config_for_run", lambda task_id, **kwargs: "[run]\nrun_mode = curve")
    client = app.test_client()
    headers = {"X-Web-Admin-Token": "secret"}
    response = client.get("/api/codex/runs/id/config", headers=headers)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.get_json() == {"config": "[run]\nrun_mode = curve"}
    assert client.get("/api/codex/runs/id/source", headers=headers).status_code == 404


@pytest.mark.parametrize("header", ["X-Web-Access-Token", "X-Web-Admin-Token"])
def test_access_token_cannot_authorize_admin_requests(monkeypatch, header):
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "admin-secret")
    monkeypatch.setenv("WEB_ACCESS_TOKEN", "access-secret")
    client = app.test_client()
    response = client.get("/api/admin/task/status", headers={header: "access-secret"})
    assert response.status_code == 401
    assert response.headers["Cache-Control"] == "no-store"
    assert client.get("/api/admin/task/status", headers={"X-Web-Admin-Token": "admin-secret"}).status_code == 200


def test_codex_operator_requires_its_own_credential(monkeypatch):
    operator_token = "operator" * 5
    access_token = "reader" * 6
    monkeypatch.setenv("WEB_ADMIN_TOKEN", operator_token)
    monkeypatch.setenv("WEB_ACCESS_TOKEN", access_token)
    client = app.test_client()
    for headers in ({"X-Web-Admin-Token": operator_token}, {"Authorization": f"Bearer {operator_token}"}):
        response = client.get("/api/codex/capabilities", headers=headers)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
    for headers in ({"X-Web-Access-Token": access_token}, {"Authorization": f"Bearer {access_token}"}):
        assert client.get("/api/codex/capabilities", headers=headers).status_code == 401


def test_remote_user_cannot_replace_server_account(monkeypatch):
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "secret")
    monkeypatch.setenv("WEB_HOST", "0.0.0.0")
    response = app.test_client().post(
        "/api/codex/login", headers={"X-Web-Admin-Token": "secret"}, environ_overrides={"REMOTE_ADDR": "192.0.2.1"}
    )
    assert response.status_code == 403
    assert response.get_json() == {"error": "请联系管理员在服务器本机连接策略研究服务"}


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
    assert [(engine["id"], engine["label"]) for engine in payload["engines"]] == [
        ("slot_broker", "独立槽位"),
        ("slot", "槽位现金组合"),
        ("broker", "组合现金池"),
        ("legacy", "历史收益率口径"),
        ("fixed_rebalance", "固定权重再平衡"),
        ("target_weight", "动态目标权重"),
    ]
    for engine in payload["engines"]:
        assert set(engine["modes"]) == engine_registration(engine["id"]).definition.supported_modes


@pytest.mark.parametrize("engine", ["slot", "broker", "legacy"])
@pytest.mark.parametrize("mode", ["curve", "assess"])
def test_registered_historical_engines_still_accept_valid_requests(engine, mode):
    from web.domains.codex.requests.contract import authoring_capabilities, normalize_request

    request = normalize_request(
        {
            "requirement": "每日动量策略",
            "start_date": "20240101",
            "end_date": "20250101",
            "portfolio_engine": engine,
            "run_mode": mode,
            "min_win_rate": 0.5,
        }
    )
    assert request["portfolio_engine"] == engine
    assert request["run_mode"] == mode
    assert engine in {item["id"] for item in authoring_capabilities()["engines"]}


@pytest.mark.parametrize(
    "path", ["/api/codex/conversations", "/api/codex/conversations/id/messages", "/api/codex/conversations/id/cancel"]
)
def test_conversation_origin_rejected_before_sdk(monkeypatch, path):
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    response = app.test_client().post(path, headers={"Origin": "https://example.com"}, json={})
    assert response.status_code == 403
    assert response.headers["Cache-Control"] == "no-store"


def test_conversation_round_trip_has_auth_and_no_store(monkeypatch, tmp_path):
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "secret")
    client = app.test_client()
    headers = {"X-Web-Admin-Token": "secret"}
    created = client.post("/api/codex/conversations", json={}, headers=headers)
    assert created.status_code == 201 and created.headers["Cache-Control"] == "no-store"
    cid = created.get_json()["conversation"]["id"]
    detail = client.get("/api/codex/conversations/" + cid, headers=headers)
    assert detail.status_code == 200 and detail.headers["Cache-Control"] == "no-store"
    assert detail.get_json()["conversation"]["messages"] == []
    assert client.get("/api/codex/conversations", headers=headers).get_json()["conversations"][0]["id"] == cid
    rejected = client.post("/api/codex/conversations/" + cid + "/messages", json={"text": ""}, headers=headers)
    assert rejected.status_code == 400


def test_delete_record_round_trip_is_authenticated_and_no_store(monkeypatch, tmp_path):
    from web.domains.codex import service as codex_service

    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "secret")
    task_id = "codex-" + "b" * 32
    lease = codex_service.runs.run_state(task_id).start_task(total=1, task_id=task_id)
    lease.update_metadata(status="generating")
    client = app.test_client()
    headers = {"X-Web-Admin-Token": "secret"}
    busy = client.delete("/api/codex/runs/" + task_id, headers=headers)
    assert busy.status_code == 409 and busy.headers["Cache-Control"] == "no-store"
    codex_service.runs.finish(lease, "unmet")
    deleted = client.delete("/api/codex/runs/" + task_id, headers=headers)
    assert deleted.status_code == 200 and deleted.headers["Cache-Control"] == "no-store"
    assert deleted.get_json() == {"deleted": True, "task_id": task_id}
    for method, path in (
        ("get", "/api/codex/runs/" + task_id),
        ("get", "/api/codex/runs/" + task_id + "/config"),
        ("post", "/api/codex/runs/" + task_id + "/resume"),
        ("post", "/api/codex/runs/" + task_id + "/install"),
        ("delete", "/api/codex/runs/" + task_id),
    ):
        response = getattr(client, method)(path, headers=headers)
        assert response.status_code == 404 and response.headers["Cache-Control"] == "no-store"
    assert client.get("/api/codex/runs", headers=headers).get_json()["runs"] == []


def test_delete_record_cross_origin_is_rejected(monkeypatch):
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    response = app.test_client().delete("/api/codex/runs/id", headers={"Origin": "https://example.com"})
    assert response.status_code == 403 and response.headers["Cache-Control"] == "no-store"
