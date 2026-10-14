"""Trusted, fail-closed control of an unprivileged Linux strategy container."""

from __future__ import annotations

import os
import queue
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from uuid import uuid4

from .protocol import MAX_FRAME_BYTES, PROTOCOL_VERSION, MessageAssembler, message_frames

_IMAGE = re.compile(r"sha256:[0-9a-f]{64}\Z")


class IsolationUnavailable(RuntimeError):
    pass


class IsolationExecutionError(RuntimeError):
    def __init__(self, code: str, *, diagnostic: dict | None = None):
        super().__init__(code)
        self.diagnostic = diagnostic or {"code": code}


@dataclass(frozen=True, slots=True)
class SandboxLimits:
    memory_bytes: int = 512 * 1024**2
    cpus: int = 1
    pids: int = 32
    timeout_sec: float = 60.0

    def __post_init__(self):
        if type(self.memory_bytes) is not int or not 128 * 1024**2 <= self.memory_bytes <= 8 * 1024**3:
            raise ValueError("invalid sandbox memory limit")
        if type(self.cpus) is not int or not 1 <= self.cpus <= 4:
            raise ValueError("invalid sandbox CPU limit")
        if type(self.pids) is not int or not 8 <= self.pids <= 64:
            raise ValueError("invalid sandbox process limit")
        if not 0 < self.timeout_sec <= 600:
            raise ValueError("invalid sandbox timeout")


def container_command(docker: str, image: str, name: str, limits: SandboxLimits) -> list[str]:
    if not _IMAGE.fullmatch(image) or not re.fullmatch(r"jshs-strategy-[0-9a-f]{32}", name):
        raise ValueError("sandbox requires an immutable image ID and owned container name")
    return [
        docker,
        "run",
        "--rm",
        "--interactive",
        "--name",
        name,
        "--label",
        "jshs.strategy-sandbox=1",
        "--log-driver",
        "none",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges=true",
        "--user",
        "65534:65534",
        "--memory",
        str(limits.memory_bytes),
        "--memory-swap",
        str(limits.memory_bytes),
        "--cpus",
        str(limits.cpus),
        "--pids-limit",
        str(limits.pids),
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=67108864",
        "--workdir",
        "/tmp",
        "--env",
        "OPENBLAS_NUM_THREADS=1",
        "--env",
        "OMP_NUM_THREADS=1",
        image,
    ]


class DockerStrategySession:
    def __init__(
        self, *, image: str, limits: SandboxLimits | None = None, checkpoint=None, container_name: str | None = None
    ):
        docker = shutil.which("docker")
        if docker is None:
            raise IsolationUnavailable("docker_executable_unavailable")
        self.name = container_name or "jshs-strategy-" + uuid4().hex
        self.image = image
        self.limits = limits or SandboxLimits()
        self.checkpoint = checkpoint
        self._docker = docker
        self._responses: queue.Queue = queue.Queue(maxsize=2)
        self._lock = threading.Lock()
        self._closed = False
        self.transport_metrics = {"sent_bytes": 0, "received_bytes": 0, "calls": 0, "duration_sec": 0.0}
        flags = (
            {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
            if os.name == "nt"
            else {"start_new_session": True}
        )
        try:
            self._process = subprocess.Popen(
                container_command(docker, image, self.name, self.limits),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                **flags,
            )
        except OSError as exc:
            raise IsolationUnavailable("container_launch_failed") from exc
        if self._process.stdin is None or self._process.stdout is None:
            self._process.kill()
            raise IsolationUnavailable("container_transport_unavailable")
        self._stdin = self._process.stdin
        self._stdout = self._process.stdout
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            assembler = MessageAssembler(max_array_bytes=self.limits.memory_bytes // 2)
            while not self._closed:
                encoded = self._stdout.readline(MAX_FRAME_BYTES + 1)
                if not encoded:
                    raise IsolationExecutionError("sandbox_pipe_closed")
                self.transport_metrics["received_bytes"] += len(encoded)
                response = assembler.feed(encoded)
                if response is not None:
                    self._responses.put_nowait(response)
        except (OSError, ValueError, RuntimeError, queue.Full) as exc:
            try:
                self._responses.put_nowait(exc)
            except queue.Full:
                pass

    def _write(self, request):
        try:
            for encoded in message_frames(request):
                if self._closed:
                    return
                self._stdin.write(encoded)
                self.transport_metrics["sent_bytes"] += len(encoded)
            self._stdin.flush()
        except (OSError, ValueError, RuntimeError) as exc:
            try:
                self._responses.put_nowait(exc)
            except queue.Full:
                pass

    def call(self, op: str, **values) -> dict:
        with self._lock:
            if self._closed:
                raise IsolationExecutionError("sandbox_closed")
            identity = uuid4().hex
            started = time.monotonic()
            try:
                # A worker that stops reading must not bypass timeout/cancel by
                # blocking the control thread on a full pipe.
                writer = threading.Thread(
                    target=self._write,
                    args=({"version": PROTOCOL_VERSION, "id": identity, "op": op, **values},),
                    daemon=True,
                )
                writer.start()
                deadline = started + self.limits.timeout_sec
                while time.monotonic() < deadline:
                    if self.checkpoint is not None:
                        self.checkpoint()
                    try:
                        response = self._responses.get(timeout=0.1)
                    except queue.Empty:
                        if self._process.poll() is not None:
                            raise IsolationExecutionError("sandbox_exited")
                        continue
                    if isinstance(response, BaseException):
                        raise IsolationExecutionError("sandbox_protocol_failed") from response
                    if (
                        set(response) - {"version", "id", "ok", "result", "diagnostic"}
                        or type(response.get("version")) is not int
                        or response.get("version") != PROTOCOL_VERSION
                        or response.get("id") != identity
                    ):
                        raise IsolationExecutionError("sandbox_response_identity_failed")
                    if response.get("ok") is not True:
                        diagnostic = response.get("diagnostic")
                        code = diagnostic.get("code") if isinstance(diagnostic, dict) else None
                        safe = {
                            "code": code
                            if code in {"candidate_syntax_error", "candidate_execution_failed"}
                            else "candidate_execution_failed"
                        }
                        if isinstance(diagnostic, dict):
                            safe.update(
                                {
                                    key: diagnostic[key]
                                    for key in ("line", "column")
                                    if type(diagnostic.get(key)) is int and 0 < diagnostic[key] <= 200000
                                }
                            )
                        raise IsolationExecutionError(safe["code"], diagnostic=safe)
                    result = response.get("result")
                    if type(result) is not dict:
                        raise IsolationExecutionError("sandbox_result_invalid")
                    writer.join(timeout=0.1)
                    if writer.is_alive():
                        raise IsolationExecutionError("sandbox_response_before_input_complete")
                    return result
                raise IsolationExecutionError("sandbox_timeout")
            except BaseException:
                self.close()
                raise
            finally:
                self.transport_metrics["calls"] += 1
                self.transport_metrics["duration_sec"] += time.monotonic() - started

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self._process.poll() is None:
            self._process.kill()
        # This name is freshly generated and passed only to our own Docker run.
        # Removing it terminates the complete task unit, including descendants.
        self.cleanup_confirmed = remove_owned_container(self._docker, self.name)
        try:
            self._process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass
        for handle in (self._process.stdin, self._process.stdout):
            if handle is not None:
                try:
                    handle.close()
                except OSError:
                    # Broken Windows pipe handles must not mask the original
                    # fail-closed protocol error after the container was killed.
                    pass
        if not self.cleanup_confirmed:
            raise IsolationExecutionError("sandbox_cleanup_unconfirmed")

    def resource_snapshot(self) -> dict[str, int]:
        """Trusted observation of the cgroup, separate from candidate results."""
        observed = subprocess.run(
            [
                self._docker,
                "exec",
                self.name,
                "/bin/cat",
                "/sys/fs/cgroup/memory.peak",
                "/sys/fs/cgroup/memory.current",
                "/sys/fs/cgroup/pids.current",
            ],
            capture_output=True,
            timeout=5,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        values = observed.stdout.decode("ascii").splitlines()
        if len(values) != 3 or any(not value.isdecimal() for value in values):
            raise IsolationExecutionError("sandbox_resource_observation_failed")
        return dict(zip(("memory_peak_bytes", "memory_current_bytes", "pids_current"), map(int, values)))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def remove_owned_container(docker: str, name: str) -> bool:
    if not re.fullmatch(r"jshs-strategy-[0-9a-f]{32}", name):
        raise ValueError("invalid owned sandbox identity")
    deadline = time.monotonic() + 10
    empty_probes = 0
    while time.monotonic() < deadline:
        try:
            subprocess.run(
                [docker, "rm", "--force", name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            probe = subprocess.run(
                [docker, "ps", "--all", "--filter", "name=" + name, "--format", "{{.Names}}"],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            empty_probes = empty_probes + 1 if probe.returncode == 0 and not probe.stdout.strip() else 0
            if empty_probes == 3:
                return True
        except (OSError, subprocess.TimeoutExpired):
            empty_probes = 0
        time.sleep(0.1)
    return False
