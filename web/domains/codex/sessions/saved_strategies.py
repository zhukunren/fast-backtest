"""Save qualified isolated artifacts; never install them as trusted plugins."""

import hashlib
import json

from web.domains.codex.requests.result_projection import public_error, summary_feedback
from web.domains.codex.sessions import run_state as runs
from web.domains.codex.sessions.run_state import CodexRequestError
from web.strategies.artifact_store import save_user_strategy
from web.tasks.lease import TaskOwnershipError


def save_completed_run(task_id, principal):
    if runs.get_run(task_id, principal=principal).get("status") != "qualified":
        return
    try:
        save_run_artifact(task_id, principal=principal)
    except Exception as exc:
        runs.run_state(task_id).update_terminal_metadata(task_id=task_id, save_status="failed", error=public_error(exc))


def save_run_artifact(task_id, *, principal):
    task = runs.get_run(task_id, principal=principal)
    if task.get("execution_backend") != "isolated_preview":
        raise CodexRequestError("该历史任务须先经隔离回测，才能保存到个人策略库。", 409)
    if task.get("running") or task.get("status") != "qualified" or task.get("isolation_cleanup_pending"):
        raise CodexRequestError("只有已完成、已清理且真实达标的任务才能保存。", 409)
    if task["request"].get("run_mode", "curve") != "curve":
        raise CodexRequestError("交易评估与单股调试只提供源码和配置，不能保存为组合策略。", 409)
    _, directory = runs.paths(task_id)
    with (directory / "candidate.py").open("rb") as handle:
        source = handle.read(200001)
    if len(source) > 200000 or hashlib.sha256(source).hexdigest() != task.get("source_hash"):
        raise CodexRequestError("策略源码在回测后发生变化，请重新回测。", 409)
    description = json.loads((directory / "strategy_description.json").read_text(encoding="utf-8"))
    if description.get("source", {}).get("sha256") != task["source_hash"]:
        raise CodexRequestError("策略说明与当前源码不一致。", 409)
    latest = task.get("results", [])[-1] if task.get("results") else {}
    feedback = summary_feedback(latest, task["request"], valid=True, qualified=True)
    saved = save_user_strategy(
        principal,
        task_id=task_id,
        source=source,
        request=task["request"],
        description=description,
        feedback=feedback,
        strategy_id=task.get("strategy_id"),
        expected_revision=task.get("strategy_revision"),
    )
    runs.run_state(task_id).update_terminal_metadata(
        task_id=task_id,
        saved_strategy=saved["strategy_id"],
        saved_revision=saved["revision"],
        save_status="saved",
        error="",
    )
    return saved


def start_saved_strategy_run(strategy_id, *, principal, execute_run):
    import threading
    from uuid import uuid4

    from web.domains.codex.execution.isolation_lifecycle import reconcile_web_sandboxes
    from web.domains.codex.requests.contract import normalize_request
    from web.strategies.artifact_store import load_strategy_revision

    if not principal.operator:
        raise CodexRequestError("个人策略重跑尚在内部验收。", 503)
    record = load_strategy_revision(principal, strategy_id)
    request = normalize_request({**record["request"], "iterations": 1})
    task_id = "codex-" + uuid4().hex
    state = runs.run_state(task_id)
    reconcile_web_sandboxes(state.task_store)
    lease = state.start_task(total=1, task_id=task_id)
    if lease is None:
        raise CodexRequestError("正在回测或维护，请等待当前任务完成。", 409)
    candidate = {"source": record["source"], "description": json.dumps(record["description"], ensure_ascii=False)}
    try:
        lease.update_metadata(
            request=request,
            owner_id=principal.user_id,
            execution_backend="isolated_preview",
            artifact_storage_version=2,
            strategy_id=strategy_id,
            strategy_revision=record["revision"],
            saved_strategy=strategy_id,
            saved_revision=record["revision"],
            save_status="saved",
            cancellation_requested=False,
            status="starting",
            iteration=0,
        )
        threading.Thread(
            target=execute_run, args=(lease, request), kwargs={"replay_candidate": candidate}, daemon=True, name=task_id
        ).start()
    except Exception as exc:
        try:
            runs.finish(lease, "failed", error=public_error(exc))
        except TaskOwnershipError:
            pass
        finally:
            lease.stop_heartbeat()
        raise
    return runs.get_run(task_id, principal=principal)
