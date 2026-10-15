"""Authenticated Codex account and bounded strategy-production endpoints."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from web.codex_contract import authoring_capabilities
from web.codex_conversations import (
    bind_run,
    cancel_reply,
    create_conversation,
    generation_context,
    get_conversation,
    list_conversations,
    send_message,
)
from web.codex_sdk_process import account_operation
from web.codex_service import (
    CodexRequestError,
    cancel_run,
    config_for_run,
    delete_run,
    get_run,
    install_run,
    list_runs,
    resume_run,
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
        return jsonify({"error": "请联系管理员在服务器本机连接策略研究服务"}), 403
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
        data = request.get_json(silent=True)
        conversation_id = data.pop("conversation_id", None) if isinstance(data, dict) else None
        if conversation_id is not None:
            get_conversation(conversation_id)
        return jsonify(
            {
                "run": start_run(
                    data, conversation_id=conversation_id, on_start=bind_run, context_provider=generation_context
                )
            }
        ), 202
    except RuntimeError as exc:
        return jsonify({"error": str(exc)[:2000]}), 503


@codex_api.get("/conversations")
def conversations():
    return jsonify({"conversations": list_conversations()})


@codex_api.post("/conversations")
def new_conversation():
    return jsonify({"conversation": create_conversation(request.get_json(silent=True))}), 201


@codex_api.get("/conversations/<conversation_id>")
def conversation_detail(conversation_id):
    return jsonify({"conversation": get_conversation(conversation_id)})


@codex_api.post("/conversations/<conversation_id>/messages")
def conversation_message(conversation_id):
    try:
        return jsonify({"conversation": send_message(conversation_id, request.get_json(silent=True))}), 202
    except RuntimeError as exc:
        return jsonify({"error": str(exc)[:2000]}), 503


@codex_api.post("/conversations/<conversation_id>/cancel")
def conversation_cancel(conversation_id):
    return jsonify({"conversation": cancel_reply(conversation_id)})


@codex_api.get("/runs/<task_id>")
def run_detail(task_id: str):
    return jsonify({"run": get_run(task_id)})


@codex_api.delete("/runs/<task_id>")
def remove_run(task_id: str):
    return jsonify(delete_run(task_id))


@codex_api.post("/runs/<task_id>/cancel")
def cancel(task_id: str):
    return jsonify({"run": cancel_run(task_id)})


@codex_api.post("/runs/<task_id>/resume")
def resume(task_id: str):
    return jsonify({"run": resume_run(task_id, context_provider=generation_context)}), 202


@codex_api.get("/runs/<task_id>/source")
def source(task_id: str):
    return jsonify({"source": source_for_run(task_id), "config": config_for_run(task_id)})


@codex_api.post("/runs/<task_id>/install")
@exclusive_maintenance_task("codex_strategy_install")
def install(task_id: str):
    return jsonify({"strategy": install_run(task_id)})
