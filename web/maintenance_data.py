"""Market-data update task construction for the Web maintenance console."""
from __future__ import annotations

import sys
import threading
from typing import Any

from web.log_service import log_event
from web.maintenance_common import (
    PROJECT_ROOT,
    MaintenanceRequestError,
    MaintenanceTask,
    checkpoint_task,
    finish_task,
    run_command,
    set_last_task_kind,
    start_maintenance_task,
)
from web.task_coordinator import TaskOwnershipError


def _as_bool(value: Any, *, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def build_data_update_tasks(payload: dict[str, Any]) -> list[MaintenanceTask]:
    raw_max_workers = payload.get("max_workers")
    try:
        max_workers = int(2 if raw_max_workers in {None, ""} else raw_max_workers)
    except (TypeError, ValueError) as exc:
        raise MaintenanceRequestError("并发数必须是整数") from exc
    if not 1 <= max_workers <= 32:
        raise MaintenanceRequestError("并发数必须在 1 到 32 之间")

    panel_script = PROJECT_ROOT / "tools" / "update_panel_online.py"
    dry_run = _as_bool(payload.get("dry_run"))
    if not panel_script.is_file():
        raise MaintenanceRequestError("Panel 缓存脚本不存在", status_code=500)

    command = [
        sys.executable,
        str(panel_script),
        "--mode",
        "auto",
        "--verify",
        "--workers",
        str(max_workers),
        "--quiet",
    ]
    if dry_run:
        command.append("--dry-run")
    return [MaintenanceTask("rebuild_panel", "更新 Panel", tuple(command))]


def start_data_update(payload: dict[str, Any]) -> bool:
    tasks = build_data_update_tasks(payload)
    task_lease = start_maintenance_task(total=len(tasks))
    if task_lease is None:
        return False
    set_last_task_kind("data_update", task_lease=task_lease)
    log_event("INFO", "maintenance", "Data update started", tasks=[task.kind for task in tasks])

    def _worker() -> None:
        has_failure = False
        failed_count = 0
        try:
            for task in tasks:
                checkpoint_task(task_lease)
                task_lease.set_current(task.label)
                if task.kind == "rebuild_panel" and has_failure:
                    result = {
                        "task": task.kind,
                        "label": task.label,
                        "status": "skipped",
                        "return_code": None,
                        "duration_sec": 0.0,
                        "stdout_tail": "",
                        "stderr_tail": "前序数据更新失败，已跳过缓存重建。",
                    }
                else:
                    result = run_command(task)
                if result["status"] == "failed":
                    has_failure = True
                    failed_count += 1
                checkpoint_task(task_lease)
                task_lease.append_result(result, deep=True)
        except TaskOwnershipError as exc:
            log_event(
                "WARNING",
                "maintenance",
                "Data update worker stopped after task ownership loss",
                error=str(exc),
            )
        finally:
            finish_task(
                "data_update",
                failed_count=failed_count,
                task_lease=task_lease,
            )

    try:
        threading.Thread(target=_worker, name="web-data-update", daemon=True).start()
    except Exception:
        try:
            task_lease.reset(deep=True)
        except TaskOwnershipError:
            pass
        raise
    return True


__all__ = ["build_data_update_tasks", "start_data_update"]
