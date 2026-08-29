"""Operational log and run-event API routes."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from flask import Blueprint, jsonify, request

from web.api_request_support import normalize_client_log_event, parse_bounded_int


@dataclass(frozen=True, slots=True)
class OperationsRouteServices:
    get_log_dir: Callable[[], Path]
    list_log_files: Callable[..., list[dict[str, object]]]
    read_log_tail: Callable[..., dict[str, object]]
    log_event: Callable[..., None]
    list_run_event_files: Callable[..., list[dict[str, object]]]
    read_run_events: Callable[..., dict[str, object]]


def create_operations_blueprint(services: OperationsRouteServices) -> Blueprint:
    blueprint = Blueprint("operations_api", __name__)

    @blueprint.get("/api/logs")
    def logs():
        try:
            limit = parse_bounded_int(request.args.get("limit", "50"), label="limit")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        files = services.list_log_files(limit=limit)
        latest = files[-1]["name"] if files else ""
        return jsonify({"log_dir": str(services.get_log_dir()), "files": files, "latest": latest})

    @blueprint.get("/api/logs/tail")
    def log_tail():
        name = request.args.get("file", "")
        try:
            lines = parse_bounded_int(request.args.get("lines", "200"), label="lines")
            payload = services.read_log_tail(name, lines=lines)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except FileNotFoundError:
            return jsonify({"error": "log file not found"}), 404
        return jsonify(payload)

    @blueprint.post("/api/logs/client")
    def client_log():
        data = request.get_json(silent=True)
        try:
            message, level, event, page, fields = normalize_client_log_event(data)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        services.log_event(
            level,
            "client",
            message,
            event=event,
            page=page,
            fields=fields,
        )
        return jsonify({"ok": True})

    @blueprint.get("/api/run_events")
    def run_events():
        try:
            limit = parse_bounded_int(request.args.get("limit", "50"), label="limit")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        files = services.list_run_event_files(limit=limit)
        latest = files[-1]["run_id"] if files else ""
        return jsonify({"files": files, "latest": latest})

    @blueprint.get("/api/run_events/<run_id>")
    def run_event_detail(run_id: str):
        try:
            lines = parse_bounded_int(request.args.get("lines", "200"), label="lines")
            payload = services.read_run_events(run_id, lines=lines)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except FileNotFoundError:
            return jsonify({"error": "run events not found"}), 404
        return jsonify(payload)

    return blueprint


__all__ = ["OperationsRouteServices", "create_operations_blueprint"]
