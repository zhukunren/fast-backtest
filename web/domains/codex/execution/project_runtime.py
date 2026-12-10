"""Explicit trusted-server project sessions using the shared production contracts."""

from __future__ import annotations

import hashlib
from functools import partial

from web.domains.codex.requests.contract import fixed_candidate, installation_config, request_execution
from web.domains.codex.sessions import run_state as runs
from web.domains.codex.sessions.activity import RunActivity
from web.domains.codex.sessions.run_state import Cancelled, CodexRequestError
from web.strategies.execution_plan import CodexWorkerSettings, StrategyExecutionPlan
from web.tasks.backtest_queue import WebWorkerSettings
from web.tasks.progress import TaskOwnershipError


def execute_project(
    lease,
    request: dict,
    *,
    bridge_factory=None,
    backtest,
    execute_candidate_once,
    wait_for_memory,
    context_provider=None,
) -> None:
    from web.domains.codex.execution.project_process import CodexBridge
    from web.domains.codex.sessions.agent_session import AgentSession

    bridge_factory = bridge_factory or CodexBridge

    terminal, error = "unmet", ""
    activity = RunActivity(lease)
    try:
        execution = request_execution(request)
        if execution.uses_config_weights:
            settings = CodexWorkerSettings.bind(
                WebWorkerSettings.from_environment(), StrategyExecutionPlan(execution, isolated=False)
            )
            terminal = execute_candidate_once(
                lease,
                request,
                fixed_candidate(request),
                settings=settings,
                backtest=backtest,
                before_backtest=partial(
                    wait_for_memory, lease, settings.memory_bytes + settings.parent_reserve_bytes, settings, activity
                ),
            )
        else:
            session = AgentSession(
                lease, request, backtest=backtest, wait_for_memory=wait_for_memory, context_provider=context_provider
            )
            activity = session.activity
            terminal, error = session.run(bridge_factory)
    except Cancelled as exc:
        terminal, error = "cancelled", str(exc)
    except TaskOwnershipError:
        return
    except Exception as exc:
        terminal, error = "failed", str(exc)[:2000]
    runs.finalize(lease, terminal, error=error, activity=activity)


def install_project(task_id: str, *, principal) -> dict:
    from web.strategies.admin_service import install_generated_strategy

    if not principal.operator:
        raise CodexRequestError("仅服务器授权身份可安装项目策略", 403)

    task = runs.get_run(task_id, principal=principal)
    if task.get("running") or task.get("status") != "qualified":
        raise CodexRequestError("只有真实回测达标的已完成任务才能安装", 409)
    if task["request"].get("run_mode", "curve") != "curve":
        raise CodexRequestError("策略目录仅安装组合净值模式，不支持交易评估与单股调试", 409)
    _, run_root = runs.paths(task_id)
    source = (run_root / "candidate.py").read_bytes()
    if hashlib.sha256(source).hexdigest() != task.get("source_hash"):
        raise CodexRequestError("策略源码在回测后发生变化，请重新生成", 409)
    request = task["request"]
    config = installation_config(request)
    result = install_generated_strategy(
        "codex_" + task_id.removeprefix("codex-"),
        source,
        config,
        (run_root / "strategy_description.json").read_text(encoding="utf-8"),
    )
    runs.run_state(task_id).update_terminal_metadata(task_id=task_id, installed_strategy=result["name"])
    return result
