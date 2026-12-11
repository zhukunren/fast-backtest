"""Bounded subprocess transport; the Web interpreter never imports the SDK."""

from __future__ import annotations

import json
import os
import queue
import tempfile
import threading
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from core.runtime.artifact_paths import cache_root, temporary_workspace_dir
from web.domains.codex.execution.process_environment import sdk_process_environment
from web.domains.codex.execution.process_resources import ROOT
from web.domains.codex.execution.process_resources import codex_worker_memory_bytes as codex_worker_memory_bytes
from web.domains.codex.execution.process_resources import worker_tree_rss as worker_tree_rss
from web.domains.codex.execution.process_transport import CodexProcessTransport

if TYPE_CHECKING:
    from web.domains.codex.execution.project_process import CodexBridge as ProjectBridge


def account_home() -> Path:
    home = Path(os.environ.get("WEB_CODEX_HOME") or cache_root() / "codex-account" / "sdk-0.160.0").resolve()
    if not home.is_absolute() or home.is_relative_to(ROOT):
        raise RuntimeError("Codex 账号目录必须位于项目目录外")
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Migrate only the existing OAuth credential. Configuration, instructions,
    # skills, plugins and old threads are never restored into the new runtime.
    legacy = ROOT / ".local_tools" / "codex_home" / "auth.json"
    credential = home / "auth.json"
    if not os.environ.get("WEB_CODEX_HOME") and not credential.exists() and legacy.is_file():
        contents = legacy.read_bytes()
        if len(contents) > 65536:
            raise RuntimeError("Codex 账号迁移失败")
        try:
            with credential.open("xb") as handle:
                handle.write(contents)
            credential.chmod(0o600)
        except FileExistsError:
            pass
    return home


class CodexBridge(CodexProcessTransport):
    def __init__(self, *, native_tools=False) -> None:
        super().__init__(response_capacity=4)
        default = ROOT / ".local_tools" / "codex_sdk" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        executable = Path(os.environ.get("WEB_CODEX_PYTHON") or default)
        if not executable.is_file():
            raise RuntimeError("Codex SDK 未安装，请按 web/README.md 安装独立 SDK 环境")
        home = account_home()
        workspace_parent = temporary_workspace_dir("codex-control")
        if workspace_parent.is_relative_to(ROOT):
            raise RuntimeError("Codex 工作目录必须位于项目目录外")
        workspace_parent.mkdir(parents=True, exist_ok=True)
        self._workspace = tempfile.TemporaryDirectory(prefix="session-", dir=workspace_parent)
        workspace = Path(self._workspace.name)
        (workspace / "tmp").mkdir()
        self.write_lock = threading.Lock()
        self.control_responses: queue.Queue = queue.Queue(maxsize=4)
        module = "web.domains.codex.execution.sdk_native" if native_tools else "web.domains.codex.execution.sdk_worker"
        from core import checkout_import_roots

        roots = [str(path) for path in checkout_import_roots(ROOT)]
        bootstrap = f"import sys; sys.path[:0] = {roots!r}; from {module} import main; main()"
        try:
            self._launch_worker(
                [str(executable), "-I", "-c", bootstrap],
                cwd=workspace,
                env=sdk_process_environment(executable=executable, workspace=workspace),
            )
        except BaseException:
            self._workspace.cleanup()
            raise
        try:
            self._send({"home": str(home), "workspace": str(workspace)})
            self._start_reader()
        except BaseException:
            self.close()
            raise

    def _send(self, payload: dict) -> None:
        encoded = (json.dumps(payload, ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8")
        if len(encoded) > 4 * 1024**2:
            raise ValueError("SDK request exceeds limit")
        with self.write_lock:
            stream = self.process.stdin if self.process is not None else None
            if stream is None:
                raise RuntimeError("SDK request pipe unavailable")
            stream.write(encoded)
            stream.flush()

    def _queue_response(self, response: dict) -> None:
        if "control" in response:
            self.control_responses.put_nowait(response["control"])
        else:
            self.responses.put_nowait(response)

    def drain_controls(self, callback):
        while True:
            try:
                event = self.control_responses.get_nowait()
            except queue.Empty:
                return
            if type(event) is not dict or set(event) != {"sequence", "status"}:
                raise RuntimeError("invalid SDK control acknowledgement")
            if (
                type(event["sequence"]) is not int
                or event["sequence"] < 1
                or event["status"] not in {"accepted", "deferred"}
            ):
                raise RuntimeError("invalid SDK control acknowledgement")
            callback(event)

    def call(
        self,
        op: str,
        *,
        timeout: float = 30,
        checkpoint=None,
        memory_bytes: int = 2 * 1024**3,
        on_activity=None,
        on_tool=None,
        on_session=None,
        **values,
    ) -> dict:
        with self.lock:
            identity = uuid4().hex
            try:
                self._send({"op": op, "id": identity, **values})
                return self._wait_for_result(
                    identity,
                    timeout=timeout,
                    memory_bytes=memory_bytes,
                    checkpoint=checkpoint,
                    handle_event=lambda response: self._event(response, identity, on_activity, on_tool, on_session),
                )
            except BaseException:
                try:
                    self._send({"op": "interrupt"})
                except (OSError, ValueError, RuntimeError):
                    pass
                finally:
                    self.close()
                raise

    def _event(self, response, identity, on_activity, on_tool, on_session):
        if "activity" in response:
            if response["activity"] != {"stage": "model_active"}:
                raise RuntimeError("invalid SDK business event")
            if on_activity is not None:
                on_activity(response["activity"])
            return True
        if "session" in response:
            session = response["session"]
            if type(session) is not dict or set(session) != {"thread_id"} or type(session["thread_id"]) is not str:
                raise RuntimeError("invalid SDK session event")
            if on_session is None:
                raise RuntimeError("unexpected SDK session event")
            on_session(session)
            return True
        if "tool_request" in response:
            call = response["tool_request"]
            if type(call) is not dict or set(call) != {"call_id", "name", "arguments"} or on_tool is None:
                raise RuntimeError("invalid SDK tool event")
            if type(call["call_id"]) is not str or not 1 <= len(call["call_id"]) <= 256:
                raise RuntimeError("invalid SDK tool identity")
            result = on_tool(call["name"], call["arguments"])
            self._send({"op": "tool_result", "id": identity, "call_id": call["call_id"], "result": result})
            return True
        return False

    def _shutdown(self) -> None:
        try:
            super()._shutdown()
        finally:
            workspace = getattr(self, "_workspace", None)
            if workspace is not None:
                workspace.cleanup()


_account_lock = threading.Lock()
_account_bridge: CodexBridge | ProjectBridge | None = None
_account_login_pending = False


def account_operation(op: str) -> dict:
    global _account_bridge, _account_login_pending
    with _account_lock:
        project = os.environ.get("WEB_CODEX_EXECUTION_MODE") == "project"
        factory: type[CodexBridge] | type[ProjectBridge] = CodexBridge
        if project:
            from web.domains.codex.execution.project_process import CodexBridge as ProjectBridge

            factory = ProjectBridge
        if _account_bridge is None or (
            _account_bridge.process is not None and _account_bridge.process.poll() is not None
        ):
            _account_bridge = factory()
            _account_login_pending = False
        try:
            result = _account_bridge.call(op)
            if op == "login":
                _account_login_pending = True
            elif op == "status" and result.get("authenticated"):
                _account_login_pending = False
            return result
        except BaseException:
            _account_login_pending = False
            raise
        finally:
            if project and not _account_login_pending:
                _account_bridge.close()
                _account_bridge = None
