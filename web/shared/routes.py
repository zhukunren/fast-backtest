"""Candidate typed task API blueprint."""
from __future__ import annotations

from collections.abc import Callable

from flask import Blueprint, jsonify, request

from .task_coordinator import ResearchTaskCoordinator, TaskNotFoundError


DYNAMIC_API_PREFIXES = (
    "/api/strategies",
    "/api/library",
    "/api/backtest",
    "/api/compare",
    "/api/factors",
    "/api/factor-runs",
    "/api/tasks",
    "/api/run_events",
)


def create_task_blueprint(
    coordinator: ResearchTaskCoordinator,
    *,
    authorize_cancel: Callable[[], bool] | None = None,
) -> Blueprint:
    blueprint = Blueprint("research_tasks", __name__)

    @blueprint.get("/api/tasks/<task_id>")
    def task_status(task_id: str):
        try:
            task = coordinator.get(task_id)
        except TaskNotFoundError:
            return jsonify({"error": "task not found"}), 404
        return jsonify(task.to_dict())

    @blueprint.post("/api/tasks/<task_id>/cancel")
    def cancel_task(task_id: str):
        if authorize_cancel is not None and not authorize_cancel():
            return jsonify({"error": "unauthorized"}), 401
        body = request.get_json(silent=True)
        reason = str(body.get("reason") or "cancelled") if isinstance(body, dict) else "cancelled"
        try:
            task = coordinator.cancel(task_id, reason=reason)
        except TaskNotFoundError:
            return jsonify({"error": "task not found"}), 404
        return jsonify(task.to_dict())

    return blueprint


__all__ = ["DYNAMIC_API_PREFIXES", "create_task_blueprint"]
