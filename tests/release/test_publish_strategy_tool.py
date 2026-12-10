from __future__ import annotations

import json
import threading
from types import SimpleNamespace

import pytest
from flask import Flask, jsonify, request
from werkzeug.serving import make_server

from tests.release.test_publish_strategy_package import make_strategy_directory
from tools import publish_strategy as cli
from tools._support.strategies.strategy_publish_client import WaitTimeout
from web.domains.library import catalog as library_catalog
from web.http.admin import admin_api
from web.http.security import authorize_sensitive_request
from web.library import cache as library_cache
from web.strategies import admin_service as strategy_admin_service

pytestmark = pytest.mark.unit
TOKEN = "example-publish-admin-token"
TASK = "web-run-" + "a" * 32


@pytest.fixture
def strategy_directory(tmp_path):
    return make_strategy_directory(tmp_path)


def task_progress(*, running=True, status="queued", failed=0):
    return {"task_id": TASK, "running": running, "status": status, "failed": failed}


@pytest.fixture
def client_stub(monkeypatch):
    state = SimpleNamespace(calls=[], timeout=False, failed=False, closed=False)

    class Client:
        def __init__(self, server, token, **kwargs):
            state.calls.append(("connect", server, token))

        def upload(self, package, *, overwrite):
            state.calls.append(("upload", package.name, overwrite))
            return {"name": package.name, "warnings": [TOKEN]}

        def submit_backtest(self, name):
            state.calls.append(("submit", name))
            return task_progress()

        def task_status(self, task_id):
            state.calls.append(("status", task_id))
            return task_progress()

        def wait(self, progress, **kwargs):
            state.calls.append(("wait", progress["task_id"]))
            if getattr(state, "receipt_path", None) is not None:
                state.receipt = json.loads(state.receipt_path.read_text(encoding="utf-8"))
            if state.timeout:
                raise WaitTimeout(task_progress(status="running"))
            return task_progress(
                running=False, status="failed" if state.failed else "completed", failed=int(state.failed)
            )

        def close(self):
            state.closed = True

    monkeypatch.setattr(cli, "StrategyPublishClient", Client)
    monkeypatch.setenv("BACKTEST_SERVER_URL", "https://example.com/backtest")
    monkeypatch.setenv("WEB_ADMIN_TOKEN", TOKEN)
    return state


def test_dry_run_needs_neither_network_nor_token(strategy_directory, monkeypatch, capsys):
    monkeypatch.delenv("BACKTEST_SERVER_URL", raising=False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    monkeypatch.setattr(cli, "StrategyPublishClient", lambda *a, **kw: pytest.fail("dry-run opened a client"))
    assert cli.main(["--strategy-dir", str(strategy_directory), "--dry-run"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] and result["status"] == "validated"
    assert result["package"]["files"] == ["config.ini", "strategy.py", "strategy_description.json"]
    assert "content" not in result["package"]


def test_publish_waits_and_writes_a_token_free_report(strategy_directory, client_stub, capsys, tmp_path):
    report = tmp_path / "reports/publish.json"
    code = cli.main(
        [
            "--strategy-dir",
            str(strategy_directory),
            "--name",
            "remote_alpha",
            "--backtest",
            "--wait",
            "--json-out",
            str(report),
        ]
    )
    result = json.loads(capsys.readouterr().out)
    assert code == 0 and result["ok"] and result["status"] == "completed"
    assert result["task_id"] == TASK
    assert result["strategy_url"] == "https://example.com/backtest/strategies/remote_alpha"
    assert result["status_url"].endswith("/api/strategy-runs/" + TASK)
    assert json.loads(report.read_text(encoding="utf-8")) == result
    assert TOKEN not in report.read_text(encoding="utf-8")
    assert client_stub.calls[1] == ("upload", "remote_alpha", False)
    assert client_stub.closed


def test_upload_only_does_not_start_a_backtest(strategy_directory, client_stub, capsys):
    assert cli.main(["--strategy-dir", str(strategy_directory), "--overwrite"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "uploaded"
    assert client_stub.calls[1] == ("upload", "local_alpha", True)
    assert not any(call[0] == "submit" for call in client_stub.calls)


def test_task_receipt_is_saved_before_waiting(strategy_directory, client_stub, capsys, tmp_path):
    client_stub.receipt_path = tmp_path / "receipt.json"
    assert (
        cli.main(
            [
                "--strategy-dir",
                str(strategy_directory),
                "--backtest",
                "--wait",
                "--json-out",
                str(client_stub.receipt_path),
            ]
        )
        == 0
    )
    assert client_stub.receipt["task_id"] == TASK
    assert client_stub.receipt["status"] == "queued"
    assert json.loads(client_stub.receipt_path.read_text(encoding="utf-8"))["status"] == "completed"
    captured = capsys.readouterr()
    assert TASK in captured.err
    assert json.loads(captured.out)["task_id"] == TASK


def test_wait_timeout_keeps_the_accepted_task_for_later_queries(strategy_directory, client_stub, capsys):
    client_stub.timeout = True
    assert cli.main(["--strategy-dir", str(strategy_directory), "--backtest", "--wait"]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "wait_timeout" and not result["ok"]
    assert result["task_id"] == result["progress"]["task_id"] == TASK
    assert "upload" in result


def test_a_failed_server_backtest_is_a_failed_command(client_stub, capsys):
    client_stub.failed = True
    assert cli.main(["--task-id", TASK, "--wait"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "failed" and not result["ok"]


def test_status_query_uses_the_requested_task_without_uploading(client_stub, capsys):
    assert cli.main(["--task-id", TASK]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["task_id"] == TASK and result["status"] == "queued"
    assert [call[0] for call in client_stub.calls] == ["connect", "status"]


def test_invalid_local_package_never_connects(strategy_directory, client_stub, capsys):
    (strategy_directory / "strategy_description.json").unlink()
    assert cli.main(["--strategy-dir", str(strategy_directory)]) == 1
    assert json.loads(capsys.readouterr().out)["stage"] == "validate"
    assert client_stub.calls == []


@pytest.mark.parametrize(
    "arguments",
    [
        ["--task-id", TASK, "--overwrite"],
        ["--task-id", TASK, "--dry-run"],
        ["--strategy-dir", ".", "--wait"],
        ["--strategy-dir", ".", "--dry-run", "--wait", "--backtest"],
    ],
)
def test_incompatible_options_fail_before_any_network(arguments, client_stub):
    with pytest.raises(SystemExit) as error:
        cli.main(arguments)
    assert error.value.code == 2
    assert client_stub.calls == []


def test_custom_token_environment_is_used(strategy_directory, client_stub, monkeypatch, capsys):
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    monkeypatch.setenv("MY_PUBLISH_TOKEN", TOKEN)
    assert cli.main(["--strategy-dir", str(strategy_directory), "--token-env", "MY_PUBLISH_TOKEN"]) == 0
    assert client_stub.calls[0][2] == TOKEN
    assert TOKEN not in capsys.readouterr().out


@pytest.fixture
def publish_server(monkeypatch, tmp_path):
    root = tmp_path / "remote_library"
    for module in (library_cache, library_catalog, strategy_admin_service):
        monkeypatch.setattr(module, "LIBRARY_ROOT", root)
    monkeypatch.setattr(strategy_admin_service, "_UPLOAD_TEMP_ROOT", tmp_path / "uploads")
    monkeypatch.setattr(strategy_admin_service, "_DELETED_ROOT", tmp_path / "deleted")
    monkeypatch.setattr(strategy_admin_service, "log_event", lambda *args, **kwargs: None)
    monkeypatch.setenv("WEB_ADMIN_TOKEN", TOKEN)
    monkeypatch.setenv("WEB_HOST", "127.0.0.1")
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    app = Flask(__name__)
    app.register_blueprint(admin_api)
    state = SimpleNamespace(submissions=[], queries=0, failed=False)

    @app.route("/api/strategy-runs", methods=["POST"])
    def submit():
        denied = authorize_sensitive_request()
        if denied is not None:
            return denied
        names = request.get_json()["names"]
        assert all((root / name / "strategy.py").is_file() for name in names)
        state.submissions.append(names)
        return jsonify(status="started", progress=task_progress()), 202

    @app.route("/api/strategy-runs/<task_id>")
    def status(task_id):
        denied = authorize_sensitive_request()
        if denied is not None:
            return denied
        assert task_id == TASK
        state.queries += 1
        return jsonify(
            task_progress(running=False, status="failed" if state.failed else "completed", failed=int(state.failed))
        )

    server = make_server("127.0.0.1", 0, app)
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
    thread.start()
    try:
        yield SimpleNamespace(url=f"http://127.0.0.1:{server.server_port}", root=root, state=state)
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def test_real_http_upload_install_backtest_and_status_flow(strategy_directory, publish_server, monkeypatch, capsys):
    monkeypatch.setenv("WEB_ADMIN_TOKEN", TOKEN)
    args = [
        "--strategy-dir",
        str(strategy_directory),
        "--server",
        publish_server.url,
        "--backtest",
        "--wait",
        "--poll-interval",
        "0.01",
    ]
    assert cli.main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "completed" and result["task_id"] == TASK
    assert (publish_server.root / "local_alpha/strategy.py").read_bytes() == (
        strategy_directory / "strategy.py"
    ).read_bytes()
    assert publish_server.state.submissions == [["local_alpha"]]
    assert publish_server.state.queries == 1
    assert result["upload"]["overwritten"] is False
    # A duplicate is a 409, and must not submit another backtest.
    assert cli.main(args) == 1
    duplicate = json.loads(capsys.readouterr().out)
    assert "HTTP 409" in duplicate["error"]
    assert publish_server.state.submissions == [["local_alpha"]]
    # Explicit replacement exercises the server's real recoverable archive.
    assert cli.main([*args, "--overwrite"]) == 0
    replaced = json.loads(capsys.readouterr().out)
    assert replaced["upload"]["overwritten"] is True
    assert replaced["upload"]["archive_id"]


def test_real_http_authentication_failure_does_not_install(strategy_directory, publish_server, monkeypatch, capsys):
    monkeypatch.setenv("LOCAL_WRONG_TOKEN", "wrong-test-token")
    assert (
        cli.main(
            [
                "--strategy-dir",
                str(strategy_directory),
                "--server",
                publish_server.url,
                "--token-env",
                "LOCAL_WRONG_TOKEN",
            ]
        )
        == 1
    )
    result = json.loads(capsys.readouterr().out)
    assert "HTTP 401" in result["error"]
    assert not (publish_server.root / "local_alpha").exists()
