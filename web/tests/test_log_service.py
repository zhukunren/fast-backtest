from __future__ import annotations

import json
from pathlib import Path

import pytest

import web.log_service as log_service
from web.server import app


def _read_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_log_event_writes_jsonl_and_tail_reads_recent_entries(tmp_path, monkeypatch):
    monkeypatch.setenv("WEB_LOG_DIR", str(tmp_path))

    log_service.log_event("INFO", "unit", "first event", value=1, password="secret")
    log_service.log_event("ERROR", "unit", "second event", values=["A", "B"])

    files = log_service.list_log_files()
    assert len(files) == 1
    assert files[0]["name"].startswith("web-")
    assert files[0]["name"].endswith(".jsonl")

    raw_events = _read_jsonl(tmp_path / files[0]["name"])
    assert raw_events[0]["message"] == "first event"
    assert raw_events[0]["password"] == "<redacted>"
    assert raw_events[1]["level"] == "ERROR"

    tail = log_service.read_log_tail(lines=1)
    assert tail["file"] == files[0]["name"]
    assert tail["lines"] == 1
    assert [entry["message"] for entry in tail["entries"]] == ["second event"]


def test_read_log_tail_rejects_unsafe_file_names(tmp_path, monkeypatch):
    monkeypatch.setenv("WEB_LOG_DIR", str(tmp_path))
    log_service.log_event("INFO", "unit", "safe event")

    with pytest.raises(ValueError):
        log_service.read_log_tail("../web-20260101.jsonl")
    with pytest.raises(ValueError):
        log_service.read_log_tail("web-20260101.log")


def test_log_api_lists_files_reads_tail_and_accepts_client_events(tmp_path, monkeypatch):
    monkeypatch.setenv("WEB_LOG_DIR", str(tmp_path))
    log_service.log_event("INFO", "unit", "api seed")

    with app.test_client() as client:
        list_response = client.get("/api/logs")
        assert list_response.status_code == 200
        list_payload = list_response.get_json()
        assert list_payload["latest"].endswith(".jsonl")
        assert list_payload["files"][0]["name"] == list_payload["latest"]

        tail_response = client.get("/api/logs/tail?lines=20")
        assert tail_response.status_code == 200
        tail_payload = tail_response.get_json()
        assert tail_payload["file"] == list_payload["latest"]
        assert any(entry["message"] == "api seed" for entry in tail_payload["entries"])

        client_log_response = client.post(
            "/api/logs/client",
            json={
                "level": "WARNING",
                "event": "catalog_error",
                "page": "catalog",
                "message": "client side warning",
                "fields": {"strategy": "demo"},
            },
        )
        assert client_log_response.status_code == 200
        assert client_log_response.get_json() == {"ok": True}

        invalid_response = client.get("/api/logs/tail?file=../secret.jsonl")
        assert invalid_response.status_code == 400

        missing_response = client.get("/api/logs/tail?file=web-19990101.jsonl")
        assert missing_response.status_code == 404

    events = _read_jsonl(tmp_path / list_payload["latest"])
    assert any(event["message"] == "client side warning" for event in events)
