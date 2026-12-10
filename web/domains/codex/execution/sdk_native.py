"""Pinned Python SDK native tools; no independent App Server transport."""

from __future__ import annotations

import json
import queue
import threading
from pathlib import Path

from web.domains.codex.execution.sdk_config import SDK_VERSION, TOOL_NAMESPACE, sdk_config
from web.domains.codex.execution.sdk_events import run_strategy_turn
from web.domains.codex.execution.worker_input import read_commands
from web.domains.codex.requests.tool_contract import NATIVE_TOOLS, RESEARCH_INSTRUCTIONS


def denied_request(method):
    if method in {"item/commandExecution/requestApproval", "item/fileChange/requestApproval"}:
        return {"decision": "decline"}
    if method == "item/permissions/requestApproval":
        return {"permissions": {}, "scope": "turn"}
    raise RuntimeError("unsupported SDK server request")


class NativeRequests:
    """One bounded request bridge; control messages use an independent reader."""

    def __init__(self, emit):
        self.emit = emit
        self.request_id = None
        self.thread_id = None
        self.turn_id = None
        self.handle = None
        self.handle_ready = threading.Event()
        self.pending = None
        self.replies: queue.Queue[dict] = queue.Queue(maxsize=1)
        self.controls: queue.Queue[dict] = queue.Queue(maxsize=4)
        self.lock = threading.Lock()
        self.seen = set()
        threading.Thread(target=self._control_loop, daemon=True).start()

    def _control_loop(self):
        while True:
            message = self.controls.get()
            self.handle_ready.wait()
            handle = self.handle
            if handle is None:
                self.controls.put_nowait(message)
                continue
            try:
                if message["op"] == "interrupt":
                    handle.interrupt()
                else:
                    handle.steer(message["text"])
                    if message.get("sequence") is not None:
                        self.emit({"control": {"sequence": message["sequence"], "status": "accepted"}})
            except Exception:
                if message["op"] == "steer" and message.get("sequence") is not None:
                    self.emit({"control": {"sequence": message["sequence"], "status": "deferred"}})
                continue

    def control(self, message):
        if message.get("op") == "tool_result":
            with self.lock:
                if (message.get("id"), message.get("call_id")) != (self.request_id, self.pending):
                    raise ValueError("foreign tool result")
                if type(message.get("result")) is not dict:
                    raise ValueError("invalid tool result")
                self.replies.put_nowait(message["result"])
            return False
        if message.get("op") in {"interrupt", "steer"}:
            if message["op"] == "steer" and (
                type(message.get("text")) is not str or not 1 <= len(message["text"]) <= 12000
            ):
                raise ValueError("invalid steering message")
            self.controls.put_nowait(message)
            return False
        return None

    def set_handle(self, handle):
        with self.lock:
            if self.turn_id is not None and self.turn_id != handle.id:
                raise RuntimeError("native turn identity changed")
            self.turn_id = handle.id
            self.handle = handle
            self.handle_ready.set()

    def _validate(self, params):
        if type(params) is not dict or not self.request_id:
            raise ValueError("unexpected native tool request")
        if params.get("threadId") != self.thread_id or params.get("namespace") != TOOL_NAMESPACE:
            raise ValueError("foreign native tool scope")
        if params.get("tool") not in {tool["name"] for tool in NATIVE_TOOLS[0]["tools"]}:
            raise ValueError("unknown native tool")
        if type(params.get("arguments")) is not dict:
            raise ValueError("invalid native arguments")
        for field in ("turnId", "callId"):
            if type(params.get(field)) is not str or not 1 <= len(params[field]) <= 256:
                raise ValueError("invalid native tool identity")
        if self.turn_id is not None and params["turnId"] != self.turn_id:
            raise ValueError("foreign native turn")
        if params["callId"] in self.seen or len(self.seen) >= 1024:
            raise ValueError("duplicate or excessive native calls")

    def handler(self, method, params):
        if method != "item/tool/call":
            return denied_request(method)
        with self.lock:
            self._validate(params)
            self.turn_id = params["turnId"]
            self.pending = params["callId"]
            self.seen.add(self.pending)
        self.emit(
            {
                "id": self.request_id,
                "tool_request": {"call_id": self.pending, "name": params["tool"], "arguments": params["arguments"]},
            }
        )
        try:
            result = self.replies.get(timeout=10)
            encoded = json.dumps(result, ensure_ascii=True, allow_nan=False)
            if len(encoded.encode()) > 1024**2:
                raise ValueError("tool result exceeds limit")
            return {"success": result.get("ok") is not False, "contentItems": [{"type": "inputText", "text": encoded}]}
        finally:
            with self.lock:
                self.pending = None


def native_thread(client, request, workspace):
    from openai_codex import Thread

    parameters = {
        "cwd": str(workspace),
        "sandbox": "read-only",
        "approvalPolicy": "never",
        "model": request.get("model") or None,
        "developerInstructions": RESEARCH_INSTRUCTIONS,
    }
    if request.get("resume_thread_id"):
        response = client.thread_resume(request["resume_thread_id"], parameters)
    else:
        response = client.thread_start({**parameters, "ephemeral": False, "dynamicTools": NATIVE_TOOLS})
    return Thread(client, response.thread.id)


def main():
    from openai_codex import __version__
    from openai_codex._initialize_metadata import validate_initialize_metadata
    from openai_codex.client import CodexClient

    output_lock = threading.Lock()

    def emit(value):
        with output_lock:
            print(json.dumps(value, ensure_ascii=True, allow_nan=False), flush=True)

    requests = NativeRequests(emit)
    commands: queue.Queue[dict] = queue.Queue(maxsize=4)
    threading.Thread(
        target=read_commands, args=(commands,), kwargs={"on_message": requests.control}, daemon=True
    ).start()
    setup = commands.get()
    workspace = Path(setup["workspace"])
    with CodexClient(sdk_config(workspace, setup["home"], native=True), approval_handler=requests.handler) as client:
        initialized = validate_initialize_metadata(client.initialize())
        runtime = initialized.serverInfo.version if initialized.serverInfo is not None else ""
        if __version__ != SDK_VERSION or not runtime or runtime.split()[0] != SDK_VERSION:
            raise RuntimeError("native tool SDK runtime version mismatch")
        thread = None
        while True:
            request = commands.get()
            if request.get("op") == "shutdown":
                return
            try:
                if request.get("op") != "research":
                    raise ValueError("unknown native SDK operation")
                requests.request_id = request["id"]
                requests.handle_ready.clear()
                requests.turn_id, requests.handle = None, None
                thread = thread or native_thread(client, request, workspace)
                requests.thread_id = thread.id
                emit({"id": request["id"], "session": {"thread_id": thread.id}})
                prompt = request["prompt"]
                if request.get("external_tool"):
                    from openai_codex import ExternalMessage

                    if request["external_tool"] != "get_job":
                        raise ValueError("unknown native feedback source")
                    prompt = ExternalMessage(tool_name="get_job", namespace=TOOL_NAMESPACE, content=prompt)
                turn = run_strategy_turn(
                    thread,
                    prompt,
                    None,
                    lambda event: emit({"id": request["id"], "activity": event}),
                    on_handle=requests.set_handle,
                )
                emit({"id": request["id"], "ok": True, "result": {"thread_id": thread.id, "turn_id": turn["turn_id"]}})
            except Exception:
                emit({"id": request.get("id"), "ok": False, "error": "native_strategy_turn_failed"})
            finally:
                requests.handle_ready.clear()
                requests.request_id, requests.handle = None, None
