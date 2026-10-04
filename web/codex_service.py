"""Server-owned strategy iteration on the shared Web task lease and real runner."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from web.backtest_queue import WebWorkerSettings, available_memory_bytes
from web.codex_contract import (
    RESPONSE_SCHEMA,
    authoring_prompt,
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
from web.task_coordinator import TaskOwnershipError, create_web_progress_state

PREFIX = "codex-run:"
ID_PATTERN = re.compile(r"^codex-[0-9a-f]{32}$")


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


def get_run(task_id: str) -> dict:
    state = _state(task_id)
    payload = state._store.read(state._state_key)
    if payload is None:
        raise CodexRequestError("任务不存在", 404)
    if payload.get("failed") and payload.get("running") is False:
        payload["status"] = "failed"
    return payload


def list_runs() -> list[dict]:
    state = _state("codex-" + "0" * 32)
    with closing(state._store._connect()) as connection:
        rows = connection.execute(
            "SELECT task_id FROM web_task_state WHERE state_key LIKE ? ORDER BY updated_at DESC, state_key LIMIT 30",
            (PREFIX + "%",),
        ).fetchall()
    return [get_run(row["task_id"]) for row in rows]


def cancel_run(task_id: str) -> dict:
    state = _state(task_id)
    with closing(state._store._connect()) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state._state_key,)).fetchone()
        if row is None:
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
                if rss > settings.memory_bytes:
                    raise MemoryError("本轮回测超出内存限制")
                time.sleep(0.2)
            summary_path = output / "summary.json"
            if not summary_path.is_file():
                raise RuntimeError(f"回测未产生 summary.json，退出码 {process.returncode}")
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            if not isinstance(summary, dict):
                raise RuntimeError("回测 summary.json 无效")
            return summary
        finally:
            terminate_worker_tree(process)
            process.stdin.close()


def execute_run(lease, request: dict, *, bridge_factory=CodexBridge, backtest=_backtest) -> None:
    bridge = None
    terminal = "unmet"
    error = ""
    try:
        configured = request.get("portfolio_engine") == "fixed_rebalance"
        settings = WebWorkerSettings.from_environment()
        available = available_memory_bytes()
        if (
            available is None
            or available < (1 if configured else 2) * settings.memory_bytes + settings.parent_reserve_bytes
        ):
            raise MemoryError("可用内存不足以预留策略回测 worker 与父进程")
        source_path, run_root = _paths(lease.task_id)
        run_root.mkdir(parents=True, exist_ok=True)
        prompt = "" if configured else authoring_prompt(ROOT, request)
        if not configured:
            bridge = bridge_factory()
        for iteration in range(1, request["iterations"] + 1):
            _checkpoint(lease)
            lease.update_metadata(status="generating", iteration=iteration)
            lease.set_current("正在准备固定权重配置" if configured else "Codex 正在生成策略")
            if configured:
                candidate = fixed_candidate(request)
            else:
                response = bridge.call(
                    "generate",
                    model=request["model"],
                    prompt=prompt,
                    schema=RESPONSE_SCHEMA,
                    timeout=600,
                    checkpoint=lambda: _checkpoint(lease),
                    memory_bytes=settings.memory_bytes,
                )
                lease.update_metadata(thread_id=response["thread_id"])
                candidate = response["response"]
            try:
                source, description = validate_candidate(candidate, request)
            except (ValueError, TypeError, SyntaxError) as exc:
                feedback = {"iteration": iteration, "valid": False, "error": str(exc)[:3000]}
                lease.append_result(feedback)
                prompt = "修复同一策略并返回完整 source/description，固定条件不变。校验反馈：" + json.dumps(
                    feedback, ensure_ascii=False
                )
                continue
            _checkpoint(lease)
            source_path.parent.mkdir(parents=True, exist_ok=True)
            source_path.write_text(source, encoding="utf-8", newline="\n")
            lease.update_metadata(status="backtesting")
            lease.set_current("正在执行真实回测")
            summary = backtest(source_path, run_root / f"iteration_{iteration:02d}", request, lease, settings)
            _checkpoint(lease)
            passed = qualified(summary, request)
            valid = valid_backtest(summary, request)
            debug_passed = request.get("run_mode") == "single" and valid
            result = {
                "iteration": iteration,
                "valid": valid,
                "qualified": passed,
                "validated": debug_passed,
                "metrics": summary.get("metrics", {}),
                "objective": summary.get("objective", {}),
                "status": summary.get("status"),
                "error": summary.get("reason", ""),
                "failure_stage": summary.get("failure_stage", ""),
            }
            lease.append_result(result)
            (run_root / "candidate.py").write_text(source, encoding="utf-8", newline="\n")
            (run_root / "strategy_description.json").write_text(
                json.dumps(description, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            (run_root / "config.ini").write_text(installation_config(request), encoding="utf-8")
            lease.update_metadata(source_hash=description["source"]["sha256"])
            if passed or debug_passed:
                terminal = "validated" if debug_passed else "qualified"
                break
            prompt = (
                "继续修改同一个策略，固定条件不变。先分析真实 summary，修复无效问题或改进未达标指标，返回完整 source/description：\n"
                + json.dumps(summary, ensure_ascii=False)[:60000]
            )
    except Cancelled as exc:
        terminal, error = "cancelled", str(exc)
    except TaskOwnershipError:
        return
    except Exception as exc:
        terminal, error = "failed", str(exc)[:2000]
    finally:
        if bridge is not None:
            bridge.close()
    try:
        _checkpoint(lease)
    except Cancelled as exc:
        terminal, error = "cancelled", str(exc)
    except TaskOwnershipError:
        return
    _finish(lease, terminal, error=error)


def start_run(data: object) -> dict:
    try:
        request = normalize_request(data)
    except (ValueError, TypeError, OverflowError) as exc:
        raise CodexRequestError(str(exc)) from exc
    if request["portfolio_engine"] != "fixed_rebalance":
        account = account_operation("status")
        if not account.get("authenticated"):
            raise CodexRequestError("请先登录本机 Codex 账号", 409)
        if request["model"] and request["model"] not in {m["id"] for m in account["models"]}:
            raise CodexRequestError("当前账号不支持所选模型")
    task_id = "codex-" + uuid4().hex
    lease = _state(task_id).start_task(total=request["iterations"], task_id=task_id)
    if lease is None:
        raise CodexRequestError("正在生成策略、回测或维护，请等待当前任务完成", 409)
    try:
        lease.update_metadata(request=request, status="starting", iteration=0, cancellation_requested=False)
        thread = threading.Thread(target=execute_run, args=(lease, request), daemon=True, name=task_id)
        thread.start()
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
        raise CodexRequestError("交易评估与单股调试可下载源码和配置；策略目录仅安装组合净值模式", 409)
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
