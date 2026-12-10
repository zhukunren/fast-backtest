"""Bounded, lease-owned public activity history for strategy production."""

from __future__ import annotations

from datetime import datetime, timezone

MAX_ACTIVITIES = 64
MAX_ACTIVITY_TEXT = 2000
MAX_HISTORY_TEXT = 24000


class RunActivity:
    def __init__(self, lease):
        self.lease = lease
        self.iteration = 0
        self.entries: list[dict] = []
        self.sequence = 0

    def add(self, kind: str, text: str, *, key: str = "") -> None:
        values = self.record(kind, text, key=key)
        if values:
            self.lease.update_metadata(**values)

    def record(self, kind: str, text: str, *, key: str = "") -> dict:
        """Collect an activity update for the caller's lease transaction."""
        text = text[:MAX_ACTIVITY_TEXT]
        if not text:
            return {}
        now = datetime.now(timezone.utc).isoformat()
        if key and self.entries and (self.entries[-1]["key"], self.entries[-1]["iteration"]) == (key, self.iteration):
            self.entries[-1].update(text=text, at=now)
        else:
            self.sequence += 1
            self.entries.append(
                {"id": self.sequence, "iteration": self.iteration, "kind": kind, "text": text, "at": now, "key": key}
            )
        while len(self.entries) > MAX_ACTIVITIES or sum(len(item["text"]) for item in self.entries) > MAX_HISTORY_TEXT:
            self.entries.pop(0)
        return {"activities": list(self.entries), "activity_updated_at": now}

    def sdk_event(self, event: dict) -> None:
        kind = event.get("kind")
        if kind in {"summary", "message", "stage", "tool", "reply"} and isinstance(event.get("text"), str):
            self.add(kind, event["text"], key=f"sdk:{kind}:{str(event.get('item_id', ''))[:128]}")
        elif kind == "output":
            count = event.get("characters")
            if type(count) is int and 0 <= count <= 4 * 1024**2:
                text = f"正在生成策略源码与说明，已接收 {count} 字符"
                self.add("output", text, key="sdk:output")
                self.lease.set_current(text)
