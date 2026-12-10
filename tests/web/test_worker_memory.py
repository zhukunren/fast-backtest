from __future__ import annotations

import pytest

from web.tasks import worker_memory


def test_commit_query_uses_available_commit_and_keeps_zero(monkeypatch):
    monkeypatch.setattr(worker_memory, "_WINDOWS", True)
    monkeypatch.setattr(worker_memory, "_windows_available_commit_bytes", lambda: 12345)
    assert worker_memory.available_commit_bytes() == 12345
    monkeypatch.setattr(worker_memory, "_windows_available_commit_bytes", lambda: 0)
    assert worker_memory.available_commit_bytes() == 0


@pytest.mark.parametrize("windows", [True, False])
def test_unavailable_commit_measurement_is_unknown(monkeypatch, windows):
    monkeypatch.setattr(worker_memory, "_WINDOWS", windows)

    def unavailable():
        if not windows:
            pytest.fail("non-Windows admission must not query Windows APIs")
        raise OSError("measurement unavailable")

    monkeypatch.setattr(worker_memory, "_windows_available_commit_bytes", unavailable)
    assert worker_memory.available_commit_bytes() is None
