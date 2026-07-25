from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrations.openclaw import cli_adapter, local_http_adapter, strategy_workflow
from integrations.deprecated_compatibility import build_deprecation_metadata


pytestmark = pytest.mark.unit


def test_cli_adapter_health_returns_zero(capsys) -> None:
    rc = cli_adapter.main(["health"])
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["ok"] is True
    assert payload["adapter"] == "openclaw"


def test_strategy_workflow_run_skips_backtest_when_validation_fails(monkeypatch, capsys) -> None:
    monkeypatch.setattr(strategy_workflow, "run_validation", lambda *args, **kwargs: {"ok": False, "decision": "reject"})

    rc = strategy_workflow.main(
        [
            "run",
            "--module",
            "strategy_library.generated.openclaw_demo",
            "--start-time",
            "20240101",
            "--end-time",
            "20240131",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert rc == 1
    assert payload["validation"]["decision"] == "reject"
    assert payload["backtest"]["status"] == "skipped"


def test_local_http_dispatch_routes_to_backtest(monkeypatch) -> None:
    monkeypatch.setattr(
        local_http_adapter,
        "run_backtest",
        lambda module, start_time, end_time, overrides=None: {
            "ok": True,
            "module": module,
            "start_time": start_time,
            "end_time": end_time,
            "overrides": overrides or {},
        },
    )

    status, payload = local_http_adapter.dispatch_request(
        "POST",
        "/backtest",
        {
            "module": "strategy_library.generated.openclaw_demo",
            "start_time": "20240101",
            "end_time": "20240131",
            "overrides": {"run.run_mode": "curve"},
        },
    )

    assert int(status) == 200
    assert payload["ok"] is True
    assert payload["overrides"]["run.run_mode"] == "curve"
    assert payload["deprecation"] == build_deprecation_metadata()


def test_local_http_execution_routes_fail_fast_while_busy(monkeypatch) -> None:
    monkeypatch.setattr(
        local_http_adapter,
        "run_backtest",
        lambda *args, **kwargs: pytest.fail("busy execution must not reach the runtime"),
    )
    assert local_http_adapter._EXECUTION_SLOT.acquire(blocking=False)
    try:
        status, payload = local_http_adapter.dispatch_request(
            "POST",
            "/backtest",
            {
                "module": "strategy_library.generated.openclaw_demo",
                "start_time": "20240101",
                "end_time": "20240131",
            },
        )
        health_status, health = local_http_adapter.dispatch_request("GET", "/health")
    finally:
        local_http_adapter._EXECUTION_SLOT.release()

    assert int(status) == 409
    assert payload["ok"] is False
    assert payload["status"] == "busy"
    assert payload["error_code"] == "session_busy"
    assert payload["error"] == "another validation or backtest session is already running"
    assert payload["retryable"] is True
    assert payload["deprecation"] == build_deprecation_metadata()
    assert int(health_status) == 200
    assert health["ok"] is True
    assert health["deprecation"] == build_deprecation_metadata()
