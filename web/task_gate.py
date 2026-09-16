"""Mutual-exclusion responses shared by backtest and maintenance routes."""
from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Any

from flask import jsonify, make_response

from web.log_service import log_event
from web.maintenance_common import finish_task, set_last_task_kind, start_maintenance_task
from web.maintenance_service import get_maintenance_progress, is_maintenance_running
from web.task_states import get_backtest_progress, is_backtest_running


def reject_backtest_submission_if_busy(*, backtest_running: bool | None = None):
    if is_maintenance_running():
        log_event(
            "WARNING",
            "backtest_api",
            "Backtest run rejected because maintenance is running",
        )
        return jsonify({
            "error": "maintenance_running",
            "progress": get_maintenance_progress(),
        }), 409
    if is_backtest_running() if backtest_running is None else backtest_running:
        log_event(
            "WARNING",
            "backtest_api",
            "Backtest run rejected because another task is running",
        )
        return jsonify({"error": "backtest_running", "progress": get_backtest_progress()}), 409
    return None


def reject_maintenance_submission_if_busy():
    if is_backtest_running():
        return jsonify({"error": "backtest_running", "progress": get_backtest_progress()}), 409
    if is_maintenance_running():
        return jsonify({
            "error": "maintenance_running",
            "progress": get_maintenance_progress(),
        }), 409
    return None


def exclusive_maintenance_task(kind: str):
    """Hold the shared task lease throughout a synchronous maintenance view."""
    def decorate(view: Callable[..., Any]):
        @wraps(view)
        def wrapped(*args, **kwargs):
            task_lease = start_maintenance_task(total=1)
            if task_lease is None:
                busy_response = reject_maintenance_submission_if_busy()
                if busy_response is not None:
                    return busy_response
                return jsonify({"error": "maintenance_running"}), 409

            failed_count = 1
            try:
                set_last_task_kind(kind, task_lease=task_lease)
                response = make_response(view(*args, **kwargs))
                failed_count = int(response.status_code >= 400)
                task_lease.append_result({
                    "task": kind,
                    "status": "failed" if failed_count else "completed",
                    "http_status": response.status_code,
                })
                return response
            finally:
                finish_task(kind, failed_count=failed_count, task_lease=task_lease)

        return wrapped

    return decorate


__all__ = [
    "exclusive_maintenance_task",
    "reject_backtest_submission_if_busy",
    "reject_maintenance_submission_if_busy",
]
