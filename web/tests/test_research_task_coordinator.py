from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import pytest

from web.shared.task_coordinator import (
    ResearchTaskCoordinator,
    ResourceBusyError,
    TaskNotFoundError,
    TaskOwnershipError,
)


def test_typed_tasks_share_one_panel_resource_and_keep_task_identity(tmp_path: Path) -> None:
    coordinator = ResearchTaskCoordinator(tmp_path / "tasks.sqlite3", lease_timeout_sec=30)
    factor_task = coordinator.submit(
        kind="factor_evaluation", target_names=["factor_b", "factor_a"], run_contract_hash="a" * 64
    )
    assert factor_task.kind == "factor_evaluation"
    assert factor_task.target_names == ("factor_a", "factor_b")
    with pytest.raises(ResourceBusyError):
        coordinator.submit(kind="strategy_backtest", target_names=["strategy_a"], run_contract_hash="b" * 64)
    running = coordinator.start(factor_task.task_id, owner="worker-1")
    assert running.status == "running"
    updated = coordinator.update(factor_task.task_id, owner="worker-1", stage="feature_execution", progress=0.4)
    assert updated.stage == "feature_execution"
    with pytest.raises(TaskOwnershipError):
        coordinator.update(factor_task.task_id, owner="worker-2", stage="bad", progress=0.5)
    completed = coordinator.finish(factor_task.task_id, owner="worker-1")
    assert completed.status == "completed"
    strategy_task = coordinator.submit(
        kind="strategy_backtest", target_names=["strategy_a"], run_contract_hash="b" * 64
    )
    assert strategy_task.task_id != factor_task.task_id


def test_cancel_and_expired_lease_produce_structured_terminal_states(tmp_path: Path) -> None:
    coordinator = ResearchTaskCoordinator(tmp_path / "tasks.sqlite3", lease_timeout_sec=30)
    cancelled = coordinator.submit(kind="factor_evaluation", target_names=["factor_a"], run_contract_hash="a" * 64)
    terminal = coordinator.cancel(cancelled.task_id, reason="user_cancelled")
    assert terminal.status == "cancelled"
    assert terminal.cancellation_requested is True
    expiring_coordinator = ResearchTaskCoordinator(tmp_path / "expiring.sqlite3", lease_timeout_sec=0.01)
    expiring = expiring_coordinator.submit(
        kind="factor_evaluation", target_names=["factor_b"], run_contract_hash="b" * 64
    )
    time.sleep(0.02)
    expired = expiring_coordinator.get(expiring.task_id)
    assert expired.status == "timed_out"
    assert expired.error == "resource lease expired"


def test_rejected_owner_write_rolls_back_expiry_and_lookup_commits_it(tmp_path, monkeypatch):
    now = 100.0
    monkeypatch.setattr("web.shared.task_coordinator._now", lambda: now)
    database = tmp_path / "tasks.sqlite3"
    coordinator = ResearchTaskCoordinator(database, lease_timeout_sec=10)
    task = coordinator.submit(kind="factor_evaluation", target_names=["alpha"], run_contract_hash="a")
    coordinator.start(task.task_id, owner="worker-1")
    coordinator.update(task.task_id, owner="worker-1", stage="processing", progress=0.4)

    now = 105.0
    other = coordinator.submit(kind="factor_evaluation", target_names=["beta"], run_contract_hash="b", resource="other")
    coordinator.start(other.task_id, owner="worker-2")
    now = 110.0
    with pytest.raises(TaskOwnershipError):
        coordinator.finish(other.task_id, owner="stale-worker")

    with closing(sqlite3.connect(database)) as connection:
        row = connection.execute(
            "SELECT status, owner_token, lease_expires_at FROM research_tasks WHERE task_id = ?", (task.task_id,)
        ).fetchone()
        assert row == ("running", "worker-1", 110.0)
        with pytest.raises(TaskNotFoundError):
            coordinator.get("missing")
        status, token, expiry, raw = connection.execute(
            "SELECT status, owner_token, lease_expires_at, payload_json FROM research_tasks WHERE task_id = ?",
            (task.task_id,),
        ).fetchone()
    payload = json.loads(raw)
    assert (status, token, expiry) == (payload["status"], payload["owner"], payload["lease_expires_at"])
    assert (status, token, expiry) == ("timed_out", "", None)
    assert payload["finished_at"] == now and payload["progress"] == 0.4
    now += 1.0
    terminal = coordinator.cancel(task.task_id, reason="late cancellation")
    assert terminal.finished_at == 110.0 and not terminal.cancellation_requested
