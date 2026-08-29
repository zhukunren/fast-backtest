"""Stale-listener discovery and cleanup for the Web process entrypoint."""
from __future__ import annotations

import csv
import os
import re
import signal
import subprocess


_PYTHON_PROCESS_NAMES = frozenset(
    {
        "python",
        "python.exe",
        "python3",
        "python3.exe",
        "pythonw.exe",
        "py.exe",
    }
)


def _configured_server_port() -> int | None:
    raw_port = str(os.environ.get("WEB_PORT") or "5000").strip()
    try:
        port = int(raw_port)
    except ValueError:
        return None
    return port if 1 <= port <= 65535 else None


def _startup_command_kwargs(*, capture_output: bool) -> dict[str, object]:
    kwargs: dict[str, object] = {"check": False}
    if capture_output:
        # System utilities may use the host code page even when the parent
        # process enables UTF-8 mode.  Replacement keeps listener discovery
        # deterministic and prevents a background pipe reader from failing
        # before the PID list can be parsed.
        kwargs.update(capture_output=True, text=True, encoding="utf-8", errors="replace")
    else:
        kwargs.update(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return kwargs


def _run_startup_command(command: list[str], *, capture_output: bool):
    try:
        return subprocess.run(
            command,
            **_startup_command_kwargs(capture_output=capture_output),
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _command_stdout(completed: object) -> str:
    output = getattr(completed, "stdout", "") or ""
    if isinstance(output, bytes):
        return output.decode(errors="replace")
    return str(output)


def _endpoint_port(endpoint: str) -> int | None:
    try:
        return int(endpoint.rsplit(":", 1)[-1])
    except (TypeError, ValueError):
        return None


def _parse_netstat_listening_pids(output: str, port: int) -> set[int]:
    pids: set[int] = set()
    for line in output.splitlines():
        columns = line.split()
        if len(columns) < 5 or columns[0].upper() != "TCP":
            continue
        if columns[3].upper() != "LISTENING" or _endpoint_port(columns[1]) != port:
            continue
        try:
            pids.add(int(columns[4]))
        except ValueError:
            continue
    return pids


def _parse_ss_listening_pids(output: str, port: int) -> set[int]:
    pids: set[int] = set()
    for line in output.splitlines():
        columns = line.split()
        if not columns:
            continue
        if columns[0].casefold() in {"listen", "listening"}:
            state_index = 0
        elif len(columns) > 1 and columns[1].casefold() in {"listen", "listening"}:
            state_index = 1
        else:
            continue
        local_address_index = state_index + 3
        if len(columns) <= local_address_index:
            continue
        if _endpoint_port(columns[local_address_index]) != port:
            continue
        pids.update(int(pid) for pid in re.findall(r"\bpid=(\d+)\b", line))
    return pids


def _parse_lsof_pids(output: str) -> set[int]:
    pids: set[int] = set()
    for line in output.splitlines():
        try:
            pids.add(int(line.strip()))
        except ValueError:
            continue
    return pids


def _listening_pids_for_port(port: int) -> set[int]:
    if os.name == "nt":
        completed = _run_startup_command(
            ["netstat", "-ano", "-p", "tcp"],
            capture_output=True,
        )
        if completed is None or getattr(completed, "returncode", 1) != 0:
            return set()
        return _parse_netstat_listening_pids(_command_stdout(completed), port)
    completed = _run_startup_command(["ss", "-ltnp"], capture_output=True)
    if completed is not None and getattr(completed, "returncode", 1) == 0:
        pids = _parse_ss_listening_pids(_command_stdout(completed), port)
        if pids:
            return pids

    # Some minimal POSIX images do not ship ``ss``; lsof provides an
    # equivalent owner lookup for the configured listening port.
    completed = _run_startup_command(
        ["lsof", "-nP", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"],
        capture_output=True,
    )
    if completed is None or getattr(completed, "returncode", 1) != 0:
        return set()
    return _parse_lsof_pids(_command_stdout(completed))


def _is_web_server_command_line(command_line: str) -> bool:
    normalized = " ".join(str(command_line or "").split())
    if not normalized:
        return False
    executable = normalized.split(maxsplit=1)[0].strip('"')
    executable_name = re.split(r"[/\\]", executable)[-1].casefold()
    if executable_name not in _PYTHON_PROCESS_NAMES and not re.fullmatch(
        r"python(?:\d+(?:\.\d+)*)?",
        executable_name,
    ):
        return False
    return bool(
        re.search(r"(?:^|\s)-m\s+web(?:\s|$)", normalized, flags=re.IGNORECASE)
        or re.search(r"(?:^|[/\\\s])server\.py(?:\s|$)", normalized, flags=re.IGNORECASE)
    )


def _is_windows_python_server(pid: int) -> bool:
    task = _run_startup_command(
        ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
        capture_output=True,
    )
    if task is None:
        return False
    rows = list(csv.reader(_command_stdout(task).splitlines()))
    for row in rows:
        if len(row) < 2:
            continue
        try:
            listed_pid = int(row[1].strip())
        except ValueError:
            continue
        if listed_pid != pid:
            continue
        if str(row[0]).strip().casefold() not in _PYTHON_PROCESS_NAMES:
            return False
        break
    else:
        return False
    command = _run_startup_command(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            f"(Get-CimInstance Win32_Process -Filter 'ProcessId = {pid}').CommandLine",
        ],
        capture_output=True,
    )
    return (
        command is not None
        and getattr(command, "returncode", 1) == 0
        and _is_web_server_command_line(_command_stdout(command))
    )


def _is_posix_python_server(pid: int) -> bool:
    completed = _run_startup_command(
        ["ps", "-p", str(pid), "-o", "comm=", "-o", "args="],
        capture_output=True,
    )
    if completed is None or getattr(completed, "returncode", 1) != 0:
        return False
    command_line = " ".join(_command_stdout(completed).split())
    if not command_line:
        return False
    return _is_web_server_command_line(command_line)


def _terminate_stale_server_process(pid: int) -> bool:
    if os.name == "nt":
        completed = _run_startup_command(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=False,
        )
        return completed is not None and completed.returncode == 0
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        return True
    except (PermissionError, OSError):
        return False
    return True


def cleanup_stale_server_processes() -> tuple[int, ...]:
    """Remove old Python Web listeners on the configured port before startup."""
    if os.name not in {"nt", "posix"}:
        return ()
    port = _configured_server_port()
    if port is None:
        return ()

    current_pid = os.getpid()
    cleaned: list[int] = []
    for pid in sorted(_listening_pids_for_port(port)):
        if pid == current_pid:
            continue
        is_server = _is_windows_python_server(pid) if os.name == "nt" else _is_posix_python_server(pid)
        if is_server and _terminate_stale_server_process(pid):
            cleaned.append(pid)
    return tuple(cleaned)


__all__ = ["cleanup_stale_server_processes"]
