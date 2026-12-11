"""Market-data update task construction for the Web maintenance console."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

from config import get_config
from data import panel_path_from_env
from web.operations.common import (
    PROJECT_ROOT,
    MaintenanceRequestError,
    MaintenanceTask,
    checkpoint_task,
    finish_task,
    run_command,
    set_last_task_kind,
    start_maintenance_task,
)
from web.operations.logs import log_event
from web.tasks.progress import TaskOwnershipError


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
    cfg = get_config()
    output = Path(panel_path_from_env(cfg=cfg))
    if not output.is_absolute():
        base = (
            getattr(cfg, "repo_root", None) or getattr(getattr(cfg, "paths", None), "repo_root", None) or PROJECT_ROOT
        )
        output = Path(base) / output
    if output.is_dir():
        raise MaintenanceRequestError("行情更新目标必须是 Parquet 文件，不能直接更新快照目录。")

    command = [
        sys.executable,
        str(panel_script),
        "--mode",
        "auto",
        "--full-source",
        "daily",
        "--output",
        str(output.resolve()),
        "--verify",
        "--workers",
        str(max_workers),
    ]
    if dry_run:
        command.append("--dry-run")
    return [MaintenanceTask("rebuild_panel", "更新 Panel", tuple(command))]


def start_data_update(payload: dict[str, Any]) -> bool:
    tasks = build_data_update_tasks(payload)
    try:
        idle_timeout = float(os.environ.get("WEB_DATA_UPDATE_IDLE_TIMEOUT_SEC", "1800"))
    except ValueError as exc:
        raise MaintenanceRequestError("行情更新无进展超时必须是有限正数", status_code=503) from exc
    if not 0 < idle_timeout < float("inf"):
        raise MaintenanceRequestError("行情更新无进展超时必须是有限正数", status_code=503)
    task_lease = start_maintenance_task(total=len(tasks))
    if task_lease is None:
        return False
    set_last_task_kind("data_update", task_lease=task_lease)
    task_lease.update_metadata(
        data_progress={"stage": "preparing", "completed": 0, "total": 0, "unit": ""},
        data_log={"stdout": "", "stderr": ""},
    )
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
                    with tempfile.TemporaryDirectory(prefix="web-panel-progress-") as progress_dir:
                        progress_path = Path(progress_dir) / "progress.json"
                        last_progress = None

                        def sync_progress() -> None:
                            nonlocal last_progress
                            checkpoint_task(task_lease)
                            try:
                                progress = json.loads(progress_path.read_text(encoding="utf-8"))
                            except (FileNotFoundError, json.JSONDecodeError):
                                return
                            if isinstance(progress, dict) and progress != last_progress:
                                task_lease.update_metadata(data_progress=progress)
                                last_progress = progress

                        def sync_output(stdout: str, stderr: str) -> None:
                            checkpoint_task(task_lease)
                            task_lease.update_metadata(data_log={"stdout": stdout, "stderr": stderr})

                        tracked_task = replace(task, command=(*task.command, "--progress-json", str(progress_path)))
                        result = run_command(
                            tracked_task,
                            idle_timeout=idle_timeout,
                            activity=lambda: last_progress,
                            on_tick=sync_progress,
                            on_output=sync_output,
                        )
                if result["status"] == "failed":
                    has_failure = True
                    failed_count += 1
                checkpoint_task(task_lease)
                task_lease.append_result(result, deep=True)
        except TaskOwnershipError as exc:
            log_event("WARNING", "maintenance", "Data update worker stopped after task ownership loss", error=str(exc))
        finally:
            finish_task("data_update", failed_count=failed_count, task_lease=task_lease)

    try:
        threading.Thread(target=_worker, name="web-data-update", daemon=True).start()
    except Exception:
        try:
            task_lease.cancel(reason="worker_start_failed")
        except TaskOwnershipError:
            pass
        finally:
            task_lease.stop_heartbeat()
        raise
    return True


__all__ = ["build_data_update_tasks", "start_data_update"]
