from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from types import SimpleNamespace

import pytest

import web.domains.codex.routes as routes
import web.domains.codex.service as service
from web.domains.codex.requests.identity import CodexPrincipal
from web.server import app
from web.tasks import store as task_store

ALICE_TOKEN = "alice-test-token-" + "a" * 48
BOB_TOKEN = "bob-test-token-" + "b" * 48
TASK = "codex-" + "a" * 32


@pytest.fixture
def identities(monkeypatch, tmp_path):
    file = tmp_path / "users.json"
    users = [
        {"id": name, "token_sha256": hashlib.sha256(token.encode()).hexdigest()}
        for name, token in (("alice", ALICE_TOKEN), ("bob", BOB_TOKEN))
    ]
    file.write_text(json.dumps({"version": 1, "users": users}), encoding="utf-8")
    monkeypatch.setenv("WEB_CODEX_USERS_FILE", str(file))
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "operator-test-token-" + "x" * 40)
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    monkeypatch.setattr(routes, "account_operation", lambda op: {"authenticated": True, "models": []})
    return file


def _headers(token):
    return {"Authorization": "Bearer " + token}


def _seed_task():
    lease = service.runs.run_state(TASK).start_task(total=1, task_id=TASK)
    assert lease is not None
    lease.update_metadata(owner_id="alice", request={}, status="generating", iteration=0)
    return lease


def test_user_identity_is_not_a_server_account_or_maintenance_credential(identities):
    client = app.test_client()
    response = client.get("/api/codex/status", headers=_headers(ALICE_TOKEN))
    assert response.status_code == 200
    assert response.get_json()["operator"] is False
    assert client.post("/api/codex/login", headers=_headers(ALICE_TOKEN)).status_code == 403
    assert client.post("/api/codex/runs", json={}, headers=_headers(ALICE_TOKEN)).status_code == 503
    assert client.post(f"/api/codex/runs/{TASK}/install", headers=_headers(ALICE_TOKEN)).status_code == 404
    assert client.get("/api/logs", headers=_headers(ALICE_TOKEN)).status_code in {401, 404}


def test_multiuser_mode_never_promotes_an_unauthenticated_loopback_request(identities, monkeypatch):
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    response = app.test_client().get("/api/codex/status", environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert response.status_code == 401
    assert response.get_json() == {"error": "codex_auth_required"}
    response = app.test_client().get("/api/config", environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert response.status_code in {401, 403, 404, 503}


def test_every_task_read_and_cancel_enforces_owner(identities):
    lease = _seed_task()
    client = app.test_client()
    try:
        assert client.get("/api/codex/runs", headers=_headers(BOB_TOKEN)).get_json()["runs"] == []
        assert [
            run["task_id"] for run in client.get("/api/codex/runs", headers=_headers(ALICE_TOKEN)).get_json()["runs"]
        ] == [TASK]
        for suffix in ("", "/source"):
            assert client.get(f"/api/codex/runs/{TASK}{suffix}", headers=_headers(BOB_TOKEN)).status_code == 404
        assert client.post(f"/api/codex/runs/{TASK}/cancel", headers=_headers(BOB_TOKEN)).status_code == 404
        assert service.get_run(TASK).get("cancellation_requested") is not True
        response = client.get(f"/api/codex/runs/{TASK}", headers=_headers(ALICE_TOKEN))
        assert response.status_code == 200
        assert "owner_id" not in response.get_json()["run"]
        assert client.post(f"/api/codex/runs/{TASK}/cancel", headers=_headers(ALICE_TOKEN)).status_code == 200
        assert service.get_run(TASK)["cancellation_requested"] is True
    finally:
        lease.cancel()


def test_owner_filter_precedes_list_limit_and_ties_keep_state_key_order(identities, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(task_store, "time", SimpleNamespace(time=lambda: now[0], sleep=time.sleep))

    def seed(index, owner):
        task_id = "codex-" + f"{index:032x}"
        state = service.runs.run_state(task_id)
        assert state.task_store.try_start(
            state_key=state._state_key,
            exclusive_group=state._exclusive_group,
            current_key=state._current_key,
            owner_token="fixture-owner",
            task_id=task_id,
            payload={"task_id": task_id, "owner_id": owner, "running": False, "status": "qualified"},
        )
        return task_id

    alice = [seed(index, "alice") for index in range(35)]
    now[0] = 2000.0
    bob = [seed(index, "bob") for index in range(100, 135)]
    now[0] = 3000.0
    newest = seed(999, "alice")
    own = service.list_runs(principal=CodexPrincipal("alice"))
    assert [payload["task_id"] for payload in own] == [newest, *alice[:29]]
    assert all(payload["owner_id"] == "alice" for payload in own)
    assert all("elapsed_sec" not in payload for payload in own)
    assert [payload["task_id"] for payload in service.list_runs()] == [newest, *bob[:29]]


def test_foreign_cancel_cannot_mutate_expired_record_and_owner_cancel_does_not_revive_it(identities, monkeypatch):
    lease = _seed_task()
    lease.stop_heartbeat()
    path = service.runs.run_state(TASK).task_store.path

    def raw_record():
        with sqlite3.connect(path) as connection:
            return connection.execute("SELECT * FROM web_task_state WHERE task_id = ?", (TASK,)).fetchone()

    before = raw_record()
    now = float(before[-1]) + 121
    monkeypatch.setattr(task_store, "time", SimpleNamespace(time=lambda: now, sleep=time.sleep))
    with pytest.raises(service.CodexRequestError) as error:
        service.cancel_run(TASK, principal=CodexPrincipal("bob"))
    assert error.value.status_code == 404
    assert raw_record() == before
    expired = service.cancel_run(TASK, principal=CodexPrincipal("alice"))
    assert expired["running"] is False and expired["failed"] is True
    assert expired["status"] == "failed" and expired["cancelled"] is False
    assert expired["error"] == "task owner lease expired"
    assert expired["cancellation_requested"] is True


def test_direct_artifact_and_install_access_cannot_skip_owner_check(identities):
    lease = _seed_task()
    try:
        for function in (
            service.get_run,
            service.source_for_run,
            service.config_for_run,
            service.cancel_run,
            service.install_run,
        ):
            with pytest.raises(service.CodexRequestError) as error:
                function(TASK, principal=CodexPrincipal("bob"))
            assert error.value.status_code == 404
    finally:
        lease.cancel()


def test_identity_config_is_strict_revocable_and_never_returned(identities):
    client = app.test_client()
    headers = _headers(ALICE_TOKEN)
    assert client.get("/api/codex/runs", headers=headers).status_code == 200
    identities.write_text('{"version":1,"users":[]}', encoding="utf-8")
    response = client.get("/api/codex/runs", headers=headers)
    assert response.status_code == 503
    assert str(identities) not in response.get_data(as_text=True)
    assert ALICE_TOKEN not in response.get_data(as_text=True)


def test_invalid_bearer_does_not_fall_back_to_loopback_operator(identities, monkeypatch):
    monkeypatch.delenv("WEB_ADMIN_TOKEN")
    client = app.test_client()
    assert client.get("/api/codex/runs", headers=_headers("x" * 40)).status_code == 401
    assert client.get("/api/codex/runs", headers={"Authorization": "Basic ignored"}).status_code == 401
    assert (
        client.get("/api/codex/runs", headers={**_headers(ALICE_TOKEN), "Origin": "https://example.com"}).status_code
        == 403
    )
