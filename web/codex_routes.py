"""Authenticated Codex account and bounded strategy-production endpoints."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from web.codex_contract import authoring_capabilities
from web.codex_sdk_process import account_operation
from web.codex_service import (
    CodexRequestError,
    cancel_run,
    config_for_run,
    get_run,
    install_run,
    list_runs,
    source_for_run,
    start_run,
)
from web.maintenance_common import MaintenanceRequestError
from web.request_security import authorize_sensitive_request
from web.task_gate import exclusive_maintenance_task

codex_api = Blueprint("codex_api", __name__, url_prefix="/api/codex")


@codex_api.before_request
def authorize():
    return authorize_sensitive_request()


@codex_api.errorhandler(CodexRequestError)
@codex_api.errorhandler(MaintenanceRequestError)
def request_error(exc):
    return jsonify({"error": str(exc)}), exc.status_code


@codex_api.get("/status")
def status():
    try:
        return jsonify({"available": True, **account_operation("status")})
    except Exception as exc:
        return jsonify({"available": False, "authenticated": False, "models": [], "error": str(exc)[:2000]})


@codex_api.get("/capabilities")
def capabilities():
    return jsonify(authoring_capabilities())


@codex_api.post("/login")
def login():
    # Account ownership belongs to the host operator, even in remote deployments.
    from web.request_security import _is_loopback_request, _is_loopback_request_host

    if not _is_loopback_request() or not _is_loopback_request_host():
        return jsonify({"error": "请在服务器本机打开面板完成 Codex 账号登录"}), 403
    try:
        return jsonify(account_operation("login"))
    except Exception as exc:
        return jsonify({"error": str(exc)[:2000]}), 503


@codex_api.get("/runs")
def runs():
    return jsonify({"runs": list_runs()})


@codex_api.post("/runs")
def submit():
    try:
        return jsonify({"run": start_run(request.get_json(silent=True))}), 202
    except RuntimeError as exc:
        return jsonify({"error": str(exc)[:2000]}), 503


@codex_api.get("/runs/<task_id>")
def run_detail(task_id: str):
    return jsonify({"run": get_run(task_id)})


@codex_api.post("/runs/<task_id>/cancel")
def cancel(task_id: str):
    return jsonify({"run": cancel_run(task_id)})


@codex_api.get("/runs/<task_id>/source")
def source(task_id: str):
    return jsonify({"source": source_for_run(task_id), "config": config_for_run(task_id)})


@codex_api.post("/runs/<task_id>/install")
@exclusive_maintenance_task("codex_strategy_install")
def install(task_id: str):
    return jsonify({"strategy": install_run(task_id)})
