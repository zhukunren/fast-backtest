"""Run a bounded, tool-disabled Codex measurement; retain exact inputs and output."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import read_json, sha256_file, utc_now, write_json_new

DISABLED_FEATURES = (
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
)


def run_model(
    prompt: str,
    schema: dict[str, object],
    *,
    output: Path,
    model: str,
    effort: str,
    timeout: int,
    role: str = "pilot",
    protocol_sha256: str | None = None,
) -> dict[str, object]:
    if (output / "result.json").exists():
        raise FileExistsError("a model measurement already exists; use a new run directory")
    output.mkdir(parents=True, exist_ok=True)
    blind = output / "blind_workspace"
    blind.mkdir(exist_ok=True)
    prompt_path, schema_path, answer = output / "prompt.txt", output / "schema.json", output / "answer.json"
    with prompt_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(prompt)
    write_json_new(schema_path, schema)
    cli = shutil.which("codex.cmd") or shutil.which("codex")
    if not cli:
        raise FileNotFoundError("Codex CLI is not installed")
    command = [
        cli,
        "exec",
        "--ignore-user-config",
        "--ephemeral",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "--cd",
        str(blind.resolve()),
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
    for feature in DISABLED_FEATURES:
        command.extend(["--disable", feature])
    command.extend(
        ["--output-schema", str(schema_path.resolve()), "--output-last-message", str(answer.resolve()), "--json", "-"]
    )
    started_utc, started = utc_now(), time.perf_counter()
    env = dict(os.environ)
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    stdout_path, stderr_path = output / "events.jsonl", output / "stderr.log"
    timed_out = False
    with stdout_path.open("w", encoding="utf-8") as stdout, stderr_path.open("w", encoding="utf-8") as stderr:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=stdout,
            stderr=stderr,
            text=False,
            cwd=blind,
            env=env,
            creationflags=flags,
        )
        try:
            process.communicate(prompt.encode("utf-8"), timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            import psutil

            parent = psutil.Process(process.pid)
            owned = parent.children(recursive=True)
            for child in reversed(owned):
                try:
                    child.terminate()
                except psutil.NoSuchProcess:
                    pass
            process.kill()
            process.wait(timeout=15)
    events = []
    parse_failures = 0
    for line in stdout_path.read_text(encoding="utf-8").splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            parse_failures += 1
    tools = [
        event
        for event in events
        if isinstance(event.get("item"), dict)
        and event["item"].get("type") not in ("agent_message", "reasoning", "error")
    ]
    usage = [event.get("usage") for event in events if event.get("type") == "turn.completed"]
    parsed_answer = None
    if answer.is_file():
        try:
            parsed_answer = read_json(answer)
        except json.JSONDecodeError:
            pass
    result = {
        "schema_version": 1,
        "role": role,
        "protocol_sha256": protocol_sha256,
        "started_at_utc": started_utc,
        "ended_at_utc": utc_now(),
        "model_requested": model,
        "model_snapshot_id": None,
        "reasoning_effort": effort,
        "temperature": None,
        "seed": None,
        "command": command,
        "prompt_sha256": sha256_file(prompt_path),
        "schema_sha256": sha256_file(schema_path),
        "elapsed_sec": time.perf_counter() - started,
        "exit_code": process.returncode,
        "timed_out": timed_out,
        "tool_events": tools,
        "diagnostic_events": [event for event in events if (event.get("item") or {}).get("type") == "error"],
        "parse_failures": parse_failures,
        "usage": usage,
        "answer": parsed_answer,
        "status": "completed" if process.returncode == 0 and parsed_answer is not None and not tools else "failed",
        "limitations": [
            "Serving revision and seed are not exposed by this CLI",
            "Tool events must be absent for this packet-only measurement",
        ],
    }
    write_json_new(output / "result.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", default="gpt-6-astra")
    parser.add_argument("--effort", default="low")
    parser.add_argument("--timeout", type=int, default=240)
    parser.add_argument("--packet", type=Path)
    args = parser.parse_args()
    packet = (
        read_json(args.packet)
        if args.packet
        else {
            "prompt": "This is a research transport check, not a strategy evaluation. Use no tools and return only the JSON object required by the schema with status ready.",
            "schema": {
                "type": "object",
                "properties": {"status": {"type": "string", "enum": ["ready"]}},
                "required": ["status"],
                "additionalProperties": False,
            },
        }
    )
    result = run_model(
        packet["prompt"],
        packet["schema"],
        output=args.output.resolve(),
        model=args.model,
        effort=args.effort,
        timeout=args.timeout,
    )
    print(
        json.dumps(
            {
                key: result[key]
                for key in (
                    "status",
                    "model_requested",
                    "elapsed_sec",
                    "exit_code",
                    "timed_out",
                    "tool_events",
                    "usage",
                    "answer",
                )
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if result["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
