"""Persistent Codex transport with a fresh tool-disabled thread for every measurement."""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import sha256_file, utc_now, write_json_new
from tools.paper_q2_study.run_model import DISABLED_FEATURES


class CodexResearchServer:
    def __init__(self, directory: Path):
        self.directory = directory.resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.incoming: queue.Queue = queue.Queue()
        self.next_id = 0
        self.pending: list[tuple[float, dict]] = []
        self.sink = None
        self.origin = time.perf_counter()
        self.stderr = (self.directory / "stderr.log").open("w", encoding="utf-8")
        cli = shutil.which("codex.cmd") or shutil.which("codex")
        if not cli:
            raise FileNotFoundError("Codex CLI is missing")
        command = [
            cli,
            "app-server",
            "--listen",
            "stdio://",
            "--config",
            "project_doc_max_bytes=0",
            "--config",
            "web_search=disabled",
            "--config",
            "features.unbounded_connection_retries=false",
            "--config",
            "features.skip_host_skill_discovery=true",
        ]
        for feature in (*DISABLED_FEATURES, "daemon_auto_start", "sleep_tool", "image_generation", "view_image"):
            command.extend(["--disable", feature])
        self.process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self.stderr,
            cwd=self.directory,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        initialization = self.request(
            "initialize",
            {
                "clientInfo": {"name": "jshs_paper_research", "title": "JSHS paper research", "version": "1.0.0"},
                "capabilities": {"experimentalApi": True},
            },
            timeout=120,
        )
        self.send({"method": "initialized", "params": {}})
        self.startup_sec = time.perf_counter() - self.origin
        write_json_new(
            self.directory / "server_start.json",
            {
                "started_at_utc": utc_now(),
                "command": command,
                "initialization": initialization,
                "startup_sec": self.startup_sec,
                "process_id": self.process.pid,
            },
        )

    def _read(self) -> None:
        for line in iter(self.process.stdout.readline, b""):
            stamp = time.perf_counter()
            try:
                message = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                message = {"protocol_parse_error": line.decode("utf-8", errors="replace")}
            self.incoming.put((stamp, message))
        self.incoming.put((time.perf_counter(), {"transport_closed": True}))

    def send(self, message: dict) -> None:
        self.process.stdin.write((json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8"))
        self.process.stdin.flush()

    def receive(self, timeout: float) -> tuple[float, dict]:
        stamp, message = self.incoming.get(timeout=max(timeout, 0.01))
        if self.sink is not None:
            self.sink.write(
                json.dumps({"received_offset_sec": stamp - self.origin, "message": message}, ensure_ascii=False) + "\n"
            )
            self.sink.flush()
        if message.get("transport_closed"):
            raise RuntimeError("app-server transport closed")
        if "method" in message and "id" in message:
            # A measurement never authorizes tools, permissions, or external client actions.
            self.send(
                {
                    "id": message["id"],
                    "error": {"code": -32601, "message": "Client actions disabled in packet-only research measurement"},
                }
            )
        return stamp, message

    def request(self, method: str, params: dict, timeout: float = 120) -> dict:
        self.next_id += 1
        identifier = self.next_id
        self.send({"id": identifier, "method": method, "params": params})
        deadline = time.perf_counter() + timeout
        while time.perf_counter() < deadline:
            stamp, message = self.receive(deadline - time.perf_counter())
            if message.get("id") == identifier and "method" not in message:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message.get("result", {})
            self.pending.append((stamp, message))
        raise TimeoutError(f"{method} timed out")

    def run(
        self,
        prompt: str,
        schema: dict,
        *,
        output: Path,
        model: str,
        effort: str,
        timeout: int,
        role: str = "formal",
        protocol_sha256: str | None = None,
    ) -> dict:
        if (output / "result.json").exists():
            raise FileExistsError("measurement already exists")
        output.mkdir(parents=True, exist_ok=True)
        blind = self.directory / "blind_workspace"
        blind.mkdir(exist_ok=True)
        with (output / "prompt.txt").open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(prompt)
        write_json_new(output / "schema.json", schema)
        self.pending.clear()
        started_utc, started = utc_now(), time.perf_counter()
        self.sink = (output / "events.jsonl").open("w", encoding="utf-8")
        answer_text, status, error = "", "failed", None
        tool_events, usage, diagnostics = [], [], []
        thread_id = None
        thread_start_sec = None
        turn_start = None
        turn_completed = None
        turn_id = None
        try:
            thread = self.request(
                "thread/start",
                {
                    "model": model,
                    "cwd": str(blind),
                    "approvalPolicy": "never",
                    "sandbox": "read-only",
                    "ephemeral": True,
                    "experimentalRawEvents": False,
                    "config": {
                        "project_doc_max_bytes": 0,
                        "web_search": "disabled",
                        "model_reasoning_effort": effort,
                        **{f"features.{name}": False for name in DISABLED_FEATURES},
                    },
                    "baseInstructions": "You are a measured participant in a research task. Use only the supplied packet. Do not use tools, files, network, other agents, or previous conversations. Return the requested structured answer.",
                },
                timeout=120,
            )
            thread_id = thread["thread"]["id"]
            if thread.get("instructionSources"):
                raise ValueError("unexpected instruction files loaded into a blind measurement thread")
            thread_start_sec = time.perf_counter() - started
            write_json_new(output / "thread_start.json", thread)
            turn_start = time.perf_counter()
            turn_response = self.request(
                "turn/start",
                {
                    "threadId": thread_id,
                    "model": model,
                    "effort": effort,
                    "input": [{"type": "text", "text": prompt}],
                    "outputSchema": schema,
                },
                timeout=120,
            )
            turn_id = turn_response["turn"]["id"]
            deadline = turn_start + timeout
            while time.perf_counter() < deadline:
                if self.pending:
                    stamp, message = self.pending.pop(0)
                else:
                    stamp, message = self.receive(deadline - time.perf_counter())
                method = message.get("method", "")
                params = message.get("params") or {}
                if params.get("threadId") not in (None, thread_id):
                    continue
                if method == "item/completed":
                    item = params.get("item", {})
                    kind = item.get("type")
                    if kind == "agentMessage":
                        answer_text = item.get("text", "")
                    elif kind not in ("userMessage", "reasoning"):
                        tool_events.append(message)
                if method == "thread/tokenUsage/updated":
                    usage.append(params.get("tokenUsage", {}))
                if method in ("error", "warning"):
                    diagnostics.append(message)
                if method == "turn/completed":
                    turn_completed = stamp
                    status = params.get("turn", {}).get("status", "failed")
                    error = params.get("turn", {}).get("error")
                    break
            else:
                raise TimeoutError("turn completion timed out")
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            status = "failed"
            if thread_id and turn_id:
                try:
                    self.request("turn/interrupt", {"threadId": thread_id, "turnId": turn_id}, timeout=15)
                except Exception:
                    pass
        finally:
            self.sink.close()
            self.sink = None
        answer = None
        try:
            answer = json.loads(answer_text)
        except json.JSONDecodeError:
            pass
        if answer is not None:
            write_json_new(output / "answer.json", answer)
        else:
            (output / "answer.txt").write_text(answer_text, encoding="utf-8")
        elapsed = time.perf_counter() - started
        result = {
            "schema_version": 2,
            "role": role,
            "protocol_sha256": protocol_sha256,
            "transport": "persistent_app_server_fresh_ephemeral_thread",
            "started_at_utc": started_utc,
            "ended_at_utc": utc_now(),
            "model_requested": model,
            "model_snapshot_id": None,
            "reasoning_effort": effort,
            "temperature": None,
            "seed": None,
            "prompt_sha256": sha256_file(output / "prompt.txt"),
            "schema_sha256": sha256_file(output / "schema.json"),
            "elapsed_sec": elapsed,
            "thread_start_sec": thread_start_sec,
            "turn_wall_sec": None if turn_start is None or turn_completed is None else turn_completed - turn_start,
            "server_startup_sec_shared": self.startup_sec,
            "thread_id": thread_id,
            "exit_code": 0 if status == "completed" else 1,
            "timed_out": bool(error and "timed out" in str(error)),
            "tool_events": tool_events,
            "diagnostic_events": diagnostics,
            "usage": usage,
            "answer": answer,
            "error": error,
            "status": "completed" if status == "completed" and answer is not None and not tool_events else "failed",
            "limitations": [
                "Serving revision and sampling seed are not exposed",
                "Turn-event wall time is not server-only compute time",
                "Fresh thread prevents conversation reuse; model pretraining is not blinded",
            ],
        }
        write_json_new(output / "result.json", result)
        if thread_id:
            try:
                self.request("thread/unsubscribe", {"threadId": thread_id}, timeout=15)
            except Exception:
                pass
        return result

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                import psutil

                try:
                    for child in reversed(psutil.Process(self.process.pid).children(recursive=True)):
                        child.terminate()
                except psutil.NoSuchProcess:
                    pass
                self.process.kill()
        self.stderr.close()


def main() -> int:
    root = ROOT / "output/paper_q2_20261028/pilot/persistent_transport_001"
    server = CodexResearchServer(root / "server")
    try:
        schema = {
            "type": "object",
            "properties": {"status": {"type": "string", "enum": ["ready"]}},
            "required": ["status"],
            "additionalProperties": False,
        }
        for i in range(2):
            result = server.run(
                "Transport check only. Use no tools. Return status ready in the required JSON object.",
                schema,
                output=root / f"call_{i + 1:02}",
                model="gpt-6.1-sol",
                effort="low",
                timeout=180,
                role="pilot",
            )
            print(
                json.dumps(
                    {
                        key: result[key]
                        for key in (
                            "status",
                            "elapsed_sec",
                            "thread_start_sec",
                            "turn_wall_sec",
                            "tool_events",
                            "answer",
                            "error",
                        )
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
            if result["status"] != "completed":
                return 1
    finally:
        server.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
