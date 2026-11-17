"""Durable, bounded dialogue; SDK replies share the strategy worker admission gate."""

from __future__ import annotations

import json
import re
import threading
import time
from contextlib import closing
from uuid import uuid4

from web.codex_contract import request_execution
from web.codex_project_process import CodexBridge
from web.codex_sdk_process import account_operation, codex_worker_memory_bytes
from web.task_coordinator import TaskOwnershipError, create_web_progress_state

ID = re.compile(r"^conversation-[0-9a-f]{32}$")
MAX_MESSAGES = 100
MAX_TEXT = 12000
MAX_HISTORY = 96000


def _store():
    from web.codex_service import _state

    return _state("codex-" + "0" * 32)._store


def _connection():
    connection = _store()._connect()
    connection.execute(
        "CREATE TABLE IF NOT EXISTS codex_conversations "
        "(id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at REAL NOT NULL)"
    )
    return connection


def _error(text, status=400):
    from web.codex_service import CodexRequestError

    return CodexRequestError(text, status)


def _write(connection, payload):
    payload["updated_at"] = time.time()
    connection.execute(
        "INSERT OR REPLACE INTO codex_conversations VALUES (?, ?, ?)",
        (payload["id"], json.dumps(payload, ensure_ascii=True), payload["updated_at"]),
    )


def _read(connection, conversation_id):
    if not isinstance(conversation_id, str) or not ID.fullmatch(conversation_id):
        raise _error("对话不存在", 404)
    row = connection.execute("SELECT payload FROM codex_conversations WHERE id = ?", (conversation_id,)).fetchone()
    if row is None:
        raise _error("对话不存在", 404)
    return json.loads(row["payload"])


def _mutate(conversation_id, transform, *, lease=None, reject_cancelled=False):
    with closing(_connection()) as connection:
        connection.execute("BEGIN IMMEDIATE")
        if lease is not None:
            row = connection.execute(
                "SELECT * FROM web_task_state WHERE state_key = ?", (lease._state._state_key,)
            ).fetchone()
            if (
                row is None
                or row["owner_token"] != lease._owner_token
                or row["task_id"] != lease.task_id
                or not _store()._row_payload(row).get("running")
            ):
                raise TaskOwnershipError("conversation task ownership lost")
            if reject_cancelled and _store()._row_payload(row).get("cancellation_requested"):
                from web.codex_service import Cancelled

                raise Cancelled("回复已停止")
        payload = _read(connection, conversation_id)
        transform(payload)
        _write(connection, payload)
        connection.commit()
    return payload


def create_conversation(data=None):
    from web.codex_service import _run_is_deleted, get_run

    if data is not None and (not isinstance(data, dict) or set(data) - {"task_id"}):
        raise _error("新对话参数无效")
    if data and "task_id" in data and not isinstance(data["task_id"], str):
        raise _error("任务编号无效")
    task = get_run(data["task_id"]) if data and data.get("task_id") else None
    payload = {"id": "conversation-" + uuid4().hex, "title": "新对话", "messages": [], "run_ids": []}
    if task:
        _append(payload, "user", task["request"]["requirement"] or "回测固定组合", task_id=task["task_id"])
        _append(payload, "run", "", task_id=task["task_id"])
        payload["run_ids"].append(task["task_id"])
    with closing(_connection()) as connection:
        connection.execute("BEGIN IMMEDIATE")
        if task:
            if _run_is_deleted(connection, task["task_id"]):
                raise _error("任务不存在", 404)
            row = connection.execute(
                "SELECT * FROM web_task_state WHERE state_key = ?", ("codex-run:" + task["task_id"],)
            ).fetchone()
            actual = _store()._row_payload(row)
            if actual.get("conversation_id"):
                existing = _read(connection, actual["conversation_id"])
                connection.commit()
                return existing
            actual["conversation_id"] = payload["id"]
            _store()._write_row(
                connection,
                state_key=row["state_key"],
                exclusive_group=row["exclusive_group"],
                current_key=row["current_key"],
                owner_token=row["owner_token"],
                task_id=task["task_id"],
                payload=actual,
                updated_at=time.time(),
            )
        _write(connection, payload)
        connection.commit()
    return payload


def _chat_state(job):
    return create_web_progress_state(state_key="codex-chat:" + job, current_key="current", include_error=True)


def get_conversation(conversation_id):
    with closing(_connection()) as connection:
        payload = _read(connection, conversation_id)
    job = payload.get("active_chat")
    if job:
        task = _chat_state(job).snapshot()
        if not task.get("running"):

            def interrupted(value):
                if value.get("active_chat") != job:
                    return
                value.pop("active_chat", None)
                for item in value["messages"]:
                    if item.get("job") == job and item["status"] == "streaming":
                        item.update(status="error", error=task.get("error") or "回复已中断，请重试")

            payload = _mutate(conversation_id, interrupted)
    return payload


def list_conversations():
    with closing(_connection()) as connection:
        rows = connection.execute("SELECT id FROM codex_conversations ORDER BY updated_at DESC, id LIMIT 30").fetchall()
    return [get_conversation(row["id"]) for row in rows]


def _append(payload, role, text, **values):
    # Refuse new turns at the bound instead of silently discarding earlier dialogue.
    if (
        len(payload["messages"]) >= MAX_MESSAGES
        or sum(len(m.get("text", "")) for m in payload["messages"]) + len(text) > MAX_HISTORY
    ):
        raise _error("本对话已达到长度上限，请新建对话", 409)
    item = {"id": uuid4().hex, "role": role, "text": text, "at": time.time(), "status": "complete", **values}
    payload["messages"].append(item)
    if payload["title"] == "新对话" and role == "user":
        payload["title"] = text[:60] or "固定组合回测"
    return item


def bind_run(conversation_id, task_id, request):
    def bind(payload):
        if payload.get("active_chat"):
            raise _error("请等待本轮对话回复完成", 409)
        _append(payload, "user", request["requirement"] or "回测固定组合", task_id=task_id)
        _append(payload, "run", "", task_id=task_id)
        payload["run_ids"].append(task_id)

    return _mutate(conversation_id, bind)


def generation_context(conversation_id, task_id):
    """Consume only the captured guidance; concurrent submissions remain pending."""
    if not conversation_id:
        return ""
    payload = get_conversation(conversation_id)
    pending = {m["id"] for m in payload["messages"] if m.get("status") == "guidance" and m.get("task_id") == task_id}
    dialogue = _dialogue(payload)

    def consumed(value):
        for item in value["messages"]:
            if item["id"] in pending:
                item["status"] = "applied"

    if pending:
        _mutate(conversation_id, consumed)
    context = "\n以下是用户的对话与策略思路。只改进策略逻辑，不得修改本任务的固定回测条件：\n" + json.dumps(
        dialogue, ensure_ascii=False
    )
    previous = [run for run in payload["run_ids"] if run != task_id]
    if previous:
        from web.codex_service import source_for_run

        context += "\n此前策略源码可作为改进参考，必须适配本次固定条件：\n" + source_for_run(previous[-1])[:60000]
    return context


def _dialogue(payload):
    dialogue = []
    remaining = 48000
    for item in reversed(payload["messages"]):
        if item["role"] not in {"user", "assistant"} or item["status"] in {"streaming", "error"}:
            continue
        if len(item["text"]) > remaining:
            break
        dialogue.append({"role": item["role"], "text": item["text"]})
        remaining -= len(item["text"])
    return list(reversed(dialogue))


def _prompt(payload):
    from web.codex_service import get_run, source_for_run

    context = {}
    if payload["run_ids"]:
        task_id = payload["run_ids"][-1]
        task = get_run(task_id)
        context = {key: task.get(key) for key in ("request", "status", "results", "error")}
        context["source"] = source_for_run(task_id)[:60000]
    dialogue = _dialogue(payload)
    return (
        "你是东吴证券量化研究工作台的策略研究助手。用中文回答用户，结合已有对话和真实回测结果。"
        "可讨论策略、解释结果和提出改进建议。没有运行过的回测不得声称已执行或达标。"
        "用户点击生成策略才会执行策略任务；本次只进行对话。修改日期、仓位、目标需要用户在回测参数中明确设置并提交新任务。\n"
        + "真实任务上下文："
        + json.dumps(context, ensure_ascii=False)
        + "\n对话："
        + json.dumps(dialogue, ensure_ascii=False)
    )


def send_message(conversation_id, data):
    from web.codex_service import get_run

    if not isinstance(data, dict) or set(data) - {"text", "model"}:
        raise _error("对话参数无效")
    text = data.get("text")
    model = data.get("model", "")
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_TEXT or not isinstance(model, str):
        raise _error("消息应为 1 至 12000 个字符")
    payload = get_conversation(conversation_id)
    if payload.get("active_chat"):
        raise _error("请等待本轮回复完成", 409)
    if payload["run_ids"]:
        task_id = payload["run_ids"][-1]
        task = get_run(task_id)
        if task.get("running"):
            if task.get("cancellation_requested"):
                raise _error("任务正在取消，请等待完成后发送", 409)
            if request_execution(task["request"]).uses_config_weights:
                raise _error("固定组合正在回测，请等待完成后讨论结果", 409)

            def guidance(value):
                queued = sum(
                    len(item["text"])
                    for item in value["messages"]
                    if item.get("status") == "guidance" and item.get("task_id") == task_id
                )
                if queued + len(text.strip()) > 36000:
                    raise _error("待处理补充要求最多 36000 字符，请等待下一轮读取后再发送", 409)
                with closing(_store()._connect()) as connection:
                    # Read only, while the conversation transaction holds the writer lock.
                    row = connection.execute(
                        "SELECT payload_json FROM web_task_state WHERE state_key = ?", ("codex-run:" + task_id,)
                    ).fetchone()
                actual = json.loads(row["payload_json"]) if row else {}
                if not actual.get("running") or actual.get("cancellation_requested"):
                    raise _error("任务已结束或正在取消，请重新发送以讨论结果", 409)
                _append(value, "user", text.strip(), status="guidance", task_id=task_id)

            return _mutate(conversation_id, guidance)
    account = account_operation("status")
    if not account.get("authenticated"):
        raise _error("请先连接策略研究服务", 409)
    models = account.get("models", [])
    if model and model not in {m["id"] for m in models}:
        raise _error("当前账号不支持所选模型")
    model = model or next((m["id"] for m in models if m.get("default")), "")
    job = "codex-" + uuid4().hex
    lease = _chat_state(job).start_task(total=1, task_id=job)
    if lease is None:
        raise _error("正在生成策略、回测或维护，请等待当前任务完成", 409)
    try:

        def reserve(value):
            if value.get("active_chat"):
                raise _error("请等待本轮回复完成", 409)
            # Leave capacity for a bounded assistant reply before accepting the user message.
            if (
                len(value["messages"]) > MAX_MESSAGES - 2
                or sum(len(m["text"]) for m in value["messages"]) + len(text) + MAX_TEXT > MAX_HISTORY
            ):
                raise _error("本对话已达到长度上限，请新建对话", 409)
            _append(value, "user", text.strip())
            _append(value, "assistant", "", status="streaming", job=job, model=model)
            value["active_chat"] = job

        payload = _mutate(conversation_id, reserve)
        threading.Thread(
            target=execute_chat, args=(lease, conversation_id, model, _prompt(payload)), daemon=True, name=job
        ).start()
    except Exception:
        lease.cancel(reason="对话未启动")
        raise
    return get_conversation(conversation_id)


def cancel_reply(conversation_id):
    payload = get_conversation(conversation_id)
    job = payload.get("active_chat")
    if job:
        state = _chat_state(job)
        with closing(state._store._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state._state_key,)).fetchone()
            if row:
                task = state._store._row_payload(row)
                if task.get("running"):
                    task["cancellation_requested"] = True
                    state._store._write_row(
                        connection,
                        state_key=row["state_key"],
                        exclusive_group=row["exclusive_group"],
                        current_key=row["current_key"],
                        owner_token=row["owner_token"],
                        task_id=job,
                        payload=task,
                        updated_at=time.time(),
                    )
            connection.commit()
    return get_conversation(conversation_id)


def execute_chat(lease, conversation_id, model, prompt, *, bridge_factory=CodexBridge):
    from web.backtest_queue import WebWorkerSettings
    from web.codex_service import Cancelled, _wait_for_memory

    job = lease.task_id
    bridge = None

    def update(**values):
        def change(payload):
            if payload.get("active_chat") != job:
                raise TaskOwnershipError("conversation reply ownership lost")
            for item in payload["messages"]:
                if item.get("job") == job:
                    item.update(values)
            if values.get("status") in {"complete", "error"}:
                payload.pop("active_chat", None)

        return _mutate(conversation_id, change, lease=lease, reject_cancelled=values.get("status") != "error")

    def checkpoint():
        lease.checkpoint()
        if lease._state.snapshot().get("cancellation_requested"):
            raise Cancelled("回复已停止")

    def event(value):
        if value.get("kind") == "reply" and isinstance(value.get("text"), str):
            update(text=value["text"][:MAX_TEXT])
        elif value.get("kind") in {"stage", "summary"} and isinstance(value.get("text"), str):
            update(activity=value["text"][:2000])

    try:
        settings = WebWorkerSettings.from_environment()
        memory = codex_worker_memory_bytes()
        _wait_for_memory(lease, memory + settings.parent_reserve_bytes, settings, checkpoint=checkpoint)
        bridge = bridge_factory()
        response = bridge.call(
            "chat", model=model, prompt=prompt, timeout=300, checkpoint=checkpoint, memory_bytes=memory, on_event=event
        )
        checkpoint()
        text = response.get("response")
        if not isinstance(text, str) or not text.strip():
            raise RuntimeError("策略研究服务未返回有效回复")
        update(text=text[:MAX_TEXT], status="complete", activity="")
    except TaskOwnershipError:
        return
    except Exception as exc:
        try:
            update(status="error", error=str(exc)[:2000], activity="")
        except TaskOwnershipError:
            return
    finally:
        if bridge is not None:
            bridge.close()
        try:
            lease.finish()
        except TaskOwnershipError:
            pass
