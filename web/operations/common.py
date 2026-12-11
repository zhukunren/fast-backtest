"""Shared state and fixed-command execution for Web maintenance tasks."""

from __future__ import annotations

import csv
import json
import math
import os
import signal
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from itertools import islice
from pathlib import Path
from typing import Any

from web.operations.logs import log_event
from web.tasks.progress import TaskLease, TaskOwnershipError
from web.tasks.states import MAINTENANCE_PROGRESS

PROJECT_ROOT = Path(__file__).resolve().parents[1].parent
OUTPUT_TAIL_BYTES = 12_000


def _stop_command_tree(process: subprocess.Popen, known_children: dict) -> None:
    """Reap owned descendants, including workers which created new sessions."""
    import psutil

    try:
        for child in psutil.Process(process.pid).children(recursive=True):
            known_children[child.pid] = child
    except psutil.NoSuchProcess:
        pass
    children = list(known_children.values())
    for child in reversed(children):
        try:
            child.kill()
        except psutil.NoSuchProcess:
            pass
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    elif process.poll() is None:
        process.kill()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Owned command could not be reaped; refusing to continue") from exc
    _, alive = psutil.wait_procs(children, timeout=5)
    if any(child.is_running() and child.status() != psutil.STATUS_ZOMBIE for child in alive):
        raise RuntimeError("Owned command descendants could not be reaped; refusing to continue")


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
    idle_timeout: float | None = None,
    activity: Callable[[], object] | None = None,
    on_tick: Callable[[], None] | None = None,
    on_output: Callable[[str, str], None] | None = None,
) -> dict[str, Any]:
    started = time.monotonic()
    last_activity = started
    last_signature = None
    timeout_reason = ""
    known_children: dict = {}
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
                start_new_session=os.name == "posix",
            ) as process:
                try:
                    while True:
                        import psutil

                        try:
                            for child in psutil.Process(process.pid).children(recursive=True):
                                known_children[child.pid] = child
                        except psutil.NoSuchProcess:
                            pass
                        if on_tick is not None:
                            on_tick()
                        publish_output()
                        signature = (
                            os.fstat(stdout_file.fileno()).st_size,
                            os.fstat(stderr_file.fileno()).st_size,
                            activity() if activity is not None else None,
                        )
                        if signature != last_signature:
                            last_activity = time.monotonic()
                            last_signature = signature
                        remaining = None if timeout is None else timeout - (time.monotonic() - started)
                        if remaining is not None and remaining <= 0:
                            timeout_reason = f"命令执行超时（{timeout:.0f} 秒）"
                            raise subprocess.TimeoutExpired(task.command, timeout)
                        if idle_timeout is not None and time.monotonic() - last_activity >= idle_timeout:
                            timeout_reason = f"命令无进展超时（{idle_timeout:.0f} 秒）"
                            raise subprocess.TimeoutExpired(task.command, idle_timeout)
                        try:
                            process.wait(timeout=min(0.5, remaining) if remaining is not None else 0.5)
                            break
                        except subprocess.TimeoutExpired:
                            continue
                    if on_tick is not None:
                        on_tick()
                    publish_output()
                finally:
                    _stop_command_tree(process, known_children)
                return_code: int | None = process.returncode
                status = "completed" if return_code == 0 else "failed"
        except subprocess.TimeoutExpired:
            return_code = None
            status = "failed"
            stderr_file.seek(0, os.SEEK_END)
            stderr_file.write(timeout_reason.encode("utf-8"))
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
            "duration_sec": round(time.monotonic() - started, 1),
            "stdout_tail": _read_binary_tail(stdout_file),
            "stderr_tail": _read_binary_tail(stderr_file),
        }


def set_last_task_kind(kind: str, *, task_lease: TaskLease) -> None:
    task_lease.update_metadata(task_kind=str(kind))


def start_maintenance_task(*, total: int) -> TaskLease | None:
    from strategies.isolation.client import IsolationExecutionError
    from web.domains.codex.execution.isolation_lifecycle import reconcile_web_sandboxes

    try:
        reconcile_web_sandboxes(MAINTENANCE_PROGRESS.task_store)
    except IsolationExecutionError as exc:
        log_event("WARNING", "maintenance", "Sandbox cleanup pending", reason=str(exc))
        return None
    return MAINTENANCE_PROGRESS.start_task(total=total)


def checkpoint_task(task_lease: TaskLease) -> None:
    """Stop a worker before it starts more work after lease loss."""
    task_lease.checkpoint()


def get_maintenance_progress() -> dict[str, Any]:
    progress = MAINTENANCE_PROGRESS.snapshot(deep=True)
    progress.setdefault("task_kind", "")
    progress["latest_trade_date"] = _latest_market_trade_date()
    progress["data_anomalies"] = get_data_anomaly_summary()
    return progress


def _data_anomaly_paths() -> tuple[Path, Path]:
    from config import get_config
    from data import resolve_panel_path

    panel = resolve_panel_path(None, cfg=get_config())
    return panel.with_suffix(".anomalies.json"), panel.with_suffix(".anomalies.csv")


def _read_anomaly_summary(path: Path) -> dict[str, Any]:
    empty = {"report_id": "", "count": 0, "status": "none", "updated_at": None}
    try:
        if not path.is_file():
            return empty
        if path.stat().st_size > 16_384:
            raise ValueError("invalid anomaly summary size")
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or type(value.get("count")) is not int or value["count"] < 0:
            raise ValueError("invalid anomaly count")
        if not isinstance(value.get("report_id"), str) or value.get("status") not in {
            "running",
            "completed",
            "failed",
            "cancelled",
        }:
            raise ValueError("invalid anomaly report")
        return {key: value.get(key) for key in ("report_id", "count", "status", "updated_at", "started_at")}
    except (OSError, ValueError, TypeError):
        return {**empty, "error": "异常行情报告无法读取"}


def get_data_anomaly_summary() -> dict[str, Any]:
    try:
        return _read_anomaly_summary(_data_anomaly_paths()[0])
    except (OSError, ValueError, RuntimeError):
        return {"report_id": "", "count": 0, "status": "none", "updated_at": None, "error": "异常行情报告无法读取"}


def get_data_anomalies(*, offset=0, limit=20) -> dict[str, Any]:
    try:
        offset, limit = int(offset), int(limit)
    except (ValueError, TypeError) as exc:
        raise MaintenanceRequestError("异常记录分页参数必须是整数") from exc
    if offset < 0 or not 1 <= limit <= 100:
        raise MaintenanceRequestError("异常记录偏移不能为负，每页数量应在 1 到 100 之间")
    summary_path, csv_path = _data_anomaly_paths()
    summary = _read_anomaly_summary(summary_path)
    if summary.get("error"):
        raise MaintenanceRequestError(summary["error"], status_code=500)
    items = []
    if offset < summary["count"]:
        try:
            with csv_path.open(encoding="utf-8-sig", newline="") as stream:
                for row in islice(csv.DictReader(stream), offset, min(offset + limit, summary["count"])):
                    values = {name: float(row[name]) for name in ("open", "high", "low", "close", "volume_lots")}
                    if not all(math.isfinite(value) for value in values.values()):
                        raise ValueError("invalid anomaly price")
                    items.append({**values, **{name: row[name] for name in ("stock_code", "trade_date", "issue")}})
        except (OSError, ValueError, KeyError, csv.Error) as exc:
            raise MaintenanceRequestError("异常行情明细无法读取，请刷新后重试", status_code=500) from exc
    if _read_anomaly_summary(summary_path).get("report_id") != summary["report_id"]:
        raise MaintenanceRequestError("新的采集任务已开始，请刷新异常记录", status_code=409)
    return {**summary, "offset": offset, "limit": limit, "items": items}


def _latest_market_trade_date() -> str | None:
    """Read only local metadata; polling must not load the price panel."""
    from config import get_config
    from data import read_published_panel_metadata

    try:
        metadata = read_published_panel_metadata(cfg=get_config())
        if metadata is None:
            return None
        raw = metadata.max_trade_date.strip()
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


def finish_task(kind: str, *, failed_count: int, task_lease: TaskLease) -> bool:
    try:
        progress = task_lease.finish(deep=True)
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
