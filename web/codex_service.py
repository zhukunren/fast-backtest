"""Server-owned strategy iteration on the shared Web task lease and real runner."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading as threading
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from core.local_artifact_paths import cache_root, temporary_workspace_dir
from web.backtest_queue import WebWorkerSettings, available_memory_bytes
from web.codex_contract import (
    RESPONSE_SCHEMA,
    authoring_prompt,
    execution_overrides,
    fixed_candidate,
    installation_config,
    qualified,
    valid_backtest,
    validate_candidate,
)
from web.codex_contract import normalize_request as normalize_request
from web.codex_identity import OPERATOR, CodexPrincipal
from web.codex_result_projection import candidate_feedback, public_error, summary_feedback
from web.codex_runtime_port import Cancelled as Cancelled
from web.codex_runtime_port import CodexRequestError as CodexRequestError
from web.codex_runtime_port import CodexRuntimePort
from web.codex_sdk_process import ROOT, CodexBridge, worker_tree_rss
from web.codex_sdk_process import account_operation as account_operation
from web.library_worker_process import terminate_worker_tree
from web.task_coordinator import TaskOwnershipError, create_web_progress_state

PREFIX = "codex-run:"
ID_PATTERN = re.compile(r"^codex-[0-9a-f]{32}$")


def runtime_port() -> CodexRuntimePort:
    return CodexRuntimePort(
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
    payload = state._store.read(state._state_key)
    if payload is None:
        raise CodexRequestError("任务不存在", 404)
    _authorize_task(payload, principal)
    if payload.get("failed") and payload.get("running") is False:
        payload["status"] = "failed"
    return payload


def list_runs(*, principal: CodexPrincipal = OPERATOR) -> list[dict]:
    state = _state("codex-" + "0" * 32)
    with closing(state._store._connect()) as connection:
        query = "SELECT task_id FROM web_task_state WHERE state_key LIKE ?"
        arguments = [PREFIX + "%"]
        if not principal.operator:
            query += " AND json_extract(payload_json, '$.owner_id') = ?"
            arguments.append(principal.user_id)
        rows = connection.execute(query + " ORDER BY updated_at DESC, state_key LIMIT 30", arguments).fetchall()
    return [get_run(row["task_id"], principal=principal) for row in rows]


def cancel_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> dict:
    state = _state(task_id)
    with closing(state._store._connect()) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state._state_key,)).fetchone()
        if row is None:
            raise CodexRequestError("任务不存在", 404)
        payload = state._store._row_payload(row)
        _authorize_task(payload, principal)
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
    lease._state._mutate_lease(lease, terminate)
    lease.stop_heartbeat()


def _backtest(source_path: Path, output: Path, request: dict, lease, settings: WebWorkerSettings) -> dict:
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
    for key in ("min_return", "max_drawdown", "min_win_rate"):
        if request[key] is not None:
            args += ["--" + key.replace("_", "-"), str(request[key])]
    for key, value in execution_overrides(request).items():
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
    cleaned = all(remove_owned_container("docker", value) for value in names)
    lease.update_metadata(
        isolation_cleanup_pending=not cleaned,
        active_sandbox_name=None if cleaned else names[0],
        active_sandbox_names=[] if cleaned else names,
    )
    if not cleaned:
        raise RuntimeError("sandbox_cleanup_unconfirmed")


def _worker_command(source_path, output, request, lease, settings, args, selected_codes) -> dict:
    command = {"args": args, "selected_stock_codes": selected_codes}
    if get_run(lease.task_id).get("execution_backend") == "isolated_preview":
        if request.get("portfolio_engine") == "fixed_rebalance":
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
        if request.get("portfolio_engine") == "target_weight":
            decision_name = "jshs-strategy-" + uuid4().hex
            command["isolated"]["decision_container_name"] = decision_name
            names.append(decision_name)
        lease.update_metadata(active_sandbox_name=names[0], active_sandbox_names=names, isolation_cleanup_pending=True)
    return command


def _execution_settings(lease, request, replay_candidate):
    fixed = request.get("portfolio_engine") == "fixed_rebalance"
    configured = fixed or replay_candidate is not None
    settings = WebWorkerSettings.from_environment()
    available = available_memory_bytes()
    sandbox_budget = (
        settings.memory_bytes
        if not fixed and get_run(lease.task_id).get("execution_backend") == "isolated_preview"
        else 0
    )
    if request.get("portfolio_engine") == "target_weight":
        sandbox_budget *= 2
    required = (1 if configured else 2) * settings.memory_bytes + sandbox_budget + settings.parent_reserve_bytes
    lease.update_metadata(memory_admission={"available_bytes": available, "required_bytes": required})
    if available is None or available < required:
        raise MemoryError("可用内存不足以预留策略回测 worker 与父进程")
    return settings, fixed, configured


def execute_run(lease, request: dict, *, bridge_factory=CodexBridge, backtest=_backtest, replay_candidate=None) -> None:
    bridge = None
    terminal = "unmet"
    error = ""
    try:
        settings, fixed, configured = _execution_settings(lease, request, replay_candidate)
        source_path, run_root = _paths(lease.task_id)
        run_root.mkdir(parents=True, exist_ok=True)
        prompt = "" if configured else authoring_prompt(ROOT, request)
        if not configured:
            bridge = bridge_factory()
        steering = {"sequence": 0}

        def model_checkpoint():
            _checkpoint(lease)
            active = get_run(lease.task_id)
            sequence = int(active.get("steer_sequence", 0))
            if sequence > steering["sequence"]:
                bridge._send({"op": "steer", "text": active["steer_message"]})
                steering["sequence"] = sequence

        for iteration in range(1, request["iterations"] + 1):
            _checkpoint(lease)
            lease.update_metadata(status="generating", iteration=iteration)
            lease.set_current("正在准备固定权重配置" if configured else "Codex 正在生成策略")
            if configured:
                candidate = replay_candidate if replay_candidate is not None else fixed_candidate(request)
            else:
                response = bridge.call(
                    "generate",
                    model=request["model"],
                    prompt=prompt,
                    schema=RESPONSE_SCHEMA,
                    timeout=600,
                    checkpoint=model_checkpoint,
                    memory_bytes=settings.memory_bytes,
                    on_activity=lambda activity: lease.set_current("Codex 正在研究与编写策略"),
                    resume_thread_id=get_run(lease.task_id).get("resume_thread_id") if iteration == 1 else None,
                )
                lease.update_metadata(thread_id=response["thread_id"])
                candidate = response["response"]
            try:
                source, description = validate_candidate(candidate, request)
            except (ValueError, TypeError, SyntaxError) as exc:
                feedback = {"iteration": iteration, **candidate_feedback(exc)}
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
                "validated": debug_passed,
                **summary_feedback(summary, request, valid=valid, qualified=passed),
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
                "继续修改同一个策略，固定条件不变。依据真实回测反馈修复无效问题或改进未达标指标，返回完整 source/description：\n"
                + json.dumps(result, ensure_ascii=False, allow_nan=False)
            )
    except Cancelled as exc:
        terminal, error = "cancelled", str(exc)
    except TaskOwnershipError:
        return
    except Exception as exc:
        terminal, error = "failed", public_error(exc)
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


def start_run(data: object, *, principal: CodexPrincipal = OPERATOR, resume_from: str | None = None) -> dict:
    from web.codex_task_submission import start_run as submit

    return submit(data, principal=principal, resume_from=resume_from, runtime=runtime_port())


def source_for_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> str:
    get_run(task_id, principal=principal)
    _, run_root = _paths(task_id)
    path = run_root / "candidate.py"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def config_for_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> str:
    return installation_config(get_run(task_id, principal=principal)["request"])


def install_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> dict:
    from web.strategy_admin_service import install_generated_strategy

    task = get_run(task_id, principal=principal)
    if task.get("execution_backend") == "isolated_preview":
        from web.codex_saved_strategies import save_run_artifact

        return save_run_artifact(task_id, principal=principal, runtime=runtime_port())
    if not principal.operator:
        raise CodexRequestError("当前账号暂不能保存策略，请联系管理员。", 503)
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
