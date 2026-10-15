"""Shared state and fixed-command execution for Web maintenance tasks."""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from web.log_service import log_event
from web.task_coordinator import TaskLease, TaskOwnershipError
from web.task_states import MAINTENANCE_PROGRESS

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_TAIL_BYTES = 12_000


class MaintenanceRequestError(ValueError):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class MaintenanceTask:
    kind: str
    label: str
    command: tuple[str, ...]


def command_environment() -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GCM_INTERACTIVE"] = "Never"
    return env


def _read_binary_tail(handle, *, max_bytes: int = OUTPUT_TAIL_BYTES) -> str:
    handle.flush()
    # Use a separate reader so polling cannot change the child's write offset.
    with open(handle.name, "rb") as reader:
        size = reader.seek(0, os.SEEK_END)
        reader.seek(max(0, size - max_bytes))
        return reader.read(max_bytes).decode("utf-8", errors="replace")


def run_command(
    task: MaintenanceTask,
    *,
    timeout: float | None = None,
    on_tick: Callable[[], None] | None = None,
    on_output: Callable[[str, str], None] | None = None,
) -> dict[str, Any]:
    started = time.time()
    with (
        tempfile.TemporaryDirectory(prefix="web-command-output-") as output_dir,
        (Path(output_dir) / "stdout.log").open("w+b") as stdout_file,
        (Path(output_dir) / "stderr.log").open("w+b") as stderr_file,
    ):
        last_output = None

        def publish_output() -> None:
            nonlocal last_output
            if on_output is None:
                return
            output = (_read_binary_tail(stdout_file), _read_binary_tail(stderr_file))
            if output != last_output:
                on_output(*output)
                last_output = output

        try:
            with subprocess.Popen(
                list(task.command),
                cwd=str(PROJECT_ROOT),
                env=command_environment(),
                stdout=stdout_file,
                stderr=stderr_file,
            ) as process:
                try:
                    while True:
                        if on_tick is not None:
                            on_tick()
                        publish_output()
                        remaining = None if timeout is None else timeout - (time.time() - started)
                        if remaining is not None and remaining <= 0:
                            raise subprocess.TimeoutExpired(task.command, timeout)
                        try:
                            process.wait(timeout=min(0.5, remaining) if remaining is not None else 0.5)
                            break
                        except subprocess.TimeoutExpired:
                            continue
                    if on_tick is not None:
                        on_tick()
                    publish_output()
                except BaseException:
                    process.kill()
                    process.wait()
                    raise
                return_code: int | None = process.returncode
                status = "completed" if return_code == 0 else "failed"
        except subprocess.TimeoutExpired:
            return_code = None
            status = "failed"
            timeout_text = f"{timeout:.0f}" if timeout is not None else "unknown"
            stderr_file.write(f"命令执行超时（{timeout_text} 秒）".encode("utf-8"))
        except OSError as exc:
            return_code = None
            status = "failed"
            stderr_file.write(str(exc).encode("utf-8", errors="replace"))
        publish_output()
        return {
            "task": task.kind,
            "label": task.label,
            "status": status,
            "return_code": return_code,
            "duration_sec": round(time.time() - started, 1),
            "stdout_tail": _read_binary_tail(stdout_file),
            "stderr_tail": _read_binary_tail(stderr_file),
        }


def set_last_task_kind(kind: str, *, task_lease: TaskLease | None = None) -> None:
    target = task_lease or MAINTENANCE_PROGRESS
    target.update_metadata(task_kind=str(kind))


def start_maintenance_task(*, total: int) -> TaskLease | None:
    return MAINTENANCE_PROGRESS.start_task(total=total)


def checkpoint_task(task_lease: TaskLease) -> None:
    """Stop a worker before it starts more work after lease loss."""
    task_lease.checkpoint()


def get_maintenance_progress() -> dict[str, Any]:
    progress = MAINTENANCE_PROGRESS.snapshot(deep=True)
    progress.setdefault("task_kind", "")
    progress["latest_trade_date"] = _latest_market_trade_date()
    return progress


def _latest_market_trade_date() -> str | None:
    """Read only local metadata; polling must not load the price panel."""
    from config import get_config
    from data.market_panel import _resolve_panel_path
    from data.panel_contract import PANEL_CONTRACT

    try:
        panel_path = _resolve_panel_path(None, cfg=get_config())
        if not panel_path.is_file():
            return None
        manifest = PANEL_CONTRACT.load_manifest(panel_path) or {}
        raw = str(manifest.get("max_trade_date") or "").strip()
        for fmt in ("%Y%m%d", "%Y-%m-%d"):
            try:
                return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
    except Exception:
        # Missing or unreadable metadata must not break maintenance controls.
        return None
    return None


def is_maintenance_running() -> bool:
    return MAINTENANCE_PROGRESS.is_running()


def finish_task(kind: str, *, failed_count: int, task_lease: TaskLease | None = None) -> bool:
    target = task_lease or MAINTENANCE_PROGRESS
    try:
        progress = target.finish(deep=True)
    except TaskOwnershipError as exc:
        log_event(
            "WARNING",
            "maintenance",
            "Maintenance worker did not finish after task ownership loss",
            task_kind=kind,
            error=str(exc),
        )
        return False
    incomplete = int(progress.get("total", 0) or 0) > 0 and int(progress.get("completed", 0) or 0) != int(
        progress.get("total", 0) or 0
    )
    effective_failed_count = int(failed_count) + int(bool(progress.get("failed")) or incomplete)
    log_event(
        "ERROR" if effective_failed_count else "INFO",
        "maintenance",
        "Maintenance task finished",
        task_kind=kind,
        failed=effective_failed_count,
        completed=progress.get("completed"),
        total=progress.get("total"),
        elapsed_sec=progress.get("elapsed_sec"),
    )
    return True


__all__ = [
    "MAINTENANCE_PROGRESS",
    "PROJECT_ROOT",
    "MaintenanceRequestError",
    "MaintenanceTask",
    "command_environment",
    "checkpoint_task",
    "finish_task",
    "get_maintenance_progress",
    "is_maintenance_running",
    "run_command",
    "set_last_task_kind",
    "start_maintenance_task",
]
