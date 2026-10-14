"""Business conversations map only owned, public-contract SDK sessions."""

import time
from contextlib import closing

from web.codex_service import CodexRequestError, _state, get_run, start_run


def continue_conversation(task_id, data, *, principal):
    if type(data) is not dict or set(data) != {"message"}:
        raise CodexRequestError("继续会话只接受 message。")
    message = data["message"]
    if not isinstance(message, str) or not 1 <= len(message) <= 6000:
        raise CodexRequestError("补充要求需为 1–6000 字符。")
    previous = get_run(task_id, principal=principal)
    request = dict(previous["request"])
    request["requirement"] = (request["requirement"] + "\n补充要求：" + message)[-12000:]
    return start_run(request, principal=principal, resume_from=task_id)


def steer_conversation(task_id, data, *, principal):
    if (
        type(data) is not dict
        or set(data) != {"message"}
        or not isinstance(data["message"], str)
        or not 1 <= len(data["message"]) <= 6000
    ):
        raise CodexRequestError("追问只接受 1–6000 字符的 message。")
    get_run(task_id, principal=principal)
    state = _state(task_id)
    with closing(state._store._connect()) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state._state_key,)).fetchone()
        payload = state._store._row_payload(row)
        if payload.get("status") != "generating" or not payload.get("running"):
            raise CodexRequestError("当前不在模型研究阶段；完成后可继续会话。", 409)
        if payload.get("tool_qualified") or payload.get("tool_validated") or payload.get("cancellation_requested"):
            raise CodexRequestError("当前任务正在结束；完成后可继续会话。", 409)
        sequence = int(payload.get("steer_sequence", 0)) + 1
        if payload.get("research_mode") == "native_tools":
            pending = [
                item
                for item in payload.get("steer_messages", [])
                if item["sequence"] > int(payload.get("steer_delivered", 0))
            ]
            if len(pending) >= 16:
                raise CodexRequestError("补充要求队列已满，请等待处理。", 429)
            payload["steer_messages"] = [*pending, {"sequence": sequence, "message": data["message"]}]
        payload.update(steer_sequence=sequence, steer_message=data["message"])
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
    return {"accepted": True, "sequence": sequence}
