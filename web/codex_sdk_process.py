"""Bounded subprocess transport; the Web interpreter never imports the SDK."""

from __future__ import annotations

import atexit
import json
import os
import queue
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from uuid import uuid4

from core.local_artifact_paths import cache_root, temporary_workspace_dir
from web.codex_process_environment import sdk_process_environment
from web.library_worker_process import terminate_worker_tree

ROOT = Path(__file__).resolve().parents[1]
MAX_RESPONSE_BYTES = 4 * 1024**2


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


def worker_tree_rss(process: subprocess.Popen) -> int | None:
    """Measure live workers; normal exits during inspection are not failures."""
    import psutil

    try:
        cgroup = getattr(process, "codex_cgroup", None)
        if cgroup is not None and cgroup.is_file():
            rss = 0
            for pid in cgroup.read_text().split():
                try:
                    rss += psutil.Process(int(pid)).memory_info().rss
                except psutil.NoSuchProcess:
                    continue
            return rss
        resident = psutil.Process(process.pid)
        rss = resident.memory_info().rss
        for child in resident.children(recursive=True):
            try:
                rss += child.memory_info().rss
            except psutil.NoSuchProcess:
                continue
        return rss
    except psutil.NoSuchProcess:
        if process.poll() is not None:
            return None
        raise RuntimeError("worker memory monitoring failed")


def codex_worker_memory_bytes() -> int:
    try:
        reserve_mb = int(str(os.environ.get("WEB_CODEX_WORKER_RESERVE_MB") or "512"))
    except ValueError as exc:
        raise ValueError("WEB_CODEX_WORKER_RESERVE_MB must be an integer of at least 256") from exc
    if reserve_mb < 256:
        raise ValueError("WEB_CODEX_WORKER_RESERVE_MB must be an integer of at least 256")
    return reserve_mb * 1024**2


class CodexBridge:
    def __init__(self, *, native_tools=False) -> None:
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
        self.lock = threading.Lock()
        self.write_lock = threading.Lock()
        self.responses: queue.Queue = queue.Queue(maxsize=4)
        self.control_responses: queue.Queue = queue.Queue(maxsize=4)
        self._closed = False
        flags = (
            {
                "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            }
            if os.name == "nt"
            else {"start_new_session": True}
        )
        module = "web.codex_sdk_native" if native_tools else "web.codex_sdk_worker"
        bootstrap = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from {module} import main; main()"
        try:
            self.process = subprocess.Popen(
                [str(executable), "-I", "-c", bootstrap],
                cwd=workspace,
                env=sdk_process_environment(executable=executable, workspace=workspace),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                **flags,
            )
        except BaseException:
            self._workspace.cleanup()
            raise
        try:
            self._send({"home": str(home), "workspace": str(workspace)})
            threading.Thread(target=self._read, daemon=True).start()
            atexit.register(self.close)
        except BaseException:
            self.close()
            raise

    def _send(self, payload: dict) -> None:
        encoded = (json.dumps(payload, ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8")
        if len(encoded) > 4 * 1024**2:
            raise ValueError("SDK request exceeds limit")
        with self.write_lock:
            stream = self.process.stdin
            if stream is None:
                raise RuntimeError("SDK request pipe unavailable")
            stream.write(encoded)
            stream.flush()

    def _read(self) -> None:
        try:
            stream = self.process.stdout
            if stream is None:
                raise RuntimeError("SDK response pipe unavailable")
            while not self._closed:
                line = stream.readline(MAX_RESPONSE_BYTES + 1)
                if not line:
                    raise RuntimeError("Codex SDK response pipe closed")
                if len(line) > MAX_RESPONSE_BYTES:
                    raise RuntimeError("Codex SDK response exceeds the size limit")
                response = json.loads(line)
                if not isinstance(response, dict):
                    raise RuntimeError("invalid SDK response object")
                if "control" in response:
                    self.control_responses.put_nowait(response["control"])
                    continue
                self.responses.put_nowait(response)
        except (OSError, ValueError, RuntimeError, queue.Full) as exc:
            if not self._closed:
                try:
                    self.responses.put_nowait({"transport_error": str(exc)[:2000]})
                except queue.Full:
                    pass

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
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    if checkpoint is not None:
                        checkpoint()
                    if self.process.poll() is not None:
                        raise RuntimeError("Codex SDK worker exited")
                    rss = worker_tree_rss(self.process)
                    if rss is None:
                        raise RuntimeError("Codex SDK worker exited")
                    if rss > memory_bytes:
                        raise MemoryError("Codex SDK 超出内存限制")
                    try:
                        response = self.responses.get(timeout=0.2)
                    except queue.Empty:
                        continue
                    if response.get("id") != identity:
                        raise RuntimeError(response.get("transport_error") or "invalid SDK response identity")
                    if self._event(response, identity, on_activity, on_tool, on_session):
                        continue
                    if response.get("ok") is not True:
                        raise RuntimeError(response.get("error") or "Codex SDK failed")
                    result = response.get("result")
                    if not isinstance(result, dict):
                        raise RuntimeError("invalid SDK result object")
                    return result
                raise TimeoutError("Codex SDK 请求超时")
            except BaseException:
                try:
                    self._send({"op": "interrupt"})
                except (OSError, ValueError):
                    pass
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

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        atexit.unregister(self.close)
        if self.process.poll() is None:
            terminate_worker_tree(self.process)
        for handle in (self.process.stdin, self.process.stdout):
            if handle is not None:
                try:
                    handle.close()
                except OSError:
                    # A dead Windows pipe can fail again while flushing close.
                    pass
        workspace = getattr(self, "_workspace", None)
        if workspace is not None:
            workspace.cleanup()


_account_lock = threading.Lock()
_account_bridge: CodexBridge | None = None
_account_login_pending = False


def account_operation(op: str) -> dict:
    global _account_bridge, _account_login_pending
    with _account_lock:
        project = os.environ.get("WEB_CODEX_EXECUTION_MODE") == "project"
        factory = CodexBridge
        if project:
            from web.codex_project_process import CodexBridge as ProjectBridge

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
