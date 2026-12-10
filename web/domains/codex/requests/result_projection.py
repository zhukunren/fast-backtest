"""Allowlisted author/user views of private strategy-production diagnostics."""

from __future__ import annotations

import math
import re

from core.iteration_diagnostics import normalize_iteration_metrics, project_iteration_diagnostics
from web.domains.codex.requests.contract import request_execution
from web.domains.codex.sessions.run_state import pending_strategy_save

_STATUS = frozenset(
    {"completed", "failed", "no_signal", "static_check_failed", "precheck_failed", "promotion_check_failed"}
)
_CHECK_STATUS = frozenset({"pass", "warn", "fail", "not_run"})
_TARGETS = {
    "min_return": ("cum_return", False),
    "max_drawdown": ("max_drawdown", True),
    "min_win_rate": ("actual_segment_win_rate", False),
}
_RUN_FIELDS = frozenset(
    {
        "task_id",
        "status",
        "running",
        "iteration",
        "total",
        "current",
        "error",
        "results",
        "elapsed_sec",
        "installed_strategy",
        "saved_strategy",
        "saved_revision",
        "save_status",
        "request",
    }
)
_REQUEST_FIELDS = frozenset(
    {
        "requirement",
        "model",
        "start_date",
        "end_date",
        "iterations",
        "portfolio_num_j",
        "portfolio_num_i",
        "min_return",
        "max_drawdown",
        "min_win_rate",
        "portfolio_engine",
        "run_mode",
        "single_stock_code",
        "panel_debug_stock",
        "target_weights",
        "rebalance_frequency",
        "target_exposure",
        "max_positions",
    }
)


def _conversation_actions(payload, request):
    from web.domains.codex.execution.sdk_config import NATIVE_TOOLS_VERSION

    conversation = (
        payload.get("public_contract_version") == "web-strategy-authoring-v1"
        and not request_execution(request).uses_config_weights
    )
    return {
        "can_continue": bool(
            conversation
            and payload.get("thread_id")
            and payload.get("native_tools_version") == NATIVE_TOOLS_VERSION
            and not payload.get("running")
            and not pending_strategy_save(payload, request)
        ),
        "can_steer": bool(
            conversation
            and payload.get("running")
            and payload.get("status") == "generating"
            and not payload.get("tool_qualified")
            and not payload.get("tool_validated")
            and not payload.get("cancellation_requested")
        ),
    }


def public_run(payload: dict) -> dict:
    """Do not disclose process leases, SDK thread IDs or other internal metadata."""
    projected = {key: value for key, value in payload.items() if key in _RUN_FIELDS}
    # Older persisted runs predate the disclosure boundary. Never forward their
    # stored exception strings or arbitrary nested summary data.
    projected["error"] = "任务未完成，请查看回测诊断或联系服务管理员。" if payload.get("error") else ""
    raw_request = payload.get("request")
    request = raw_request if isinstance(raw_request, dict) else {}
    request = {key: value for key, value in request.items() if key in _REQUEST_FIELDS}
    projected["request"] = request
    projected.update(_conversation_actions(payload, request))
    projected.update(_server_progress(payload))
    results = []
    for result in payload.get("results", []) if isinstance(payload.get("results"), list) else []:
        if not isinstance(result, dict):
            continue
        feedback = summary_feedback(
            result, request, valid=result.get("valid") is True, qualified=result.get("qualified") is True
        )
        feedback["iteration"] = result.get("iteration") if type(result.get("iteration")) is int else 0
        feedback["validated"] = result.get("validated") is True
        feedback.update(_server_result_progress(result))
        results.append(feedback)
    projected["results"] = results
    projected["current"] = {
        "starting": "正在准备策略任务",
        "generating": "Codex 正在生成策略",
        "backtesting": "正在执行真实回测",
        "experimenting": "正在执行隔离实验",
        "waiting_memory": "等待可用内存",
        "cancelling": "正在取消任务",
    }.get(str(payload.get("status")), "")
    if payload.get("error"):
        projected["error"] = _known_failure(payload["error"]) or projected["error"]
    return projected


def public_error(exc: BaseException) -> str:
    """Never put an exception's arbitrary string into agent or browser output."""
    if isinstance(exc, MemoryError):
        return "资源不足，任务已停止；请稍后重试。"
    if isinstance(exc, TimeoutError):
        return "任务超时，已停止执行。"
    if isinstance(exc, (ValueError, TypeError, SyntaxError)):
        return "候选未通过格式、依赖或固定条件校验；请依据公开合同修复。"
    return "策略生产暂时不可用；请联系服务管理员查看任务诊断。"


def candidate_feedback(exc: BaseException) -> dict:
    result = {"valid": False, "error": public_error(exc), "failure_stage": "candidate_validation"}
    cause = exc
    for _ in range(3):
        if isinstance(cause, SyntaxError):
            result["diagnostic"] = {"code": "candidate_syntax_error", "line": cause.lineno, "column": cause.offset}
            break
        if cause.__cause__ is None:
            break
        cause = cause.__cause__
    return result


def summary_feedback(summary: dict, request: dict, *, valid: bool = False, qualified: bool = False) -> dict:
    """Assess worker evidence and project feedback. Legacy records supply their stored flags."""
    from app.authoring_inputs import project_input_inventory
    from strategies.authoring.run_validity import public_validity

    assessment = summary
    if "ok" in summary:
        from web.domains.codex.requests.contract import run_assessment

        assessment = run_assessment(summary, request)
        valid, qualified = assessment["run_valid"], assessment["qualified"]
    metrics = normalize_iteration_metrics(summary.get("metrics"))
    unmet = []
    for key, (metric, maximum) in _TARGETS.items():
        threshold = request.get(key)
        actual = metrics.get(metric)
        if threshold is not None and (actual is None or (actual > threshold if maximum else actual < threshold)):
            unmet.append(key)
    audit = summary.get("audit")
    audit_status = audit.get("status") if isinstance(audit, dict) else None
    reason = str(summary.get("reason", "")).casefold()
    if valid:
        error, stage = "", "completed"
    elif "causal" in reason or "future" in reason:
        error, stage = "因果性校验失败；请去除未来数据依赖。", "causality"
    else:
        error, stage = "策略回测未通过合同或运行校验，请检查公开接口和固定条件。", "strategy_validation"
    status = summary.get("status")
    return {
        **public_validity(assessment, valid=valid, qualified=qualified),
        "valid": bool(valid),
        "qualified": bool(qualified),
        "metrics": metrics,
        "diagnostics_summary": project_iteration_diagnostics(summary.get("diagnostics_summary")),
        "data_inventory": project_input_inventory(summary.get("data_inventory")),
        "panel_debug": project_panel_debug(summary.get("panel_debug")),
        "performance_analysis_allowed": bool(valid),
        "objective": {"passed": bool(qualified), "unmet": unmet},
        "status": status if status in _STATUS else "failed",
        "audit": {"status": audit_status if audit_status in _CHECK_STATUS else "not_run"},
        "error": error,
        "failure_stage": stage,
    }


def project_panel_debug(value: object) -> dict:
    """Bound the table and omit all private filesystem paths on every projection."""
    if not isinstance(value, dict) or value.get("status") not in {"available", "not_in_panel", "unavailable"}:
        return {}
    if not isinstance(value.get("stock_code"), str) or not re.fullmatch(r"\d{6}\.(SH|SZ)", value["stock_code"]):
        return {}
    columns = list(
        dict.fromkeys(
            name
            for name in value.get("columns", [])
            if isinstance(name, str) and 0 < len(name) <= 120 and not name.startswith("__")
        )
    )[:80]
    rows = []
    incoming = value.get("rows", [])
    for row in incoming[-200:] if isinstance(incoming, list) else ():
        if not isinstance(row, dict):
            continue
        clean: dict[str, int | float | bool | str | None] = {}
        for name in columns:
            item = row.get(name)
            if item is None or isinstance(item, bool):
                clean[name] = item
            elif isinstance(item, (int, float)):
                clean[name] = item if math.isfinite(item) else None
            elif isinstance(item, str):
                clean[name] = item[:120]
            else:
                clean[name] = None
        rows.append(clean)
    counts = {
        key: value.get(key) if type(value.get(key)) is int and value[key] >= 0 else None
        for key in ("row_count", "column_count")
    }
    return {
        "status": value["status"],
        "stock_code": str(value.get("stock_code", ""))[:16],
        "scope": "full_panel_then_stock_projection",
        **counts,
        "columns": columns,
        "rows": rows,
        "preview_truncated": value.get("preview_truncated") is True,
    }


def _known_failure(value):
    message = str(value).casefold()
    if any(
        code in message
        for code in ("model_not_found", "unsupported_model", "model is not supported", "model is not available")
    ):
        return "当前账号不支持所选模型，请更换模型后重试。"
    if "超出内存限制" in message or "memory limit" in message:
        return "会话或回测超出内存限制；恢复后将携带实测反馈优化数据加载。"
    return ""


def _resource_usage(value):
    return {
        key: value[key]
        for key in ("peak_rss_bytes", "limit_bytes")
        if isinstance(value, dict) and type(value.get(key)) is int and value[key] >= 0
    }


def _server_result_progress(result):
    projected = {"resource_usage": _resource_usage(result.get("resource_usage"))}
    for key in ("valid_iteration", "previous_failure_iteration"):
        if type(result.get(key)) is int and result[key] >= 0:
            projected[key] = result[key]
    if result.get("failure_code") in {"backtest_memory_limit", "duplicate_candidate", "agent_memory_limit"}:
        projected["failure_code"] = result["failure_code"]
    if type(result.get("retry_skipped")) is bool:
        projected["retry_skipped"] = result["retry_skipped"]
    if result.get("stage") in {"memory_repair", "backtest", "validation", "completed", "duplicate"}:
        projected["stage"] = result["stage"]
    return projected


def _server_progress(payload):
    projected = {}
    for key in ("start_time", "finished_at", "valid_iterations", "repair_count", "max_repairs"):
        value = payload.get(key)
        if type(value) in (int, float) and math.isfinite(value) and value >= 0:
            projected[key] = value
    project = payload.get("execution_mode") == "project_agent" or payload.get("execution_backend") == "trusted_project"
    projected["valid_backtests_only"] = project
    if project:
        projected["execution_mode"] = "project_agent"
    projected["can_resume"] = bool(
        project
        and payload.get("thread_id")
        and not payload.get("running")
        and payload.get("status") in {"failed", "cancelled"}
        and payload.get("valid_iterations", 0) < payload.get("request", {}).get("iterations", 0)
        and payload.get("repair_count", 0) < payload.get("max_repairs", 8)
    )
    runtime = payload.get("runtime")
    if isinstance(runtime, dict):
        projected["runtime"] = {
            key: value
            for key, value in runtime.items()
            if key in {"version", "model", "model_provider", "reasoning_effort"}
            and isinstance(value, str)
            and re.fullmatch(r"[a-zA-Z0-9_. -]{1,100}", value)
        }
    labels = {
        "waiting": "等待可用资源",
        "output": "正在生成策略与说明",
        "finished": "本轮研究已结束",
        "summary": "正在分析策略",
        "message": "正在研究策略",
        "stage": "正在执行研究步骤",
        "tool": "正在执行诊断",
        "reply": "正在整理研究反馈",
    }
    activities = []
    for item in payload.get("activities", [])[-64:] if isinstance(payload.get("activities"), list) else []:
        if not isinstance(item, dict) or item.get("kind") not in labels or type(item.get("id")) is not int:
            continue
        at = item.get("at", "")
        if not isinstance(at, str) or not re.fullmatch(r"[0-9T:.+Z-]{1,40}", at):
            continue
        activities.append(
            {
                "id": item["id"],
                "iteration": item.get("iteration", 0) if type(item.get("iteration", 0)) is int else 0,
                "kind": item["kind"],
                "text": labels[item["kind"]],
                "at": at,
            }
        )
    if activities:
        projected["activities"] = activities
        projected["activity_updated_at"] = activities[-1]["at"]
    return projected
