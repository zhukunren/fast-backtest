"""Bounded subprocess transport; the Web interpreter never imports the SDK."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from uuid import uuid4

from web.domains.codex.execution.process_environment import project_process_environment
from web.domains.codex.execution.process_resources import ROOT, codex_worker_memory_bytes
from web.domains.codex.execution.process_transport import CodexProcessTransport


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


class CodexBridge(CodexProcessTransport):
    worker_module = "web.domains.codex.execution.project_worker"

    def __init__(self) -> None:
        super().__init__(response_capacity=128)
        self.external_unit: str | None = None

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
        command = [str(executable), "-m", self.worker_module]
        unit = None
        if agent_workspace and os.environ.get("WEB_CODEX_SANDBOX") == "systemd":
            from web.domains.codex.execution.agent_runtime import systemd_command, task_codex_home

            workspace = Path(agent_workspace).resolve()
            home = task_codex_home(home, workspace)
            unit = "fast-backtest-codex-" + uuid4().hex + ".service"
            self.external_unit = unit
            command = systemd_command(
                command, workspace=workspace, home=home, unit=unit, memory=codex_worker_memory_bytes()
            )
        environment = project_process_environment(executable=executable, workspace=workspace)
        Path(environment["TMPDIR"]).mkdir(parents=True, exist_ok=True)
        process = self._launch_worker(command, cwd=ROOT, env=environment)
        if unit is not None:
            setattr(process, "codex_cgroup", Path("/sys/fs/cgroup/system.slice") / unit / "cgroup.procs")
        try:
            self._send(
                {
                    "external_sandbox": unit is not None,
                    "home": str(home),
                    "workspace": str(workspace),
                    "model": str(os.environ.get("WEB_CODEX_MODEL") or "").strip(),
                    "binary": binary,
                    "reasoning_effort": str(os.environ.get("WEB_CODEX_REASONING_EFFORT") or "").strip(),
                }
            )
            self._start_reader()
        except BaseException:
            self.close()
            raise

    def _send(self, payload: dict) -> None:
        stream = self.process.stdin if self.process is not None else None
        if stream is None:
            raise RuntimeError("SDK request pipe unavailable")
        stream.write((json.dumps(payload, ensure_ascii=True) + "\n").encode("utf-8"))
        stream.flush()

    def _queue_response(self, response: dict) -> None:
        # A host backtest can occupy the consumer while the agent waits.
        if "event" in response and self.responses.full():
            return
        self.responses.put(response, timeout=30)

    def _event(self, response: dict, on_event) -> bool:
        if "event" not in response:
            return False
        event = response["event"]
        if not isinstance(event, dict):
            raise RuntimeError("invalid SDK progress event")
        if on_event is not None:
            on_event(event)
        return True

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
                return self._wait_for_result(
                    identity,
                    timeout=timeout,
                    memory_bytes=memory_bytes,
                    checkpoint=checkpoint,
                    handle_event=lambda response: self._event(response, on_event),
                )
            except BaseException:
                self.close()
                raise

    def _shutdown(self) -> None:
        try:
            if self.external_unit:
                from web.domains.codex.execution.agent_runtime import stop_unit

                stop_unit(self.external_unit)
        finally:
            super()._shutdown()
