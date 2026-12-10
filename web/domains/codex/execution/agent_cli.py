"""Submit a task-local source snapshot and return the host's acknowledgement."""

from __future__ import annotations

import json
import time
from pathlib import Path
from uuid import uuid4


def main() -> int:
    control = Path(__file__).resolve().parent
    task = json.loads((control / "task.json").read_text(encoding="utf-8"))
    workspace = control.parent
    candidate = {}
    for field, limit in (("source", 200000), ("description", 200000)):
        path = workspace / task[field]
        if not path.resolve().is_relative_to(workspace) or path.is_symlink():
            raise ValueError("策略文件必须在当前任务工作区内")
        with path.open("rb") as stream:
            content = stream.read(limit + 1)
        if len(content) > limit:
            raise ValueError(f"{field} 文件过大")
        text = content.decode("utf-8")
        # Send description text too: malformed JSON is repair feedback from the
        # host, rather than an unrecorded local command failure.
        candidate[field] = text
    identity = uuid4().hex
    pending = control / "requests" / (identity + ".tmp")
    pending.write_text(json.dumps(candidate, ensure_ascii=False), encoding="utf-8")
    pending.replace(pending.with_suffix(".json"))
    response = control / "responses" / (identity + ".json")
    deadline = time.monotonic() + task["command_timeout_sec"]
    while not response.is_file():
        if time.monotonic() >= deadline:
            raise TimeoutError("回测提交确认超时；请求文件已保留，可恢复当前任务会话")
        time.sleep(0.2)
    result = json.loads(response.read_text(encoding="utf-8"))
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
