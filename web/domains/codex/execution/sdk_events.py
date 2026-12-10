"""SDK notifications become bounded business activity, never reasoning text."""

import time


def run_strategy_turn(thread, prompt, schema, emit, *, on_handle=None):
    from openai_codex.generated.v2_all import (
        AgentMessageThreadItem,
        ItemCompletedNotification,
        MessagePhase,
        TurnCompletedNotification,
    )

    handle = thread.turn(prompt, output_schema=schema)
    if on_handle is not None:
        on_handle(handle)
    completed, final, fallback = None, None, None
    last_activity = 0.0
    for event in handle.stream():
        now = time.monotonic()
        if now - last_activity >= 5:
            emit({"stage": "model_active"})
            last_activity = now
        payload = event.payload
        if isinstance(payload, ItemCompletedNotification):
            item = getattr(payload.item, "root", payload.item)
            if isinstance(item, AgentMessageThreadItem):
                if item.phase == MessagePhase.final_answer:
                    final = item.text
                elif item.phase is None:
                    fallback = item.text
        if isinstance(payload, TurnCompletedNotification):
            completed = payload.turn
    if completed is None or completed.status.value != "completed":
        raise RuntimeError("Codex turn did not complete")
    return {"turn_id": handle.id, "final_response": final or fallback}
