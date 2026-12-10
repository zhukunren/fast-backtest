from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.runtime.events import JsonlRunEventLogger, read_run_event_tail, summarize_run_events

pytestmark = pytest.mark.unit


def test_stage_error_reporting_cannot_replace_the_operation_error(tmp_path: Path, monkeypatch) -> None:
    logger = JsonlRunEventLogger(path=tmp_path / "events.jsonl", run_id="stage-failure")
    original = ValueError("operation failed")
    emit = JsonlRunEventLogger.emit
    attempted: list[str] = []

    def emit_with_failed_error_reporting(self, event, **fields):
        attempted.append(event)
        if event == "stage_error":
            raise OSError("event file unavailable")
        return emit(self, event, **fields)

    monkeypatch.setattr(JsonlRunEventLogger, "emit", emit_with_failed_error_reporting)
    with pytest.raises(ValueError) as raised:
        with logger.span("backtest"):
            raise original
    assert raised.value is original
    assert attempted == ["stage_start", "stage_error"]
    assert "event file unavailable" in original.__notes__[0]


def test_jsonl_run_event_logger_emits_events_and_stage_duration(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    logger = JsonlRunEventLogger(path=path, run_id="run-1", common={"strategy": "demo"})

    logger.emit("run_start", backend="serial")
    with logger.span("load_data", stock_code="AAA.SZ"):
        pass

    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [row["event"] for row in rows] == ["run_start", "stage_start", "stage_end"]
    assert rows[0]["run_id"] == "run-1"
    assert rows[0]["strategy"] == "demo"
    assert rows[2]["stage"] == "load_data"
    assert rows[2]["duration_ms"] >= 0


def test_jsonl_run_event_logger_respects_disabled_flag(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    logger = JsonlRunEventLogger(path=path, run_id="run-1", enabled=False)

    logger.emit("run_start")

    assert not path.exists()


def test_read_run_event_tail_returns_entries_and_stage_summary(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    logger = JsonlRunEventLogger(path=path, run_id="run-1")

    logger.emit("run_start")
    with logger.span("load_data"):
        pass
    logger.emit("run_complete", status="completed")

    payload = read_run_event_tail(path, lines=10)

    assert payload["file"] == "events.jsonl"
    assert payload["lines"] == 10
    assert [entry["event"] for entry in payload["entries"]] == ["run_start", "stage_start", "stage_end", "run_complete"]
    summary = payload["summary"]
    assert summary["run_id"] == "run-1"
    assert summary["status"] == "completed"
    assert summary["stage_count"] == 1
    assert summary["stages"][0]["stage"] == "load_data"
    assert summary["total_stage_duration_ms"] >= 0


def test_summarize_run_events_reports_latest_failure() -> None:
    summary = summarize_run_events(
        [
            {"event": "run_start", "run_id": "run-1", "timestamp": "t1"},
            {"event": "run_failed", "run_id": "run-1", "timestamp": "t2", "error_type": "ValueError", "error": "bad"},
        ]
    )

    assert summary["status"] == "failed"
    assert summary["error_type"] == "ValueError"
    assert summary["error"] == "bad"
