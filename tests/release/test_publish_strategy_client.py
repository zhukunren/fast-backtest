from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
import requests

from tools._support.strategies import strategy_publish_client as remote
from tools._support.strategies.strategy_publish_package import StrategyUpload

pytestmark = pytest.mark.unit
TOKEN = "example-publish-token"
TASK = "web-run-" + "a" * 32


def response(payload, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps(payload).encode("utf-8")
    result._content_consumed = True
    return result


def progress(*, running=True, status="queued", task_id=TASK, failed=0):
    return {"task_id": task_id, "running": running, "status": status, "failed": failed}


class Session:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []
        self.closed = False

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        item = self.responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    def close(self):
        self.closed = True


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "ftp://example.com",
        "https://user:pw@example.com",
        "https://example.com?a=1",
        "https://example.com#token",
        "https://example.com:bad",
        "https://example.com:0",
        "https://exa mple.com",
    ],
)
def test_unsafe_server_url_is_rejected(url):
    with pytest.raises(remote.PublishError):
        remote.normalize_server_url(url)


@pytest.mark.parametrize("url", ["http://127.0.0.1:5000/", "http://localhost:5000/", "http://[::1]:5000/"])
def test_loopback_http_is_supported(url):
    assert remote.normalize_server_url(url) == url.rstrip("/")


def test_explicit_trusted_http_and_reverse_proxy_prefix_are_supported():
    assert remote.normalize_server_url("http://10.0.0.2/backtest/", allow_http=True) == "http://10.0.0.2/backtest"
    assert remote.normalize_server_url("https://example.com/backtest/") == "https://example.com/backtest"


def test_upload_submits_exact_package_and_requires_explicit_overwrite():
    package = StrategyUpload("alpha", b"zip bytes", "0" * 64, (), ())
    session = Session(response({"ok": True, "strategy": {"name": "alpha"}}))
    client = remote.StrategyPublishClient("https://example.com/backtest", TOKEN, session=session)
    assert client.upload(package) == {"name": "alpha"}
    method, url, options = session.calls[0]
    assert method == "POST" and url == "https://example.com/backtest/api/admin/strategies/upload"
    assert options["headers"] == {"X-Web-Admin-Token": TOKEN}
    assert options["data"] == {"strategy_name": "alpha", "overwrite": "0"}
    assert options["files"]["file"] == ("alpha.zip", package.content, "application/zip")
    assert options["allow_redirects"] is False
    assert "verify" not in options  # requests retains its default TLS verification.
    client.close()
    assert session.closed


@pytest.mark.parametrize("status", [401, 409, 413, 429, 503])
def test_server_errors_preserve_status_without_exposing_token(status):
    session = Session(response({"error": "server echoed " + TOKEN}, status))
    client = remote.StrategyPublishClient("https://example.com", TOKEN, session=session)
    with pytest.raises(remote.PublishError) as error:
        client.task_status(TASK)
    assert f"HTTP {status}" in str(error.value)
    assert TOKEN not in str(error.value)
    assert len(session.calls) == 1


def test_redirect_is_never_followed_with_the_admin_token():
    session = Session(response({}, 307))
    client = remote.StrategyPublishClient("https://example.com", TOKEN, session=session)
    with pytest.raises(remote.PublishError, match="重定向"):
        client.task_status(TASK)
    assert len(session.calls) == 1
    assert session.calls[0][2]["allow_redirects"] is False


def test_unknown_post_outcome_is_not_automatically_retried():
    session = Session(requests.Timeout("sensitive detail " + TOKEN))
    client = remote.StrategyPublishClient("https://example.com", TOKEN, session=session)
    with pytest.raises(remote.PublishError, match="未自动重试") as error:
        client.submit_backtest("alpha")
    assert TOKEN not in str(error.value)
    assert len(session.calls) == 1


def test_upload_response_must_acknowledge_the_requested_name():
    client = remote.StrategyPublishClient(
        "https://example.com", TOKEN, session=Session(response({"ok": True, "strategy": {"name": "other"}}))
    )
    with pytest.raises(remote.PublishError, match="名称不匹配"):
        client.upload(StrategyUpload("alpha", b"zip", "0" * 64, (), ()))


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {},
        {"task_id": TASK},
        progress(running=False, status="unknown"),
        progress(status="completed"),
        progress(task_id="other"),
    ],
)
def test_bad_or_misidentified_task_status_is_not_treated_as_success(payload):
    client = remote.StrategyPublishClient("https://example.com", TOKEN, session=Session(response(payload)))
    with pytest.raises(remote.PublishError):
        client.task_status(TASK)


def test_non_json_and_nonfinite_json_are_rejected():
    for content in (b"<html>gateway failure</html>", b'{"value": NaN}'):
        raw = response({})
        raw._content = content
        client = remote.StrategyPublishClient("https://example.com", TOKEN, session=Session(raw))
        with pytest.raises(remote.PublishError, match="非 JSON"):
            client.task_status(TASK)


def test_wait_polls_only_the_accepted_task_and_honors_its_deadline(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(
        remote,
        "time",
        SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda value: clock.__setitem__(0, clock[0] + value)),
    )
    done = progress(running=False, status="completed")
    session = Session(response(progress()), response(done))
    client = remote.StrategyPublishClient("https://example.com", TOKEN, session=session)
    assert client.wait(progress(), timeout=5, poll_interval=2) == done
    assert [call[0] for call in session.calls] == ["GET", "GET"]
    assert all(call[1].endswith(TASK) for call in session.calls)
    assert session.calls[0][2]["timeout"] == (3.0, 3.0)
    assert clock[0] == 4


def test_wait_timeout_preserves_the_last_task_and_does_not_cancel_it(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(
        remote,
        "time",
        SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda value: clock.__setitem__(0, clock[0] + value)),
    )
    session = Session(response(progress(status="running")))
    client = remote.StrategyPublishClient("https://example.com", TOKEN, session=session)
    with pytest.raises(remote.WaitTimeout) as error:
        client.wait(progress(), timeout=3, poll_interval=2)
    assert error.value.progress["task_id"] == TASK
    assert error.value.progress["status"] == "running"
    assert [call[0] for call in session.calls] == ["GET"]


@pytest.mark.parametrize("value", ["nan", "inf", "-inf", "0", "-1"])
def test_timeout_values_cannot_disable_bounding(value):
    with pytest.raises(ValueError):
        remote.positive_seconds(value)
