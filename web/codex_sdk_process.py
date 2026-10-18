"""Bounded subprocess transport; the Web interpreter never imports the SDK."""

from __future__ import annotations

import atexit
import json
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path
from uuid import uuid4

from web.library_worker_process import terminate_worker_tree

ROOT = Path(__file__).resolve().parents[1]
MAX_RESPONSE_BYTES = 4 * 1024**2


def codex_binary() -> str | None:
    configured = str(os.environ.get("WEB_CODEX_BIN") or "").strip()
    if len(configured) >= 2 and configured[0] == configured[-1] and configured[0] in {"'", '"'}:
        configured = configured[1:-1].strip()
    if configured:
        expanded = os.path.expandvars(os.path.expanduser(configured))
        found = shutil.which(expanded)
        if not found:
            raise RuntimeError(
                f"WEB_CODEX_BIN 指定的 Codex 可执行文件不存在或不可执行：{configured!r}。"
                "请将其改为有效的可执行文件路径或 PATH 中的命令名，"
                "也可取消 WEB_CODEX_BIN 使用自动查找；修改后重启 Web 服务。"
            )
    else:
        found = shutil.which("codex") or shutil.which(str(Path.home() / ".local/bin/codex"))
    # The SDK launches Codex from a different working directory.
    return str(Path(found).absolute()) if found else None


def codex_worker_memory_bytes() -> int:
    try:
        reserve_mb = int(str(os.environ.get("WEB_CODEX_WORKER_RESERVE_MB") or "512"))
    except ValueError as exc:
        raise ValueError("WEB_CODEX_WORKER_RESERVE_MB must be an integer of at least 256") from exc
    if reserve_mb < 256:
        raise ValueError("WEB_CODEX_WORKER_RESERVE_MB must be an integer of at least 256")
    return reserve_mb * 1024**2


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


class CodexBridge:
    worker_module = "web.codex_sdk_worker"

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.responses: queue.Queue = queue.Queue(maxsize=128)
        self._closed = False
        self.process = None
        self.external_unit = None

    def _start(self, agent_workspace: str | None = None) -> None:
        default = ROOT / ".local_tools" / "codex_sdk" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        executable = Path(os.environ.get("WEB_CODEX_PYTHON") or default)
        if not executable.is_file():
            raise RuntimeError("Codex SDK 未安装，请按 web/README.md 安装独立 SDK 环境")
        binary = codex_binary()
        home = Path(os.environ.get("WEB_CODEX_HOME") or Path.home() / ".codex").resolve()
        home.mkdir(parents=True, exist_ok=True)
        workspace = ROOT / ".local_tools" / "codex_workspace"
        workspace.mkdir(parents=True, exist_ok=True)
        external = bool(agent_workspace) and os.environ.get("WEB_CODEX_SANDBOX") == "systemd"
        command = [str(executable), "-m", self.worker_module]
        if external:
            from web.codex_agent_runtime import systemd_command, task_codex_home

            workspace = Path(agent_workspace).resolve()
            home = task_codex_home(home, workspace)
            self.external_unit = "fast-backtest-codex-" + uuid4().hex + ".service"
            command = systemd_command(
                command, workspace=workspace, home=home, unit=self.external_unit, memory=codex_worker_memory_bytes()
            )
        flags = (
            {
                "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            }
            if os.name == "nt"
            else {"start_new_session": True}
        )
        self.process = subprocess.Popen(
            command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **flags
        )
        if external:
            self.process.codex_cgroup = Path("/sys/fs/cgroup/system.slice") / self.external_unit / "cgroup.procs"
        try:
            self._send(
                {
                    "external_sandbox": external,
                    "home": str(home),
                    "workspace": str(workspace),
                    "model": str(os.environ.get("WEB_CODEX_MODEL") or "").strip(),
                    "binary": binary,
                    "reasoning_effort": str(os.environ.get("WEB_CODEX_REASONING_EFFORT") or "").strip(),
                }
            )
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
                # A host backtest can occupy the consumer while the agent is
                # waiting on its command. Keep bounded progress; never discard
                # the final response or let a progress burst kill the worker.
                if "event" in response and self.responses.full():
                    continue
                self.responses.put(response, timeout=30)
        except (OSError, ValueError, RuntimeError, queue.Full) as exc:
            if not self._closed:
                try:
                    self.responses.put_nowait({"transport_error": str(exc)[:2000]})
                except queue.Full:
                    pass

    def call(
        self, op: str, *, timeout: float = 30, checkpoint=None, memory_bytes: int | None = None, on_event=None, **values
    ) -> dict:
        with self.lock:
            identity = uuid4().hex
            try:
                if self.process is None:
                    self._start(values.get("workspace") if op == "research" else None)
                if memory_bytes is None:
                    memory_bytes = codex_worker_memory_bytes()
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
                    if "event" in response:
                        event = response["event"]
                        if not isinstance(event, dict):
                            raise RuntimeError("invalid SDK progress event")
                        if on_event is not None:
                            on_event(event)
                        continue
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
        if getattr(self, "external_unit", None):
            from web.codex_agent_runtime import stop_unit

            stop_unit(self.external_unit)
        if self.process is None:
            return
        if self.process.poll() is None:
            terminate_worker_tree(self.process)
        for handle in (self.process.stdin, self.process.stdout):
            if handle is not None:
                handle.close()


_account_lock = threading.Lock()
_account_bridge: CodexBridge | None = None
_account_login_pending = False


def account_operation(op: str) -> dict:
    global _account_bridge, _account_login_pending
    with _account_lock:
        if _account_bridge is None or (
            _account_bridge.process is not None and _account_bridge.process.poll() is not None
        ):
            _account_bridge = CodexBridge()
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
            if not _account_login_pending:
                _account_bridge.close()
                _account_bridge = None
