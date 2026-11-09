"""Server-owned strategy iteration on the shared Web task lease and real runner."""

from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from web.backtest_queue import WebWorkerSettings, available_memory_bytes
from web.codex_activity import RunActivity
from web.codex_contract import (
    execution_overrides,
    fixed_candidate,
    installation_config,
    normalize_request,
    qualified,
    valid_backtest,
    validate_candidate,
)
from web.codex_sdk_process import ROOT, CodexBridge, account_operation, worker_tree_rss
from web.library_worker_process import terminate_worker_tree
from web.memory_admission import memory_admission
from web.task_coordinator import TaskOwnershipError, create_web_progress_state

PREFIX = "codex-run:"
ID_PATTERN = re.compile(r"^codex-[0-9a-f]{32}$")
TERMINAL_STATUSES = frozenset({"qualified", "validated", "unmet", "failed", "cancelled"})


class CodexRequestError(ValueError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class Cancelled(RuntimeError):
    pass


def _state(task_id: str):
    if not ID_PATTERN.fullmatch(task_id):
        raise CodexRequestError("任务不存在", 404)
    return create_web_progress_state(state_key=PREFIX + task_id, current_key="current", include_error=True)


def _ensure_deleted_runs(connection) -> None:
    connection.execute(
        "CREATE TABLE IF NOT EXISTS codex_deleted_runs (task_id TEXT PRIMARY KEY, deleted_at REAL NOT NULL)"
    )


def _run_is_deleted(connection, task_id: str) -> bool:
    _ensure_deleted_runs(connection)
    return connection.execute("SELECT 1 FROM codex_deleted_runs WHERE task_id = ?", (task_id,)).fetchone() is not None


def get_run(task_id: str) -> dict:
    state = _state(task_id)
    with closing(state._store._connect()) as connection:
        if _run_is_deleted(connection, task_id):
            raise CodexRequestError("任务不存在", 404)
    payload = state._store.read(state._state_key)
    if payload is None:
        raise CodexRequestError("任务不存在", 404)
    if payload.get("failed") and payload.get("running") is False:
        payload["status"] = "failed"
    if payload.get("running"):
        payload["elapsed_sec"] = round(time.time() - payload["start_time"], 1)
    return payload


def list_runs() -> list[dict]:
    state = _state("codex-" + "0" * 32)
    with closing(state._store._connect()) as connection:
        _ensure_deleted_runs(connection)
        rows = connection.execute(
            "SELECT task_id FROM web_task_state WHERE state_key LIKE ? "
            "AND NOT EXISTS (SELECT 1 FROM codex_deleted_runs WHERE task_id = web_task_state.task_id) "
            "ORDER BY updated_at DESC, state_key LIMIT 30",
            (PREFIX + "%",),
        ).fetchall()
    runs = []
    for row in rows:
        try:
            runs.append(get_run(row["task_id"]))
        except CodexRequestError as exc:
            if exc.status_code != 404:
                raise
    return runs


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


def delete_run(task_id: str) -> dict:
    state = _state(task_id)
    with closing(state._store._connect()) as connection:
        _ensure_deleted_runs(connection)
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state._state_key,)).fetchone()
        if row is None or _run_is_deleted(connection, task_id):
            raise CodexRequestError("任务不存在", 404)
        payload = state._store._row_payload(row)
        status = "failed" if payload.get("failed") else payload.get("status")
        if (
            payload.get("running")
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
    from web.codex_conversations import _write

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
        _write(connection, conversation)


def cancel_run(task_id: str) -> dict:
    state = _state(task_id)
    with closing(state._store._connect()) as connection:
        _ensure_deleted_runs(connection)
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state._state_key,)).fetchone()
        if row is None or _run_is_deleted(connection, task_id):
            raise CodexRequestError("任务不存在", 404)
        payload = state._store._row_payload(row)
        if payload.get("running"):
            payload.update(cancellation_requested=True, status="cancelling")
            state._store._write_row(
                connection,
                state_key=row["state_key"],
                exclusive_group=row["exclusive_group"],
                current_key=row["current_key"],
                owner_token=row["owner_token"],
                task_id=task_id,
                payload=payload,
                updated_at=time.time(),
            )
        connection.commit()
    return get_run(task_id)


def _paths(task_id: str) -> tuple[Path, Path]:
    _state(task_id)
    slug = "web_" + task_id.removeprefix("codex-")
    return ROOT / "strategy_library/generated" / (slug + ".py"), ROOT / "output/codex_web_runs" / task_id


def _checkpoint(lease) -> None:
    lease.checkpoint()
    if get_run(lease.task_id).get("cancellation_requested"):
        raise Cancelled("用户取消了策略生成")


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
            payload["error"] = "用户取消了策略生成"
        payload["elapsed_sec"] = round(time.time() - payload["start_time"], 1)

    # Decide cancellation and terminal state under the same owner transaction.
    lease._state._mutate_lease(lease, terminate)
    lease.stop_heartbeat()


def _backtest(source_path: Path, output: Path, request: dict, lease, settings: WebWorkerSettings) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    module = "strategy_library.generated." + source_path.stem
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
    for key in ("min_return", "max_drawdown", "min_win_rate"):
        if request[key] is not None:
            args += ["--" + key.replace("_", "-"), str(request[key])]
    for key, value in execution_overrides(request).items():
        args += ["--override", key + "=" + json.dumps(value, ensure_ascii=True)]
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
            selected_codes = (
                [request["single_stock_code"]]
                if request.get("run_mode") == "single"
                else sorted(request.get("target_weights", {}), key=str.casefold)
            )
            process.stdin.write(
                (json.dumps({"args": args, "selected_stock_codes": selected_codes}) + "\n").encode("utf-8")
            )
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


def execute_run(lease, request: dict, *, bridge_factory=CodexBridge, backtest=_backtest, context_provider=None) -> None:
    from web.codex_agent_session import AgentSession

    terminal, error = "unmet", ""
    activity = RunActivity(lease)
    try:
        if request.get("portfolio_engine") == "fixed_rebalance":
            settings = WebWorkerSettings.from_environment()
            source_path, run_root = _paths(lease.task_id)
            run_root.mkdir(parents=True, exist_ok=True)
            source, description = validate_candidate(fixed_candidate(request), request)
            _checkpoint(lease)
            source_path.parent.mkdir(parents=True, exist_ok=True)
            source_path.write_text(source, encoding="utf-8", newline="\n")
            lease.update_metadata(status="backtesting", iteration=1)
            _wait_for_memory(lease, settings.memory_bytes + settings.parent_reserve_bytes, settings, activity)
            summary = backtest(source_path, run_root / "iteration_01", request, lease, settings)
            _checkpoint(lease)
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
            session = AgentSession(lease, request, backtest=backtest, context_provider=context_provider)
            activity = session.activity
            terminal, error = session.run(bridge_factory)
    except Cancelled as exc:
        terminal, error = "cancelled", str(exc)
    except TaskOwnershipError:
        return
    except Exception as exc:
        terminal, error = "failed", str(exc)[:2000]
    try:
        _checkpoint(lease)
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
    _finish(lease, terminal, error=error)


def start_run(data: object, *, conversation_id: str | None = None, on_start=None, context_provider=None) -> dict:
    if conversation_id is not None and not callable(on_start):
        raise CodexRequestError("对话关联无效")
    try:
        request = normalize_request(data)
    except (ValueError, TypeError, OverflowError) as exc:
        raise CodexRequestError(str(exc)) from exc
    if request["portfolio_engine"] != "fixed_rebalance":
        account = account_operation("status")
        if not account.get("authenticated"):
            raise CodexRequestError("请先连接策略研究服务", 409)
        if request["model"] and request["model"] not in {m["id"] for m in account["models"]}:
            raise CodexRequestError("当前账号不支持所选模型")
        if not request["model"]:
            request["model"] = next((m["id"] for m in account["models"] if m.get("default")), "")
    task_id = "codex-" + uuid4().hex
    lease = _state(task_id).start_task(total=request["iterations"], task_id=task_id)
    if lease is None:
        raise CodexRequestError("正在生成策略、回测或维护，请等待当前任务完成", 409)
    try:
        lease.update_metadata(request=request, status="starting", iteration=0, cancellation_requested=False)
        if conversation_id:
            on_start(conversation_id, task_id, request)
            lease.update_metadata(conversation_id=conversation_id)
        thread = threading.Thread(
            target=execute_run,
            args=(lease, request),
            kwargs={"context_provider": context_provider},
            daemon=True,
            name=task_id,
        )
        thread.start()
    except Exception as exc:
        _finish(lease, "failed", error=str(exc))
        raise
    return get_run(task_id)


def resume_run(task_id: str, *, context_provider=None) -> dict:
    saved = get_run(task_id)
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


def source_for_run(task_id: str) -> str:
    get_run(task_id)
    _, run_root = _paths(task_id)
    path = run_root / "candidate.py"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def config_for_run(task_id: str) -> str:
    return installation_config(get_run(task_id)["request"])


def install_run(task_id: str) -> dict:
    from web.strategy_admin_service import install_generated_strategy

    task = get_run(task_id)
    if task.get("running") or task.get("status") != "qualified":
        raise CodexRequestError("只有真实回测达标的已完成任务才能安装", 409)
    if task["request"].get("run_mode", "curve") != "curve":
        raise CodexRequestError("策略目录仅安装组合净值模式，不支持交易评估与单股调试", 409)
    _, run_root = _paths(task_id)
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
    _state(task_id).update_metadata(installed_strategy=result["name"])
    return result
