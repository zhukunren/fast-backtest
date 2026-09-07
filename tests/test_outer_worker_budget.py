from __future__ import annotations

import pytest

from tools import multi_strategy_backtest as batch


def test_outer_worker_budget_caps_processes_by_available_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        batch,
        "_available_memory_bytes",
        lambda: 5 * 1024**3,
    )

    effective, reason = batch._resolve_outer_worker_budget(8, 10)

    assert effective == 2
    assert reason is not None
    assert "限制为 2" in reason


def test_outer_worker_budget_fails_closed_when_memory_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(batch, "_available_memory_bytes", lambda: None)

    effective, reason = batch._resolve_outer_worker_budget(4, 10)

    assert effective == 1
    assert reason is not None
    assert "顺序执行" in reason
