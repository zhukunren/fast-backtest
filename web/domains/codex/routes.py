"""Authenticated Codex account and bounded strategy-production endpoints."""

from __future__ import annotations

import os

from flask import Blueprint, jsonify, request

from web.domains.codex.execution.sdk_process import account_operation
from web.domains.codex.requests.identity import authorize_codex_request, current_principal
from web.domains.codex.requests.request_contract import authoring_capabilities
from web.domains.codex.requests.result_projection import public_error, public_run
from web.domains.codex.service import (
    CodexRequestError,
    cancel_run,
    config_for_run,
    delete_run,
    get_run,
    install_run,
    list_runs,
    resume_run,
    start_run,
)
from web.domains.codex.sessions.conversations import (
    bind_run,
    cancel_reply,
    create_conversation,
    generation_context,
    get_conversation,
    list_conversations,
    send_message,
)
from web.operations.common import MaintenanceRequestError
from web.strategies.artifact_store import ArtifactUnavailable
from web.tasks.gate import exclusive_maintenance_task

codex_api = Blueprint("codex_api", __name__, url_prefix="/api/codex")


@codex_api.before_request
def authorize():
    error = authorize_codex_request()
    if error is not None or request.method == "OPTIONS":
        return error
    if request.path.startswith("/api/codex/conversations") and not current_principal().operator:
        return jsonify({"error": "该会话仅供服务器授权使用"}), 403
    if request.endpoint == "codex_api.install" and not current_principal().operator:
        try:
            get_run((request.view_args or {}).get("task_id", ""), principal=current_principal())
        except CodexRequestError as exc:
            return jsonify({"error": str(exc)}), exc.status_code
    return None


@codex_api.errorhandler(CodexRequestError)
@codex_api.errorhandler(MaintenanceRequestError)
def request_error(exc):
    return jsonify({"error": str(exc)}), exc.status_code


@codex_api.errorhandler(FileNotFoundError)
def artifact_not_found(exc):
    return jsonify({"error": "strategy_not_found"}), 404


@codex_api.errorhandler(ArtifactUnavailable)
def artifact_error(exc):
    return jsonify({"error": str(exc)}), 409


@codex_api.get("/status")
def status():
    try:
        return jsonify(
            {
                "available": True,
                "operator": current_principal().operator,
                "valid_backtests_only": os.environ.get("WEB_CODEX_EXECUTION_MODE") == "project",
                **account_operation("status"),
            }
        )
    except Exception as exc:
        return jsonify(
            {
                "available": False,
                "authenticated": False,
                "operator": current_principal().operator,
                "models": [],
                "error": public_error(exc),
            }
        )


@codex_api.get("/capabilities")
def capabilities():
    return jsonify(authoring_capabilities())


@codex_api.post("/login")
def login():
    # Account ownership belongs to the host operator, even in remote deployments.
    from web.http.security import _is_loopback_request, _is_loopback_request_host

    if not current_principal().operator or not _is_loopback_request() or not _is_loopback_request_host():
        return jsonify({"error": "请联系管理员在服务器本机连接策略研究服务"}), 403
    try:
        return jsonify(account_operation("login"))
    except Exception as exc:
        return jsonify({"error": public_error(exc)}), 503


@codex_api.get("/runs")
def runs():
    return jsonify({"runs": [public_run(run) for run in list_runs(principal=current_principal())]})


@codex_api.post("/runs")
def submit():
    try:
        data = request.get_json(silent=True)
        conversation_id = data.pop("conversation_id", None) if isinstance(data, dict) else None
        if conversation_id is not None:
            if not current_principal().operator:
                return jsonify({"error": "对话不存在"}), 404
            get_conversation(conversation_id)
        kwargs = {"principal": current_principal()}
        if conversation_id is not None:
            kwargs.update(conversation_id=conversation_id, on_start=bind_run, context_provider=generation_context)
        return jsonify({"run": public_run(start_run(data, **kwargs))}), 202
    except RuntimeError as exc:
        return jsonify({"error": public_error(exc)}), 503


@codex_api.get("/runs/<task_id>")
def run_detail(task_id: str):
    return jsonify({"run": public_run(get_run(task_id, principal=current_principal()))})


@codex_api.post("/runs/<task_id>/cancel")
def cancel(task_id: str):
    return jsonify({"run": public_run(cancel_run(task_id, principal=current_principal()))})


@codex_api.post("/runs/<task_id>/install")
def install(task_id: str):
    principal = current_principal()
    if principal.operator:
        return _install_operator_strategy(task_id, principal=principal)
    return jsonify({"strategy": install_run(task_id, principal=principal)})


@exclusive_maintenance_task("codex_strategy_install")
def _install_operator_strategy(task_id: str, *, principal):
    return jsonify({"strategy": install_run(task_id, principal=principal)})


@codex_api.get("/strategies")
def saved_strategies():
    from web.strategies.artifact_store import list_user_strategies

    return jsonify({"strategies": list_user_strategies(current_principal())})


@codex_api.get("/strategies/<strategy_id>")
def saved_strategy(strategy_id):
    from web.strategies.artifact_store import load_strategy_revision, public_strategy

    return jsonify({"strategy": public_strategy(load_strategy_revision(current_principal(), strategy_id))})


@codex_api.post("/strategies/<strategy_id>/runs")
def replay_saved_strategy(strategy_id):
    from web.domains.codex.service import execute_run
    from web.domains.codex.sessions.saved_strategies import start_saved_strategy_run

    return jsonify(
        {
            "run": public_run(
                start_saved_strategy_run(strategy_id, principal=current_principal(), execute_run=execute_run)
            )
        }
    ), 202


@codex_api.post("/runs/<task_id>/continue")
def continue_session(task_id):
    from web.domains.codex.sessions.conversation_service import continue_conversation

    return jsonify(
        {
            "run": public_run(
                continue_conversation(task_id, request.get_json(silent=True), principal=current_principal())
            )
        }
    ), 202


@codex_api.post("/runs/<task_id>/message")
def steer_session(task_id):
    from web.domains.codex.sessions.conversation_service import steer_conversation

    return jsonify(steer_conversation(task_id, request.get_json(silent=True), principal=current_principal()))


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


@codex_api.delete("/runs/<task_id>")
def remove_run(task_id: str):
    return jsonify(delete_run(task_id, principal=current_principal()))


@codex_api.post("/runs/<task_id>/resume")
def resume(task_id: str):
    return jsonify(
        {"run": public_run(resume_run(task_id, principal=current_principal(), context_provider=generation_context))}
    ), 202


@codex_api.get("/runs/<task_id>/config")
def run_config(task_id: str):
    return jsonify({"config": config_for_run(task_id, principal=current_principal())})
