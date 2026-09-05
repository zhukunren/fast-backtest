from __future__ import annotations

import csv
import json
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from backtest.artifacts import ArtifactPolicy
from tools import multi_strategy_backtest as batch


pytestmark = pytest.mark.unit


class _Progress:
    def __init__(self, items) -> None:
        self.items = list(items)
        self.postfixes: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def __iter__(self):
        return iter(self.items)

    def set_postfix_str(self, value: str) -> None:
        self.postfixes.append(value)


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


def _result(module: str, status: str) -> batch.StrategyResult:
    return batch.StrategyResult(
        module=module,
        status=status,
        duration=0.25,
        output_dir=Path("output") / module,
        timed_out=status == "timeout",
        error=(
            json.dumps(
                {
                    "type": "wall_clock_timeout",
                    "module": module,
                    "timeout_sec": 1.0,
                },
                sort_keys=True,
            )
            if status == "timeout"
            else None
        ),
    )


def test_batch_runtime_artifact_policy_defaults_follow_retention_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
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


def test_strategy_subprocess_timeout_terminates_tree_and_returns_structured_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = _FakeProcess()

    def _timeout_wait(timeout=None):
        process.wait_timeouts.append(timeout)
        raise subprocess.TimeoutExpired(cmd="child", timeout=timeout)

    process.wait = _timeout_wait  # type: ignore[method-assign]
    terminated: list[tuple[object, bool]] = []

    def _terminate(target, *, grace_sec=5.0, force_tree=False):
        _ = grace_sec
        terminated.append((target, force_tree))
        target.returncode = -9

    monkeypatch.setattr(batch.subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(batch, "_child_creation_kwargs", lambda: {})
    monkeypatch.setattr(batch, "_terminate_process_tree", _terminate)
    batch._ACTIVE_CHILD_PROCESSES.clear()

    result = batch._run_strategy_subprocess(
        "strategy_library.generated.alpha",
        output_root=tmp_path / "work",
        keep_artifacts=False,
        artifact_policy=ArtifactPolicy.NONE.value,
        timeout_sec=0.05,
        result_dir=tmp_path / "child_results",
    )

    assert result.status == "timeout"
    assert result.timed_out is True
    assert result.exit_code == -9
    assert json.loads(result.error or "{}") == {
        "module": "strategy_library.generated.alpha",
        "timeout_sec": 0.05,
        "type": "wall_clock_timeout",
    }
    assert process.wait_timeouts == [0.05]
    assert terminated == [(process, True)]
    assert batch._ACTIVE_CHILD_PROCESSES == set()


def test_strategy_subprocess_keyboard_interrupt_force_terminates_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = _FakeProcess()

    def _interrupt_wait(timeout=None):
        process.wait_timeouts.append(timeout)
        raise KeyboardInterrupt()

    process.wait = _interrupt_wait  # type: ignore[method-assign]
    terminated: list[tuple[object, bool]] = []

    def _terminate(target, *, grace_sec=5.0, force_tree=False):
        _ = grace_sec
        terminated.append((target, force_tree))

    monkeypatch.setattr(batch.subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(batch, "_child_creation_kwargs", lambda: {})
    monkeypatch.setattr(batch, "_terminate_process_tree", _terminate)
    batch._ACTIVE_CHILD_PROCESSES.clear()

    with pytest.raises(KeyboardInterrupt):
        batch._run_strategy_subprocess(
            "strategy_library.generated.alpha",
            output_root=tmp_path / "work",
            keep_artifacts=False,
            artifact_policy=ArtifactPolicy.NONE.value,
            timeout_sec=10.0,
            result_dir=tmp_path / "child_results",
        )

    assert process.wait_timeouts == [10.0]
    assert terminated == [(process, True)]
    assert batch._ACTIVE_CHILD_PROCESSES == set()


def test_strategy_subprocess_reads_child_result_and_records_exit_code(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result_dir = tmp_path / "child_results"
    result_path = result_dir / "alpha.json"
    process = _FakeProcess(return_code=0)

    def _wait(timeout=None):
        process.wait_timeouts.append(timeout)
        process.returncode = 0
        result_path.write_text(
            json.dumps(
                batch._result_to_payload(
                    batch.StrategyResult(
                        module="strategy_library.generated.alpha",
                        status="completed",
                        duration=1.5,
                        output_dir=tmp_path / "work" / "alpha",
                        final_net_value=1.1,
                    )
                )
            ),
            encoding="utf-8",
        )
        return 0

    process.wait = _wait  # type: ignore[method-assign]
    monkeypatch.setattr(batch.subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(batch, "_child_creation_kwargs", lambda: {})

    result = batch._run_strategy_subprocess(
        "strategy_library.generated.alpha",
        output_root=tmp_path / "work",
        keep_artifacts=False,
        artifact_policy=ArtifactPolicy.NONE.value,
        timeout_sec=10.0,
        result_dir=result_dir,
    )

    assert result.status == "completed"
    assert result.final_net_value == pytest.approx(1.1)
    assert result.exit_code == 0
    assert result.checkpoint_path == result_path


def test_strategy_subprocess_without_result_is_structured_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = _FakeProcess(return_code=7)
    monkeypatch.setattr(batch.subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(batch, "_child_creation_kwargs", lambda: {})

    result = batch._run_strategy_subprocess(
        "strategy_library.generated.alpha",
        output_root=tmp_path / "work",
        keep_artifacts=False,
        artifact_policy=ArtifactPolicy.NONE.value,
        timeout_sec=10.0,
        result_dir=tmp_path / "child_results",
    )

    assert result.status == "failed"
    assert result.exit_code == 7
    assert json.loads(result.error or "{}") == {
        "exit_code": 7,
        "type": "child_no_result",
    }


def test_windows_tree_cleanup_uses_taskkill_tree_force(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = _FakeProcess(pid=24680)
    calls: list[tuple[list[str], dict[str, object]]] = []
    monkeypatch.setattr(batch, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(
        batch.subprocess,
        "run",
        lambda command, **kwargs: calls.append((command, kwargs)),
    )

    batch._terminate_process_tree(process, grace_sec=0.1, force_tree=True)

    assert calls == [
        (
            ["taskkill", "/PID", "24680", "/T", "/F"],
            {
                "check": False,
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
            },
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


def test_timeout_checkpoint_is_incremental_and_next_strategy_runs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_dir = tmp_path / "multi_strategy"
    checkpoint_path = output_dir / "checkpoint.json"
    targets = [
        "strategy_library.generated.alpha",
        "strategy_library.generated.beta",
    ]
    calls: list[str] = []

    def _run(module: str, **kwargs):
        _ = kwargs
        calls.append(module)
        if module.endswith("beta"):
            payload = json.loads(checkpoint_path.read_text(encoding="utf-8"))
            assert payload["status"] == "running"
            assert payload["completed_count"] == 1
            assert payload["results"][0]["status"] == "timeout"
            with (output_dir / "summary.csv").open(
                newline="",
                encoding="utf-8-sig",
            ) as handle:
                assert [row["status"] for row in csv.DictReader(handle)] == ["timeout"]
            return _result(module, "completed")
        return _result(module, "timeout")

    monkeypatch.setattr(batch, "tqdm", lambda items, **kwargs: _Progress(items))
    monkeypatch.setattr(batch, "_run_strategy_subprocess", _run)
    batch._write_batch_checkpoint(
        checkpoint_path,
        targets=targets,
        results=[],
        status="running",
        timeout_sec=1.0,
    )

    with batch.SummaryCsvWriter(output_dir) as writer:
        results = batch._run_strategy_targets(
            targets,
            output_root=output_dir / "work",
            keep_artifacts=False,
            artifact_policy=ArtifactPolicy.NONE.value,
            timeout_sec=1.0,
            result_dir=output_dir / "child_results",
            summary_writer=writer,
            checkpoint_path=checkpoint_path,
        )

    payload = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    assert calls == targets
    assert [result.status for result in results] == ["timeout", "completed"]
    assert payload["completed_count"] == 2
    assert [item["status"] for item in payload["results"]] == [
        "timeout",
        "completed",
    ]
    assert payload["results"][0]["timed_out"] is True
    assert json.loads(payload["results"][0]["error"])["type"] == "wall_clock_timeout"


def test_parallel_supervisor_writes_checkpoint_after_each_completion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_dir = tmp_path / "multi_strategy"
    checkpoint_path = output_dir / "checkpoint.json"
    targets = [
        "strategy_library.generated.alpha",
        "strategy_library.generated.beta",
        "strategy_library.generated.gamma",
    ]
    started: list[str] = []

    def _run(module: str, **kwargs):
        _ = kwargs
        started.append(module)
        if module.endswith("beta"):
            time.sleep(0.05)
        elif module.endswith("gamma"):
            time.sleep(0.01)
        return _result(module, "completed")

    monkeypatch.setattr(batch, "_run_strategy_subprocess", _run)
    batch._write_batch_checkpoint(
        checkpoint_path,
        targets=targets,
        results=[],
        status="running",
        timeout_sec=1.0,
    )

    with batch.SummaryCsvWriter(output_dir) as writer:
        results = batch._run_strategy_targets(
            targets,
            output_root=output_dir / "work",
            keep_artifacts=False,
            artifact_policy=ArtifactPolicy.NONE.value,
            timeout_sec=1.0,
            result_dir=output_dir / "child_results",
            summary_writer=writer,
            checkpoint_path=checkpoint_path,
            outer_workers=2,
        )

    payload = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    assert len(started) == 3
    assert payload["completed_count"] == 3
    assert [item["module"] for item in payload["results"]] == [
        result.module for result in results
    ]
    with (output_dir / "summary.csv").open(
        newline="",
        encoding="utf-8-sig",
    ) as handle:
        assert len(list(csv.DictReader(handle))) == 3


def test_parallel_supervisor_uses_main_process_scheduler(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_dir = tmp_path / "multi_strategy"
    checkpoint_path = output_dir / "checkpoint.json"
    targets = ["strategy_library.generated.alpha"]

    monkeypatch.setattr(
        batch,
        "_run_strategy_subprocess",
        lambda module, **kwargs: _result(module, "completed"),
    )

    batch._write_batch_checkpoint(
        checkpoint_path,
        targets=targets,
        results=[],
        status="running",
        timeout_sec=1.0,
    )

    with batch.SummaryCsvWriter(output_dir) as writer:
        results = batch._run_strategy_targets(
            targets,
            output_root=output_dir / "work",
            keep_artifacts=False,
            artifact_policy=ArtifactPolicy.NONE.value,
            timeout_sec=1.0,
            result_dir=output_dir / "child_results",
            summary_writer=writer,
            checkpoint_path=checkpoint_path,
            outer_workers=2,
        )

    assert [result.status for result in results] == ["completed"]


def test_keyboard_interrupt_cleans_active_processes_and_checkpoints(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_dir = tmp_path / "multi_strategy"
    checkpoint_path = output_dir / "checkpoint.json"
    cleaned: list[bool] = []
    monkeypatch.setattr(batch, "tqdm", lambda items, **kwargs: _Progress(items))
    monkeypatch.setattr(
        batch,
        "_run_strategy_subprocess",
        lambda *args, **kwargs: (_ for _ in ()).throw(KeyboardInterrupt()),
    )
    monkeypatch.setattr(batch, "_terminate_active_processes", lambda: cleaned.append(True))

    with batch.SummaryCsvWriter(output_dir) as writer:
        with pytest.raises(KeyboardInterrupt):
            batch._run_strategy_targets(
                ["strategy_library.generated.alpha"],
                output_root=output_dir / "work",
                keep_artifacts=False,
                artifact_policy=ArtifactPolicy.NONE.value,
                timeout_sec=1.0,
                result_dir=output_dir / "child_results",
                summary_writer=writer,
                checkpoint_path=checkpoint_path,
            )

    payload = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    assert cleaned == [True]
    assert payload["status"] == "interrupted"
    assert payload["completed_count"] == 0


@pytest.mark.parametrize("value", ["nan", "inf", "-inf", "-1"])
def test_cli_rejects_invalid_timeout_values(value: str) -> None:
    with pytest.raises(ValueError, match="finite number >= 0"):
        batch._parse_cli_options([f"--timeout-sec={value}"])
