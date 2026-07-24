from __future__ import annotations

import os

from core.runtime_flags import (
    RuntimeFlags,
    get_runtime_flags,
    runtime_flags_scope,
    runtime_flags_snapshot_scope,
)


def test_runtime_flags_scope_does_not_mutate_process_environment_by_default(monkeypatch) -> None:
    monkeypatch.setenv("RUN_QUIET", "outer-quiet")
    monkeypatch.setenv("TAG_LOG_PATH", "outer-log")

    with runtime_flags_scope(quiet=True, tag_log_path="session-log") as flags:
        assert flags.quiet is True
        assert flags.tag_log_path == "session-log"
        assert get_runtime_flags() is flags
        assert os.environ["RUN_QUIET"] == "outer-quiet"
        assert os.environ["TAG_LOG_PATH"] == "outer-log"

    assert get_runtime_flags().quiet is None
    assert get_runtime_flags().tag_log_path is None


def test_runtime_flags_scope_explicit_env_sync_restores_every_value(monkeypatch) -> None:
    monkeypatch.setenv("RUN_QUIET", "outer-quiet")
    monkeypatch.delenv("TAG_LOG_PATH", raising=False)

    with runtime_flags_scope(quiet=False, tag_log_path="session-log", sync_env=True):
        assert os.environ["RUN_QUIET"] == "0"
        assert os.environ["TAG_LOG_PATH"] == "session-log"

    assert os.environ["RUN_QUIET"] == "outer-quiet"
    assert "TAG_LOG_PATH" not in os.environ


def test_runtime_flags_snapshot_scope_binds_snapshot_and_preserves_absence() -> None:
    with runtime_flags_scope(quiet=False, tag_log_path="outer-log"):
        with runtime_flags_snapshot_scope(RuntimeFlags(quiet=True, tag_log_path="worker-log")):
            assert get_runtime_flags() == RuntimeFlags(quiet=True, tag_log_path="worker-log")
        with runtime_flags_snapshot_scope(None):
            assert get_runtime_flags() == RuntimeFlags(quiet=False, tag_log_path="outer-log")
