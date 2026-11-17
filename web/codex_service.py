"""Server-owned strategy iteration on the shared Web task lease and real runner."""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import threading as threading
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from core.local_artifact_paths import cache_root, temporary_workspace_dir
from web.backtest_queue import WebWorkerSettings, available_memory_bytes
from web.codex_contract import (
    execution_overrides,
    fixed_candidate,
    installation_config,
    qualified,
    request_execution,
    valid_backtest,
    validate_candidate,
)
from web.codex_contract import normalize_request as normalize_request
from web.codex_identity import OPERATOR, CodexPrincipal
from web.codex_result_projection import public_error, summary_feedback
from web.codex_runtime_port import Cancelled as Cancelled
from web.codex_runtime_port import CodexRequestError as CodexRequestError
from web.codex_runtime_port import CodexRuntimePort
from web.codex_sdk_process import ROOT, CodexBridge, worker_tree_rss
from web.codex_sdk_process import account_operation as account_operation
from web.library_worker_process import terminate_worker_tree
from web.memory_admission import memory_admission
from web.strategy_execution_plan import CodexWorkerSettings, StrategyExecutionPlan
from web.task_coordinator import TaskOwnershipError, create_web_progress_state

TERMINAL_STATUSES = frozenset({"qualified", "validated", "unmet", "failed", "cancelled"})
PREFIX = "codex-run:"
ID_PATTERN = re.compile(r"^codex-[0-9a-f]{32}$")


def runtime_port() -> CodexRuntimePort:
    return CodexRuntimePort(
        root=ROOT,
        wait_for_memory=_wait_for_memory,
        state=_state,
        get_run=get_run,
        paths=_paths,
        checkpoint=_checkpoint,
        finish=_finish,
        execution_settings=_execution_settings,
        backtest=_backtest,
        cleanup=_cleanup_isolated_container,
        execute_run=execute_run,
        account_operation=account_operation,
    )


def _state(task_id: str):
    if not ID_PATTERN.fullmatch(task_id):
        raise CodexRequestError("任务不存在", 404)
    return create_web_progress_state(state_key=PREFIX + task_id, current_key="current", include_error=True)


def _authorize_task(payload: dict, principal: CodexPrincipal) -> None:
    if not principal.operator and payload.get("owner_id") != principal.user_id:
        raise CodexRequestError("任务不存在", 404)


def get_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> dict:
    state = _state(task_id)
    with closing(state.task_store._connect()) as connection:
        if _run_is_deleted(connection, task_id):
            raise CodexRequestError("任务不存在", 404)
    payload = state.read()
    if payload is None:
        raise CodexRequestError("任务不存在", 404)
    _authorize_task(payload, principal)
    if payload.get("failed") and payload.get("running") is False:
        payload["status"] = "failed"
    if payload.get("running"):
        payload["elapsed_sec"] = round(time.time() - payload["start_time"], 1)
    return payload


def list_runs(*, principal: CodexPrincipal = OPERATOR) -> list[dict]:
    state = _state("codex-" + "0" * 32)
    with closing(state.task_store._connect()) as connection:
        _ensure_deleted_runs(connection)
        query = (
            "SELECT task_id FROM web_task_state WHERE state_key LIKE ? "
            "AND NOT EXISTS (SELECT 1 FROM codex_deleted_runs WHERE task_id = web_task_state.task_id)"
        )
        arguments = [PREFIX + "%"]
        if not principal.operator:
            query += " AND json_extract(payload_json, '$.owner_id') = ?"
            arguments.append(principal.user_id)
        task_ids = [
            row["task_id"]
            for row in connection.execute(query + " ORDER BY updated_at DESC, state_key LIMIT 30", arguments)
        ]
    runs = []
    for task_id in task_ids:
        try:
            runs.append(get_run(task_id, principal=principal))
        except CodexRequestError as exc:
            if exc.status_code != 404:
                raise
    return runs


def cancel_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> dict:
    state = _state(task_id)
    if not state.request_cancel(
        task_id=task_id, authorize=lambda payload: _authorize_task(payload, principal), status="cancelling"
    ):
        raise CodexRequestError("任务不存在", 404)
    return get_run(task_id, principal=principal)


def _paths(task_id: str) -> tuple[Path, Path]:
    _state(task_id)
    slug = "web_" + task_id.removeprefix("codex-")
    root = temporary_workspace_dir("codex-candidates", task_id)
    artifacts = cache_root() / "codex-artifacts" / task_id
    if root.is_relative_to(ROOT) or artifacts.is_relative_to(ROOT):
        raise CodexRequestError("Codex 候选与产物目录必须位于项目目录外", 503)
    # Legacy evidence remains readable; every newly created task uses the
    # independent artifact namespace. No old SDK conversation is resumed.
    task = get_run(task_id)
    if task.get("artifact_storage_version") != 2:
        artifacts = ROOT / "output/codex_web_runs" / task_id
    return root / (slug + ".py"), artifacts


def _checkpoint(lease) -> None:
    lease.checkpoint()
    task = get_run(lease.task_id)
    if task.get("cancellation_requested"):
        raise Cancelled("用户取消了策略生成")
    if task.get("strategy_id"):
        from web.strategy_artifact_store import current_revision

        if current_revision(CodexPrincipal(task["owner_id"]), task["strategy_id"]) != task.get("strategy_revision"):
            raise Cancelled("策略版本已变化，本轮结果不再发布。")


def _finish(lease, status: str, **values) -> None:
    def terminate(payload: dict) -> None:
        final_status = "cancelled" if payload.get("cancellation_requested") else status
        payload.update(
            values,
            running=False,
            status=final_status,
            failed=final_status == "failed",
            cancelled=final_status == "cancelled",
            current="",
            finished_at=time.time(),
        )
        if final_status == "cancelled":
            payload["error"] = (
                "用户取消了策略生成" if payload.get("cancellation_requested") else values.get("error", "任务已停止")
            )
        payload["elapsed_sec"] = round(time.time() - payload["start_time"], 1)

    # Decide cancellation and terminal state under the same owner transaction.
    lease.mutate(terminate)
    lease.stop_heartbeat()


def _backtest(source_path: Path, output: Path, request: dict, lease, settings: WebWorkerSettings) -> dict:
    if not isinstance(settings, CodexWorkerSettings):
        raise ValueError("backtest worker requires admitted execution settings")
    plan = settings.execution_plan
    plan.require_request(request)
    output.mkdir(parents=True, exist_ok=True)
    module = str(source_path)
    args = [
        "backtest",
        "--module",
        module,
        "--start-time",
        request["start_date"],
        "--end-time",
        request["end_date"],
        "--output-dir",
        str(output),
    ]
    if get_run(lease.task_id).get("execution_backend") != "isolated_preview":
        args.append("--allow-outside-generated")
    if request.get("panel_debug_stock"):
        args += ["--panel-debug-stock", request["panel_debug_stock"]]
    for key in ("min_return", "max_drawdown", "min_win_rate"):
        if request[key] is not None:
            args += ["--" + key.replace("_", "-"), str(request[key])]
    for key, value in execution_overrides(request, execution=plan.execution).items():
        args += ["--override", key + "=" + json.dumps(value, ensure_ascii=True)]
    selected_codes = (
        [request["single_stock_code"]]
        if request.get("run_mode") == "single"
        else sorted(request.get("target_weights", {}), key=str.casefold)
    )
    command = _worker_command(source_path, output, request, lease, settings, args, selected_codes)
    env = os.environ.copy()
    for key in (
        "KERNEL_THREADS",
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "NUMBA_NUM_THREADS",
    ):
        env[key] = "1"
    env["OUTER_WORKERS"] = "1"
    env["CODEX_BACKTEST_MEMORY_DIAGNOSTICS"] = "1"
    usage = {
        "scope": "backtest_process_tree_rss",
        "limit_bytes": settings.memory_bytes,
        "peak_rss_bytes": 0,
        "sample_interval_sec": 0.2,
        "last_stage": "worker_startup",
        "stage_peak_rss_bytes": {},
    }
    (output / "memory_stage.json").unlink(missing_ok=True)
    flags = (
        {
            "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        }
        if os.name == "nt"
        else {"start_new_session": True}
    )
    with (output / "backtest.log").open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "web.codex_backtest_worker"],
            cwd=ROOT,
            env=env,
            stdin=subprocess.PIPE,
            stdout=log,
            stderr=log,
            **flags,
        )
        try:
            process.stdin.write((json.dumps(command) + "\n").encode("utf-8"))
            process.stdin.flush()
            deadline = time.monotonic() + settings.timeout_sec
            while process.poll() is None:
                _checkpoint(lease)
                if time.monotonic() > deadline:
                    raise TimeoutError("本轮回测超时")
                rss = worker_tree_rss(process)
                if rss is None:
                    break
                try:
                    stage = json.loads((output / "memory_stage.json").read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    stage = {}
                if not isinstance(stage, dict):
                    stage = {}
                location = str(stage.get("stage", usage["last_stage"]))[:300]
                usage["last_stage"] = location
                peaks = usage["stage_peak_rss_bytes"]
                if location in peaks or len(peaks) < 64:
                    peaks[location] = max(peaks.get(location, 0), rss)
                if rss > usage["peak_rss_bytes"]:
                    usage["peak_rss_bytes"] = rss
                    usage["peak_stage"] = location
                    usage["available_bytes_at_peak"] = available_memory_bytes()
                if rss > settings.memory_bytes:
                    terminate_worker_tree(process)
                    summary = {
                        "ok": False,
                        "status": "resource_limit",
                        "failure_code": "backtest_memory_limit",
                        "failure_stage": location,
                        "reason": (
                            f"本轮回测超出内存限制：进程树 RSS 峰值 {usage['peak_rss_bytes'] / 1024**2:.1f} MiB，"
                            f"预算 {settings.memory_bytes / 1024**2:.0f} MiB；采样阶段 {location}。"
                            "请减少数据复制、重复排序和无用中间列，保持固定日期、股票池和金融规则后重试。"
                        ),
                        "resource_usage": usage,
                    }
                    (output / "summary.json").write_text(
                        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
                    )
                    return summary
                time.sleep(0.2)
            summary_path = output / "summary.json"
            if not summary_path.is_file():
                raise RuntimeError(f"回测未产生 summary.json，退出码 {process.returncode}")
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            if not isinstance(summary, dict):
                raise RuntimeError("回测 summary.json 无效")
            summary["resource_usage"] = usage
            summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
            return summary
        finally:
            terminate_worker_tree(process)
            process.stdin.close()
            (output / "memory_usage.json").write_text(json.dumps(usage, ensure_ascii=False, indent=2), encoding="utf-8")
            isolated = command.get("isolated")
            if isolated is not None:
                _cleanup_isolated_container(
                    [
                        isolated["container_name"],
                        *([isolated["decision_container_name"]] if "decision_container_name" in isolated else []),
                    ],
                    lease,
                )


def _cleanup_isolated_container(name: str | list[str], lease) -> None:
    from strategies.isolation.client import remove_owned_container

    # Docker's daemon owns the processes; terminating only the CLI is insufficient.
    names = [name] if isinstance(name, str) else name
    removals = [remove_owned_container("docker", value) for value in names]
    cleaned = all(removals)
    lease.update_metadata(
        isolation_cleanup_pending=not cleaned,
        active_sandbox_name=None if cleaned else names[0],
        active_sandbox_names=[] if cleaned else names,
    )
    if not cleaned:
        raise RuntimeError("sandbox_cleanup_unconfirmed")


def _worker_command(source_path, output, request, lease, settings, args, selected_codes) -> dict:
    command = {"args": args, "selected_stock_codes": selected_codes}
    if not isinstance(settings, CodexWorkerSettings):
        raise ValueError("worker creation requires admitted execution settings")
    plan = settings.execution_plan
    plan.require_request(request)
    execution = plan.execution
    command["execution_plan"] = plan.to_dict()
    if plan.isolated:
        if execution.uses_config_weights:
            command["fixed_configuration"] = {
                "source_path": str(source_path),
                "output": str(output),
                "request": request,
            }
            return command
        image = os.environ.get("WEB_CODEX_SANDBOX_IMAGE", "")
        from strategies.isolation.client import SandboxLimits, container_command

        # Validate the immutable image and limits before starting a worker.
        container_command(
            "docker", image, "jshs-strategy-" + "0" * 32, SandboxLimits(memory_bytes=settings.memory_bytes)
        )
        command["isolated"] = {
            "source_path": str(source_path),
            "output": str(output),
            "request": request,
            "image": image,
            "memory_bytes": settings.memory_bytes,
            "timeout_sec": min(settings.timeout_sec, 600),
            "container_name": "jshs-strategy-" + uuid4().hex,
        }
        names = [command["isolated"]["container_name"]]
        if "decision" in plan.session_roles:
            decision_name = "jshs-strategy-" + uuid4().hex
            command["isolated"]["decision_container_name"] = decision_name
            names.append(decision_name)
        lease.update_metadata(active_sandbox_name=names[0], active_sandbox_names=names, isolation_cleanup_pending=True)
    return command


def _execution_settings(lease, request, replay_candidate, *, engine_catalog=None):
    execution = request_execution(request, engine_catalog=engine_catalog)
    fixed = execution.uses_config_weights
    configured = fixed or replay_candidate is not None
    settings = WebWorkerSettings.from_environment()
    plan = StrategyExecutionPlan(execution, get_run(lease.task_id).get("execution_backend") == "isolated_preview")
    settings = CodexWorkerSettings.bind(settings, plan)
    available = available_memory_bytes()
    sandbox_budget = plan.sandbox_memory_bytes(settings.memory_bytes)
    required = (1 if configured else 2) * settings.memory_bytes + sandbox_budget + settings.parent_reserve_bytes
    lease.update_metadata(memory_admission={"available_bytes": available, "required_bytes": required})
    if available is None or available < required:
        raise MemoryError("可用内存不足以预留策略回测 worker 与父进程")
    return settings, fixed, configured


def _execute_candidate_once(lease, request, candidate, *, settings, backtest) -> str:
    """Evaluate a fixed configuration or saved candidate exactly once."""
    source_path, run_root = _paths(lease.task_id)
    run_root.mkdir(parents=True, exist_ok=True)
    _checkpoint(lease)
    source, description = validate_candidate(candidate, request)
    source_path.parent.mkdir(parents=True, exist_ok=True)
    source_path.write_text(source, encoding="utf-8", newline="\n")
    lease.update_metadata(status="backtesting", iteration=1)
    lease.set_current("正在执行真实回测")
    summary = backtest(source_path, run_root / "iteration_01", request, lease, settings)
    _checkpoint(lease)
    passed = qualified(summary, request)
    valid = valid_backtest(summary, request)
    debug_passed = request.get("run_mode") == "single" and valid
    lease.append_result(
        {"iteration": 1, "validated": debug_passed, **summary_feedback(summary, request, valid=valid, qualified=passed)}
    )
    (run_root / "candidate.py").write_text(source, encoding="utf-8", newline="\n")
    (run_root / "strategy_description.json").write_text(
        json.dumps(description, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (run_root / "config.ini").write_text(installation_config(request), encoding="utf-8")
    lease.update_metadata(source_hash=description["source"]["sha256"])
    return "validated" if debug_passed else "qualified" if passed else "unmet"


def execute_run(
    lease, request: dict, *, bridge_factory=None, backtest=None, replay_candidate=None, context_provider=None
) -> None:
    """Own the lifecycle for native research and deterministic candidate replay."""
    backend = get_run(lease.task_id).get("execution_backend")
    if backend == "trusted_project" or (backend is None and os.environ.get("WEB_CODEX_EXECUTION_MODE") == "project"):
        from web.codex_project_runtime import execute_project

        return execute_project(
            lease,
            request,
            runtime=runtime_port(),
            bridge_factory=bridge_factory,
            backtest=backtest or _backtest,
            context_provider=context_provider,
        )
    bridge_factory = bridge_factory or CodexBridge
    from web.codex_research_runtime import ResearchCompleted, ResearchSession

    runtime = replace(runtime_port(), backtest=backtest or _backtest)
    bridge, session = None, None
    terminal, error = "unmet", ""
    try:
        settings, _fixed, configured = _execution_settings(lease, request, replay_candidate)
        runtime = replace(runtime, worker_settings=settings)
        if configured:
            candidate = replay_candidate if replay_candidate is not None else fixed_candidate(request)
            terminal = _execute_candidate_once(lease, request, candidate, settings=settings, backtest=runtime.backtest)
        else:
            bridge = bridge_factory(native_tools=True)
            session = ResearchSession(lease, request, bridge, runtime)
            session.seed_candidate()
            lease.update_metadata(status="generating", research_mode="native_tools")
            terminal = session.run(settings)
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
        for resource in (bridge, session.tools if session is not None else None):
            if resource is not None:
                try:
                    resource.close() if resource is bridge else resource.stop()
                except Exception as exc:
                    terminal, error = "failed", public_error(exc)
    try:
        _checkpoint(lease)
    except Cancelled as exc:
        terminal, error = "cancelled", str(exc)
    except TaskOwnershipError:
        return
    try:
        _finish(lease, terminal, error=error)
    except TaskOwnershipError:
        # Ownership can change after the checkpoint but before the terminal transaction.
        return
    if terminal == "qualified" and request.get("run_mode") == "curve" and session is not None:
        from web.codex_saved_strategies import save_completed_run

        save_completed_run(lease.task_id, session.tools.principal, runtime)


def start_run(
    data: object,
    *,
    principal: CodexPrincipal = OPERATOR,
    resume_from: str | None = None,
    conversation_id: str | None = None,
    on_start=None,
    context_provider=None,
) -> dict:
    from web.codex_task_submission import start_run as submit

    return submit(
        data,
        principal=principal,
        resume_from=resume_from,
        runtime=runtime_port(),
        conversation_id=conversation_id,
        on_start=on_start,
        context_provider=context_provider,
    )


def source_for_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> str:
    get_run(task_id, principal=principal)
    _, run_root = _paths(task_id)
    path = run_root / "candidate.py"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def config_for_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> str:
    return installation_config(get_run(task_id, principal=principal)["request"])


def install_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> dict:
    task = get_run(task_id, principal=principal)
    backend = task.get("execution_backend")
    if backend == "trusted_project" or (backend is None and os.environ.get("WEB_CODEX_EXECUTION_MODE") == "project"):
        from web.codex_project_runtime import install_project

        return install_project(task_id, principal=principal, runtime=runtime_port())
    from web.codex_saved_strategies import save_run_artifact

    return save_run_artifact(task_id, principal=principal, runtime=runtime_port())


def _ensure_deleted_runs(connection) -> None:
    connection.execute(
        "CREATE TABLE IF NOT EXISTS codex_deleted_runs (task_id TEXT PRIMARY KEY, deleted_at REAL NOT NULL)"
    )


def _run_is_deleted(connection, task_id: str) -> bool:
    _ensure_deleted_runs(connection)
    return connection.execute("SELECT 1 FROM codex_deleted_runs WHERE task_id = ?", (task_id,)).fetchone() is not None


def _run_execution_may_be_active(task_id: str, owner_token: str, payload: dict) -> bool:
    if any(thread.name == task_id and thread.is_alive() for thread in threading.enumerate()):
        return True
    if payload.get("error") != "task owner lease expired":
        return False
    # A read can expire the lease before its worker reaches the next checkpoint.
    # Fail closed for an expired owner in another live process or on another host.
    parts = owner_token.split(":")
    if len(parts) != 3 or parts[0] != socket.gethostname() or not parts[1].isdigit():
        return True
    pid = int(parts[1])
    if pid == os.getpid():
        return False
    import psutil

    return psutil.pid_exists(pid)


def delete_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> dict:
    state = _state(task_id)
    with closing(state._store._connect()) as connection:
        _ensure_deleted_runs(connection)
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state._state_key,)).fetchone()
        if row is None or _run_is_deleted(connection, task_id):
            raise CodexRequestError("任务不存在", 404)
        payload = state._store._row_payload(row)
        _authorize_task(payload, principal)
        status = "failed" if payload.get("failed") else payload.get("status")
        if (
            payload.get("running")
            or payload.get("isolation_cleanup_pending")
            or status not in TERMINAL_STATUSES
            or _run_execution_may_be_active(task_id, row["owner_token"], payload)
        ):
            raise CodexRequestError("任务仍在运行或停止中，请先取消并等待停止后再删除", 409)
        # A separate tombstone survives late metadata writes and stale resume
        # attempts. Artifacts, installed strategies and cache tasks remain intact.
        connection.execute("INSERT INTO codex_deleted_runs VALUES (?, ?)", (task_id, time.time()))
        _unlink_deleted_run_from_conversations(connection, task_id)
        connection.commit()
    return {"deleted": True, "task_id": task_id}


def _unlink_deleted_run_from_conversations(connection, task_id: str) -> None:
    if (
        connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'codex_conversations'"
        ).fetchone()
        is None
    ):
        return
    for row in connection.execute("SELECT payload FROM codex_conversations ORDER BY id").fetchall():
        conversation = json.loads(row["payload"])
        if task_id not in conversation.get("run_ids", []):
            continue
        conversation["run_ids"] = [run_id for run_id in conversation["run_ids"] if run_id != task_id]
        conversation["messages"] = [
            item
            for item in conversation["messages"]
            if not (item.get("task_id") == task_id and item.get("role") == "run")
        ]
        for item in conversation["messages"]:
            if item.get("task_id") == task_id:
                item.pop("task_id")
        conversation["updated_at"] = time.time()
        connection.execute(
            "UPDATE codex_conversations SET payload = ?, updated_at = ? WHERE id = ?",
            (json.dumps(conversation, ensure_ascii=True), conversation["updated_at"], conversation["id"]),
        )


def _wait_for_memory(
    lease,
    required_bytes: int,
    settings: WebWorkerSettings,
    activity=None,
    *,
    checkpoint=None,
    wait_until_available: bool = False,
) -> None:
    deadline = time.monotonic() + settings.resource_wait_sec
    waiting = False
    while True:
        (checkpoint or (lambda: _checkpoint(lease)))()
        available = available_memory_bytes()
        admission = memory_admission(available)
        if admission.budget_bytes is not None and admission.budget_bytes >= required_bytes:
            return
        available_text = "未知" if available is None else f"{available // 1024**2} MiB"
        if admission.serial_only:
            available_text += f"，swap 准入额度 {admission.swap_credit_bytes // 1024**2} MiB"
            if admission.reason:
                available_text += f"（{admission.reason}）"
        if not wait_until_available and (available is None or time.monotonic() >= deadline):
            raise MemoryError(
                f"可用内存不足以预留策略 worker 与父进程：需要 {required_bytes // 1024**2} MiB，当前 {available_text}"
            )
        if wait_until_available:
            lease.update_metadata(status="waiting_memory")
        lease.set_current(f"等待可用内存：需要 {required_bytes // 1024**2} MiB，当前 {available_text}")
        if activity is not None and not waiting:
            activity.add("waiting", f"等待可用内存：需要 {required_bytes // 1024**2} MiB，当前 {available_text}")
            waiting = True
        time.sleep(0.2)


def resume_run(task_id: str, *, principal: CodexPrincipal = OPERATOR, context_provider=None) -> dict:
    saved = get_run(task_id, principal=principal)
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
    _, run_root = _paths(task_id)
    if not (run_root / "workspace/.codex-task/task.json").is_file():
        raise CodexRequestError("任务工作区不存在，无法恢复", 409)
    lease = _state(task_id).start_task(total=saved["request"]["iterations"], task_id=task_id)
    if lease is None:
        raise CodexRequestError("正在生成策略、回测或维护，请等待当前任务完成", 409)
    try:
        # Deletion may win after the saved snapshot but before lease admission.
        # Re-check while this new running lease prevents a concurrent deletion.
        get_run(task_id)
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
        _finish(lease, "failed", error=str(exc))
        raise
    return get_run(task_id)
