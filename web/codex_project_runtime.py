"""Explicit trusted-server project sessions using the shared production contracts."""

from __future__ import annotations

import hashlib
import json

from web.backtest_queue import WebWorkerSettings
from web.codex_activity import RunActivity
from web.codex_contract import (
    fixed_candidate,
    installation_config,
    qualified,
    request_execution,
    valid_backtest,
    validate_candidate,
)
from web.codex_runtime_port import Cancelled, CodexRequestError
from web.strategy_execution_plan import CodexWorkerSettings, StrategyExecutionPlan
from web.task_coordinator import TaskOwnershipError


def execute_project(lease, request: dict, *, runtime, bridge_factory=None, backtest, context_provider=None) -> None:
    from web.codex_agent_session import AgentSession
    from web.codex_project_process import CodexBridge

    bridge_factory = bridge_factory or CodexBridge

    terminal, error = "unmet", ""
    activity = RunActivity(lease)
    try:
        execution = request_execution(request)
        if execution.uses_config_weights:
            settings = CodexWorkerSettings.bind(
                WebWorkerSettings.from_environment(), StrategyExecutionPlan(execution, isolated=False)
            )
            source_path, run_root = runtime.paths(lease.task_id)
            run_root.mkdir(parents=True, exist_ok=True)
            source, description = validate_candidate(fixed_candidate(request), request)
            runtime.checkpoint(lease)
            source_path.parent.mkdir(parents=True, exist_ok=True)
            source_path.write_text(source, encoding="utf-8", newline="\n")
            lease.update_metadata(status="backtesting", iteration=1)
            runtime.wait_for_memory(lease, settings.memory_bytes + settings.parent_reserve_bytes, settings, activity)
            summary = backtest(source_path, run_root / "iteration_01", request, lease, settings)
            runtime.checkpoint(lease)
            valid, passed = valid_backtest(summary, request), qualified(summary, request)
            lease.append_result(
                {
                    "iteration": 1,
                    "valid": valid,
                    "qualified": passed,
                    "metrics": summary.get("metrics", {}),
                    "error": summary.get("reason", ""),
                    "objective": summary.get("objective", {}),
                }
            )
            (run_root / "candidate.py").write_text(source, encoding="utf-8", newline="\n")
            (run_root / "strategy_description.json").write_text(
                json.dumps(description, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            (run_root / "config.ini").write_text(installation_config(request), encoding="utf-8")
            lease.update_metadata(source_hash=description["source"]["sha256"])
            terminal = "qualified" if passed else "unmet"
        else:
            session = AgentSession(
                lease, request, runtime=runtime, backtest=backtest, context_provider=context_provider
            )
            activity = session.activity
            terminal, error = session.run(bridge_factory)
    except Cancelled as exc:
        terminal, error = "cancelled", str(exc)
    except TaskOwnershipError:
        return
    except Exception as exc:
        terminal, error = "failed", str(exc)[:2000]
    try:
        runtime.checkpoint(lease)
    except Cancelled as exc:
        terminal, error = "cancelled", str(exc)
    except TaskOwnershipError:
        return
    activity.add(
        "finished",
        error
        or {"qualified": "任务完成，目标达成", "validated": "任务完成，单股验证通过"}.get(
            terminal, "研究结束，未达目标"
        ),
    )
    runtime.finish(lease, terminal, error=error)


def install_project(task_id: str, *, principal, runtime) -> dict:
    from web.strategy_admin_service import install_generated_strategy

    if not principal.operator:
        raise CodexRequestError("仅服务器授权身份可安装项目策略", 403)

    task = runtime.get_run(task_id, principal=principal)
    if task.get("running") or task.get("status") != "qualified":
        raise CodexRequestError("只有真实回测达标的已完成任务才能安装", 409)
    if task["request"].get("run_mode", "curve") != "curve":
        raise CodexRequestError("策略目录仅安装组合净值模式，不支持交易评估与单股调试", 409)
    _, run_root = runtime.paths(task_id)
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
    runtime.state(task_id).update_metadata(installed_strategy=result["name"])
    return result
