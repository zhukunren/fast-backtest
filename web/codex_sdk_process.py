"""Bounded subprocess transport; the Web interpreter never imports the SDK."""

from __future__ import annotations

import atexit
import json
import os
import queue
import subprocess
import threading
import time
from pathlib import Path
from uuid import uuid4

from web.library_worker_process import terminate_worker_tree

ROOT = Path(__file__).resolve().parents[1]
MAX_RESPONSE_BYTES = 4 * 1024**2


def worker_tree_rss(process: subprocess.Popen) -> int | None:
    """Measure live workers; normal exits during inspection are not failures."""
    import psutil

    try:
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


class CodexBridge:
    def __init__(self) -> None:
        default = ROOT / ".local_tools" / "codex_sdk" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        executable = Path(os.environ.get("WEB_CODEX_PYTHON") or default)
        if not executable.is_file():
            raise RuntimeError("Codex SDK 未安装，请按 web/README.md 安装独立 SDK 环境")
        home = Path(os.environ.get("WEB_CODEX_HOME") or ROOT / ".local_tools" / "codex_home").resolve()
        home.mkdir(parents=True, exist_ok=True)
        workspace = ROOT / ".local_tools" / "codex_workspace"
        workspace.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.responses: queue.Queue = queue.Queue(maxsize=4)
        self._closed = False
        flags = (
            {
                "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            }
            if os.name == "nt"
            else {"start_new_session": True}
        )
        self.process = subprocess.Popen(
            [str(executable), "-m", "web.codex_sdk_worker"],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            **flags,
        )
        try:
            self._send({"home": str(home), "workspace": str(workspace)})
            threading.Thread(target=self._read, daemon=True).start()
            atexit.register(self.close)
        except BaseException:
            self.close()
            raise

    def _send(self, payload: dict) -> None:
        self.process.stdin.write((json.dumps(payload, ensure_ascii=True) + "\n").encode("utf-8"))
        self.process.stdin.flush()

    def _read(self) -> None:
        try:
            while not self._closed:
                line = self.process.stdout.readline(MAX_RESPONSE_BYTES + 1)
                if not line:
                    raise RuntimeError("Codex SDK response pipe closed")
                if len(line) > MAX_RESPONSE_BYTES:
                    raise RuntimeError("Codex SDK response exceeds the size limit")
                response = json.loads(line)
                if not isinstance(response, dict):
                    raise RuntimeError("invalid SDK response object")
                self.responses.put_nowait(response)
        except (OSError, ValueError, RuntimeError, queue.Full) as exc:
            if not self._closed:
                try:
                    self.responses.put_nowait({"transport_error": str(exc)[:2000]})
                except queue.Full:
                    pass

    def call(self, op: str, *, timeout: float = 30, checkpoint=None, memory_bytes: int = 2 * 1024**3, **values) -> dict:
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
                    if response.get("ok") is not True:
                        raise RuntimeError(response.get("error") or "Codex SDK failed")
                    result = response.get("result")
                    if not isinstance(result, dict):
                        raise RuntimeError("invalid SDK result object")
                    return result
                raise TimeoutError("Codex SDK 请求超时")
            except BaseException:
                self.close()
                raise

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        atexit.unregister(self.close)
        if self.process.poll() is None:
            terminate_worker_tree(self.process)
        for handle in (self.process.stdin, self.process.stdout):
            if handle is not None:
                handle.close()


_account_lock = threading.Lock()
_account_bridge: CodexBridge | None = None


def account_operation(op: str) -> dict:
    global _account_bridge
    with _account_lock:
        if _account_bridge is None or _account_bridge.process.poll() is not None:
            _account_bridge = CodexBridge()
        return _account_bridge.call(op)
