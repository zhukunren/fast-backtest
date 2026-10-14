"""Authenticated Codex account and bounded strategy-production endpoints."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from web.codex_contract import authoring_capabilities
from web.codex_identity import authorize_codex_request, current_principal
from web.codex_result_projection import public_error, public_run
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
from web.strategy_artifact_store import ArtifactUnavailable
from web.task_gate import exclusive_maintenance_task

codex_api = Blueprint("codex_api", __name__, url_prefix="/api/codex")


@codex_api.before_request
def authorize():
    error = authorize_codex_request()
    if error is not None or request.method == "OPTIONS":
        return error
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
        return jsonify({"available": True, "operator": current_principal().operator, **account_operation("status")})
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
    from web.request_security import _is_loopback_request, _is_loopback_request_host

    if not current_principal().operator or not _is_loopback_request() or not _is_loopback_request_host():
        return jsonify({"error": "请在服务器本机打开面板完成 Codex 账号登录"}), 403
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
        return jsonify(
            {"run": public_run(start_run(request.get_json(silent=True), principal=current_principal()))}
        ), 202
    except RuntimeError as exc:
        return jsonify({"error": public_error(exc)}), 503


@codex_api.get("/runs/<task_id>")
def run_detail(task_id: str):
    return jsonify({"run": public_run(get_run(task_id, principal=current_principal()))})


@codex_api.post("/runs/<task_id>/cancel")
def cancel(task_id: str):
    return jsonify({"run": public_run(cancel_run(task_id, principal=current_principal()))})


@codex_api.get("/runs/<task_id>/source")
def source(task_id: str):
    principal = current_principal()
    return jsonify(
        {"source": source_for_run(task_id, principal=principal), "config": config_for_run(task_id, principal=principal)}
    )


@codex_api.post("/runs/<task_id>/install")
@exclusive_maintenance_task("codex_strategy_install")
def install(task_id: str):
    return jsonify({"strategy": install_run(task_id, principal=current_principal())})


@codex_api.get("/strategies")
def saved_strategies():
    from web.strategy_artifact_store import list_user_strategies

    return jsonify({"strategies": list_user_strategies(current_principal())})


@codex_api.get("/strategies/<strategy_id>")
def saved_strategy(strategy_id):
    from web.strategy_artifact_store import load_strategy_revision, public_strategy

    return jsonify({"strategy": public_strategy(load_strategy_revision(current_principal(), strategy_id))})


@codex_api.get("/strategies/<strategy_id>/source")
def saved_source(strategy_id):
    from web.strategy_artifact_store import load_strategy_revision

    record = load_strategy_revision(current_principal(), strategy_id)
    return jsonify({"source": record["source"], "revision": record["revision"]})


@codex_api.post("/strategies/<strategy_id>/runs")
def replay_saved_strategy(strategy_id):
    from web.codex_saved_strategies import start_saved_strategy_run
    from web.codex_service import runtime_port

    return jsonify(
        {
            "run": public_run(
                start_saved_strategy_run(strategy_id, principal=current_principal(), runtime=runtime_port())
            )
        }
    ), 202


@codex_api.post("/runs/<task_id>/continue")
def continue_session(task_id):
    from web.codex_conversation_service import continue_conversation

    return jsonify(
        {
            "run": public_run(
                continue_conversation(task_id, request.get_json(silent=True), principal=current_principal())
            )
        }
    ), 202


@codex_api.post("/runs/<task_id>/message")
def steer_session(task_id):
    from web.codex_conversation_service import steer_conversation

    return jsonify(steer_conversation(task_id, request.get_json(silent=True), principal=current_principal()))
