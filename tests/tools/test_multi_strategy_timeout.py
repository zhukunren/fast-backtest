from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from backtest.artifacts import ArtifactPolicy
from tools import multi_strategy_backtest as batch

pytestmark = pytest.mark.unit


class _FakeProcess:
    def __init__(self, *, pid: int = 43210, return_code: int = 0) -> None:
        self.pid = pid
        self.returncode: int | None = None
        self.return_code = return_code
        self.wait_timeouts: list[float | None] = []
        self.killed = False

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.wait_timeouts.append(timeout)
        self.returncode = self.return_code
        return self.return_code

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9


def test_batch_runtime_artifact_policy_defaults_follow_retention_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = SimpleNamespace(paths=SimpleNamespace(repo_root=tmp_path))
    monkeypatch.setenv("RUN_META_GIT", "0")
    monkeypatch.delenv("MULTI_STRATEGY_ARTIFACT_POLICY", raising=False)

    transient = batch._build_batch_runtime_options(cfg, keep_artifacts=False)
    retained = batch._build_batch_runtime_options(cfg, keep_artifacts=True)

    assert transient.artifact_policy == ArtifactPolicy.NONE.value
    assert retained.artifact_policy == ArtifactPolicy.FULL.value

    monkeypatch.setenv("MULTI_STRATEGY_ARTIFACT_POLICY", ArtifactPolicy.NONE.value)
    overridden = batch._build_batch_runtime_options(cfg, keep_artifacts=True)
    assert overridden.artifact_policy == ArtifactPolicy.NONE.value


def test_windows_tree_cleanup_uses_taskkill_tree_force(monkeypatch: pytest.MonkeyPatch) -> None:
    process = _FakeProcess(pid=24680)
    calls: list[tuple[list[str], dict[str, object]]] = []
    monkeypatch.setattr(batch, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(batch.subprocess, "run", lambda command, **kwargs: calls.append((command, kwargs)))

    batch._terminate_process_tree(process, grace_sec=0.1, force_tree=True)

    assert calls == [
        (
            ["taskkill", "/PID", "24680", "/T", "/F"],
            {"check": False, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL},
        )
    ]
    assert process.wait_timeouts == [0.1]


def test_tree_cleanup_kills_and_reaps_parent_when_tree_command_does_not_stop_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = _FakeProcess(pid=24681)

    def _wait(timeout=None):
        process.wait_timeouts.append(timeout)
        if len(process.wait_timeouts) == 1:
            raise subprocess.TimeoutExpired(cmd="child", timeout=timeout)
        process.returncode = -9
        return -9

    process.wait = _wait  # type: ignore[method-assign]
    monkeypatch.setattr(batch, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(batch.subprocess, "run", lambda *args, **kwargs: None)

    batch._terminate_process_tree(process, grace_sec=0.1, force_tree=True)

    assert process.killed is True
    assert process.wait_timeouts == [0.1, 0.1]
    assert process.returncode == -9


@pytest.mark.parametrize("value", ["nan", "inf", "-inf", "-1"])
def test_cli_rejects_invalid_timeout_values(value: str) -> None:
    with pytest.raises(ValueError, match="finite number >= 0"):
        batch._parse_cli_options([f"--timeout-sec={value}"])
