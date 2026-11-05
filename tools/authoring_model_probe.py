"""Bounded structured Codex calls for engineering evaluation; never execute answers."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path


def request_model(prompt: str, schema: dict, *, output: Path, model: str, effort: str, timeout: int) -> dict:
    output.mkdir(parents=True, exist_ok=False)
    workspace = output / "workspace"
    workspace.mkdir()
    (output / "prompt.txt").write_text(prompt, encoding="utf-8")
    schema_path, answer_path = output / "schema.json", output / "answer.json"
    schema_path.write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8")
    executable = shutil.which("codex.cmd") or shutil.which("codex")
    if not executable:
        raise FileNotFoundError("Codex CLI unavailable")
    command = [
        executable,
        "exec",
        "--ignore-user-config",
        "--ephemeral",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "--cd",
        str(workspace.resolve()),
        "--model",
        model,
        "--config",
        f"model_reasoning_effort={effort}",
        "--config",
        "project_doc_max_bytes=0",
        "--config",
        "web_search=disabled",
        "--config",
        "features.unbounded_connection_retries=false",
        "--config",
        "features.skip_host_skill_discovery=true",
    ]
    for feature in (
        "shell_tool",
        "multi_agent",
        "apps",
        "plugins",
        "browser_use",
        "browser_use_external",
        "computer_use",
        "in_app_browser",
        "workspace_dependencies",
        "skill_search",
        "memories",
        "image_generation",
    ):
        command.extend(["--disable", feature])
    command.extend(
        [
            "--output-schema",
            str(schema_path.resolve()),
            "--output-last-message",
            str(answer_path.resolve()),
            "--json",
            "-",
        ]
    )
    started = time.perf_counter()
    timed_out = False
    with (
        (output / "events.jsonl").open("w", encoding="utf-8") as stdout,
        (output / "stderr.log").open("w", encoding="utf-8") as stderr,
    ):
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=stdout,
            stderr=stderr,
            cwd=workspace,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        try:
            process.communicate(prompt.encode("utf-8"), timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            import psutil

            try:
                owned = psutil.Process(process.pid).children(recursive=True)
            except psutil.NoSuchProcess:
                owned = []
            for child in reversed(owned):
                try:
                    child.terminate()
                except psutil.NoSuchProcess:
                    pass
            process.kill()
            process.wait(timeout=15)
    events = []
    for line in (output / "events.jsonl").read_text(encoding="utf-8").splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    tools = [
        event
        for event in events
        if (event.get("item") or {}).get("type") not in {None, "agent_message", "reasoning", "error"}
    ]
    answer = json.loads(answer_path.read_text(encoding="utf-8")) if answer_path.is_file() else None
    result = {
        "model": model,
        "effort": effort,
        "duration_sec": time.perf_counter() - started,
        "exit_code": process.returncode,
        "timed_out": timed_out,
        "tool_events": tools,
        "usage": [event.get("usage") for event in events if event.get("type") == "turn.completed"],
        "status": "completed" if process.returncode == 0 and answer is not None and not tools else "failed",
        "answer": answer,
    }
    (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result
