"""Server-owned strategy iteration on the shared Web task lease and real runner."""

from __future__ import annotations

import json
import os
import threading as threading
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path

from web.domains.codex.execution.sdk_process import CodexBridge
from web.domains.codex.execution.sdk_process import account_operation as account_operation
from web.domains.codex.execution.worker_process import run_backtest_worker
from web.domains.codex.requests.contract import (
    fixed_candidate,
    installation_config,
    request_execution,
    validate_candidate,
)
from web.domains.codex.requests.contract import normalize_request as normalize_request
from web.domains.codex.requests.identity import OPERATOR, CodexPrincipal
from web.domains.codex.requests.result_projection import public_error, summary_feedback
from web.domains.codex.sessions import run_state as runs
from web.domains.codex.sessions.run_state import Cancelled
from web.domains.codex.sessions.run_state import CodexRequestError as CodexRequestError
from web.domains.codex.sessions.run_state import cancel_run as cancel_run
from web.domains.codex.sessions.run_state import delete_run as delete_run
from web.domains.codex.sessions.run_state import get_run as get_run
from web.domains.codex.sessions.run_state import list_runs as list_runs
from web.strategies.execution_plan import CodexWorkerSettings, StrategyExecutionPlan
from web.tasks.backtest_queue import WebWorkerSettings, available_memory_bytes
from web.tasks.memory_admission import wait_for_worker_memory
from web.tasks.progress import TaskOwnershipError


def _backtest(source_path: Path, output: Path, request: dict, lease, settings: CodexWorkerSettings) -> dict:
    return run_backtest_worker(
        source_path, output, request, lease, settings, checkpoint=partial(runs.checkpoint, lease)
    )


def _execution_settings(lease, request, replay_candidate, *, engine_catalog=None):
    execution = request_execution(request, engine_catalog=engine_catalog)
    fixed = execution.uses_config_weights
    configured = fixed or replay_candidate is not None
    settings = WebWorkerSettings.from_environment()
    plan = StrategyExecutionPlan(execution, runs.get_run(lease.task_id).get("execution_backend") == "isolated_preview")
    settings = CodexWorkerSettings.bind(settings, plan)
    available = available_memory_bytes()
    sandbox_budget = plan.sandbox_memory_bytes(settings.memory_bytes)
    required = (1 if configured else 2) * settings.memory_bytes + sandbox_budget + settings.parent_reserve_bytes
    lease.update_metadata(memory_admission={"available_bytes": available, "required_bytes": required})
    if available is None or available < required:
        raise MemoryError("可用内存不足以预留策略回测 worker 与父进程")
    return settings, fixed, configured


def _execute_candidate_once(
    lease, request, candidate, *, settings, backtest, before_backtest: Callable[[], None] | None = None
) -> str:
    """Evaluate a fixed configuration or saved candidate exactly once."""
    source_path, run_root = runs.paths(lease.task_id)
    run_root.mkdir(parents=True, exist_ok=True)
    runs.checkpoint(lease)
    source, description = validate_candidate(candidate, request)
    source_path.parent.mkdir(parents=True, exist_ok=True)
    source_path.write_text(source, encoding="utf-8", newline="\n")
    lease.update_metadata(status="backtesting", iteration=1)
    if before_backtest is not None:
        before_backtest()
    lease.set_current("正在执行真实回测")
    summary = backtest(source_path, run_root / "iteration_01", request, lease, settings)
    runs.checkpoint(lease)
    feedback = summary_feedback(summary, request)
    debug_passed = request.get("run_mode") == "single" and feedback["valid"]
    lease.append_result({"iteration": 1, "validated": debug_passed, **feedback})
    (run_root / "candidate.py").write_text(source, encoding="utf-8", newline="\n")
    (run_root / "strategy_description.json").write_text(
        json.dumps(description, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (run_root / "config.ini").write_text(installation_config(request), encoding="utf-8")
    lease.update_metadata(source_hash=description["source"]["sha256"])
    return "validated" if debug_passed else "qualified" if feedback["qualified"] else "unmet"


def execute_run(
    lease, request: dict, *, bridge_factory=None, backtest=None, replay_candidate=None, context_provider=None
) -> None:
    """Own the lifecycle for native research and deterministic candidate replay."""
    backtest = backtest or _backtest
    backend = runs.get_run(lease.task_id).get("execution_backend")
    if backend == "trusted_project" or (backend is None and os.environ.get("WEB_CODEX_EXECUTION_MODE") == "project"):
        from web.domains.codex.execution.project_runtime import execute_project

        return execute_project(
            lease,
            request,
            execute_candidate_once=_execute_candidate_once,
            wait_for_memory=_wait_for_memory,
            bridge_factory=bridge_factory,
            backtest=backtest,
            context_provider=context_provider,
        )
    bridge_factory = bridge_factory or CodexBridge
    from web.domains.codex.execution.research_runtime import ResearchCompleted, ResearchSession

    bridge, session = None, None
    terminal, error = "unmet", ""
    try:
        settings, _fixed, configured = _execution_settings(lease, request, replay_candidate)
        if configured:
            candidate = replay_candidate if replay_candidate is not None else fixed_candidate(request)
            terminal = _execute_candidate_once(lease, request, candidate, settings=settings, backtest=backtest)
        else:
            bridge = bridge_factory(native_tools=True)
            session = ResearchSession(lease, request, bridge, backtest=backtest, settings=settings)
            session.seed_candidate()
            lease.update_metadata(status="generating", research_mode="native_tools")
            terminal = session.run()
    except ResearchCompleted as exc:
        terminal = str(exc)
    except Cancelled as exc:
        terminal, error = "cancelled", str(exc)
    except TaskOwnershipError:
        return
    except Exception as exc:
        terminal, error = "failed", public_error(exc)
    finally:
        # A bridge failure must not prevent worker jobs from being drained.
        for resource, is_bridge in ((bridge, True), (session.tools if session is not None else None, False)):
            if resource is not None:
                try:
                    resource.close() if is_bridge else resource.stop()
                except Exception as exc:
                    terminal, error = "failed", public_error(exc)
    final_status = runs.finalize(lease, terminal, error=error)
    if final_status == "qualified" and request.get("run_mode") == "curve" and session is not None:
        from web.domains.codex.sessions.saved_strategies import save_completed_run

        save_completed_run(lease.task_id, session.tools.principal)


def start_run(
    data: object,
    *,
    principal: CodexPrincipal = OPERATOR,
    resume_from: str | None = None,
    conversation_id: str | None = None,
    on_start=None,
    context_provider=None,
) -> dict:
    from web.domains.codex.requests.task_submission import start_run as submit

    return submit(
        data,
        principal=principal,
        resume_from=resume_from,
        execute_run=execute_run,
        account_operation=account_operation,
        conversation_id=conversation_id,
        on_start=on_start,
        context_provider=context_provider,
    )


def source_for_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> str:
    runs.get_run(task_id, principal=principal)
    _, run_root = runs.paths(task_id)
    path = run_root / "candidate.py"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def config_for_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> str:
    return installation_config(runs.get_run(task_id, principal=principal)["request"])


def install_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> dict:
    task = runs.get_run(task_id, principal=principal)
    backend = task.get("execution_backend")
    if backend == "trusted_project" or (backend is None and os.environ.get("WEB_CODEX_EXECUTION_MODE") == "project"):
        from web.domains.codex.execution.project_runtime import install_project

        return install_project(task_id, principal=principal)
    from web.domains.codex.sessions.saved_strategies import save_run_artifact

    return save_run_artifact(task_id, principal=principal)


def _wait_for_memory(
    lease,
    required_bytes: int,
    settings: WebWorkerSettings,
    activity=None,
    *,
    checkpoint=None,
    wait_until_available=False,
) -> None:
    wait_for_worker_memory(
        lease,
        required_bytes,
        activity,
        resource_wait_sec=settings.resource_wait_sec,
        checkpoint=checkpoint or partial(runs.checkpoint, lease),
        wait_until_available=wait_until_available,
        measure_available=available_memory_bytes,
    )


def resume_run(task_id: str, *, principal: CodexPrincipal = OPERATOR, context_provider=None) -> dict:
    saved = runs.get_run(task_id, principal=principal)
    if not principal.operator:
        raise CodexRequestError("当前账号暂不能恢复项目任务", 403)
    if saved.get("running") or saved.get("status") not in {"failed", "cancelled"}:
        raise CodexRequestError("只有中断或失败的项目研究任务可以恢复", 409)
    if saved.get("execution_mode") != "project_agent" or not saved.get("thread_id"):
        raise CodexRequestError("此任务没有可恢复的项目会话，请创建新任务", 409)
    if saved.get("valid_iterations", 0) >= saved["request"]["iterations"]:
        raise CodexRequestError("有效回测预算已用完，请创建新任务", 409)
    if saved.get("repair_count", 0) >= saved.get("max_repairs", 8):
        raise CodexRequestError("工程修复预算已用完，请创建新任务", 409)
    _, run_root = runs.paths(task_id)
    if not (run_root / "workspace/.codex-task/task.json").is_file():
        raise CodexRequestError("任务工作区不存在，无法恢复", 409)
    lease = runs.run_state(task_id).start_task(total=saved["request"]["iterations"], task_id=task_id)
    if lease is None:
        raise CodexRequestError("正在生成策略、回测或维护，请等待当前任务完成", 409)
    try:
        # Deletion may win after the saved snapshot but before lease admission.
        # Re-check while this new running lease prevents a concurrent deletion.
        runs.get_run(task_id)
        # Preserve files, session and all counters; explicit resume grants a new
        # time window, not extra strategy/repair attempts.
        lease.update_metadata(
            **{
                **saved,
                "running": True,
                "execution_backend": "trusted_project",
                "failed": False,
                "cancelled": False,
                "error": "",
                "cancellation_requested": False,
                "status": "starting",
                "start_time": time.time(),
                "finished_at": None,
                "elapsed_sec": 0,
                "agent_elapsed_sec": 0,
                "resume_feedback": {
                    "previous_status": saved.get("status"),
                    "error": saved.get("error", ""),
                    "agent_memory_usage": saved.get("agent_memory_usage", {}),
                },
            }
        )
        threading.Thread(
            target=execute_run,
            args=(lease, saved["request"]),
            kwargs={"context_provider": context_provider},
            daemon=True,
            name=task_id,
        ).start()
    except Exception as exc:
        runs.finish(lease, "failed", error=str(exc))
        raise
    return runs.get_run(task_id)
