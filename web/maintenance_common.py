"""Shared state and fixed-command execution for Web maintenance tasks."""
from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from web.log_service import log_event
from web.progress_state import ProgressState


PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_TAIL_BYTES = 12_000
MAINTENANCE_PROGRESS = ProgressState(
    current_key="current",
    include_error=True,
    include_task_metadata=True,
)
_TASK_KIND_LOCK = threading.Lock()
_LAST_TASK_KIND = ""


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
    size = handle.tell()
    handle.seek(max(0, size - max_bytes))
    return handle.read().decode("utf-8", errors="replace")


def run_command(task: MaintenanceTask, *, timeout: float | None = None) -> dict[str, Any]:
    started = time.time()
    with tempfile.TemporaryFile() as stdout_file, tempfile.TemporaryFile() as stderr_file:
        try:
            completed = subprocess.run(
                list(task.command),
                cwd=str(PROJECT_ROOT),
                env=command_environment(),
                stdout=stdout_file,
                stderr=stderr_file,
                timeout=timeout,
                check=False,
            )
            return_code: int | None = completed.returncode
            status = "completed" if completed.returncode == 0 else "failed"
        except subprocess.TimeoutExpired:
            return_code = None
            status = "failed"
            timeout_text = f"{timeout:.0f}" if timeout is not None else "unknown"
            stderr_file.write(f"命令执行超时（{timeout_text} 秒）".encode("utf-8"))
        except OSError as exc:
            return_code = None
            status = "failed"
            stderr_file.write(str(exc).encode("utf-8", errors="replace"))
        return {
            "task": task.kind,
            "label": task.label,
            "status": status,
            "return_code": return_code,
            "duration_sec": round(time.time() - started, 1),
            "stdout_tail": _read_binary_tail(stdout_file),
            "stderr_tail": _read_binary_tail(stderr_file),
        }


def set_last_task_kind(kind: str) -> None:
    global _LAST_TASK_KIND
    with _TASK_KIND_LOCK:
        _LAST_TASK_KIND = kind


def get_maintenance_progress() -> dict[str, Any]:
    progress = MAINTENANCE_PROGRESS.snapshot(deep=True)
    with _TASK_KIND_LOCK:
        progress["task_kind"] = _LAST_TASK_KIND
    return progress


def is_maintenance_running() -> bool:
    return MAINTENANCE_PROGRESS.is_running()


def finish_task(kind: str, *, failed_count: int) -> None:
    progress = MAINTENANCE_PROGRESS.finish(deep=True)
    log_event(
        "ERROR" if failed_count else "INFO",
        "maintenance",
        "Maintenance task finished",
        task_kind=kind,
        failed=failed_count,
        elapsed_sec=progress.get("elapsed_sec"),
    )


__all__ = [
    "MAINTENANCE_PROGRESS",
    "PROJECT_ROOT",
    "MaintenanceRequestError",
    "MaintenanceTask",
    "command_environment",
    "finish_task",
    "get_maintenance_progress",
    "is_maintenance_running",
    "run_command",
    "set_last_task_kind",
]
