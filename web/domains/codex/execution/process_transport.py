"""Bounded response transport and worker lifecycle shared by the SDK bridges."""

from __future__ import annotations

import atexit
import json
import os
import queue
import subprocess
import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from web.domains.codex.execution.process_resources import worker_tree_rss
from web.library_worker_process import terminate_worker_tree

MAX_RESPONSE_BYTES = 4 * 1024**2


class CodexProcessTransport(ABC):
    def __init__(self, *, response_capacity: int) -> None:
        self.lock = threading.Lock()
        self.responses: queue.Queue[dict] = queue.Queue(maxsize=response_capacity)
        self.process: subprocess.Popen[bytes] | None = None
        self._closed = False

    def _launch_worker(
        self, command: list[str], *, cwd: Path, env: Mapping[str, str] | None = None
    ) -> subprocess.Popen[bytes]:
        flags: dict[str, Any]
        if os.name == "nt":
            flags = {
                "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            }
        else:
            flags = {"start_new_session": True}
        process = subprocess.Popen(
            command, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **flags
        )
        self.process = process
        return process

    def _start_reader(self) -> None:
        threading.Thread(target=self._read, daemon=True).start()
        atexit.register(self.close)

    def _read(self) -> None:
        try:
            stream = self.process.stdout if self.process is not None else None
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
                self._queue_response(response)
        except (OSError, ValueError, RuntimeError, queue.Full) as exc:
            if not self._closed:
                try:
                    self.responses.put_nowait({"transport_error": str(exc)[:2000]})
                except queue.Full:
                    pass

    @abstractmethod
    def _queue_response(self, response: dict) -> None:
        """Queue a decoded response using the bridge's flow-control rules."""

    def _wait_for_result(
        self,
        identity: str,
        *,
        timeout: float,
        memory_bytes: int,
        checkpoint: Callable[[], None] | None,
        handle_event: Callable[[dict], bool],
    ) -> dict:
        deadline = time.monotonic() + timeout
        process = self.process
        while time.monotonic() < deadline:
            if checkpoint is not None:
                checkpoint()
            if process is None or process.poll() is not None:
                raise RuntimeError("Codex SDK worker exited")
            rss = worker_tree_rss(process)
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
            if handle_event(response):
                continue
            if response.get("ok") is not True:
                raise RuntimeError(response.get("error") or "Codex SDK failed")
            result = response.get("result")
            if not isinstance(result, dict):
                raise RuntimeError("invalid SDK result object")
            return result
        raise TimeoutError("Codex SDK 请求超时")

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        atexit.unregister(self.close)
        self._shutdown()

    def _shutdown(self) -> None:
        process = self.process
        if process is None:
            return
        try:
            if process.poll() is None:
                terminate_worker_tree(process)
        finally:
            for handle in (process.stdin, process.stdout):
                if handle is not None:
                    try:
                        handle.close()
                    except OSError:
                        # A dead Windows pipe can fail again while flushing close.
                        pass
