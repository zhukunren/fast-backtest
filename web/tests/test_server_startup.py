from __future__ import annotations

import signal
import subprocess

import pytest

import web.server as server
import web.server_startup as startup


pytestmark = pytest.mark.unit


def test_parse_netstat_listening_pids_filters_configured_port() -> None:
    output = """
    TCP    127.0.0.1:5000    0.0.0.0:0    LISTENING    1234
    TCP    [::1]:5000        [::]:0      LISTENING    1234
    TCP    127.0.0.1:5001    0.0.0.0:0    LISTENING    5678
    """

    assert startup._parse_netstat_listening_pids(output, 5000) == {1234}


def test_parse_ss_listening_pids_supports_netid_and_non_netid_formats() -> None:
    output = """
    State  Recv-Q Send-Q Local Address:Port Peer Address:Port Process
    LISTEN 0      128    127.0.0.1:5000  0.0.0.0:* users:((\"python3\",pid=1234,fd=3))
    tcp    LISTEN 0      128    [::1]:5000 [::]:* users:((\"python3\",pid=1234,fd=4))
    """

    assert startup._parse_ss_listening_pids(output, 5000) == {1234}


def test_cleanup_uses_windows_taskkill_for_old_python_listener(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(startup.os, "name", "nt")
    monkeypatch.setattr(startup.os, "getpid", lambda: 99)
    monkeypatch.setenv("WEB_PORT", "5000")

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        if command[0] == "netstat":
            return subprocess.CompletedProcess(
                command,
                0,
                "TCP 127.0.0.1:5000 0.0.0.0:0 LISTENING 1234\n"
                "TCP 127.0.0.1:5000 0.0.0.0:0 LISTENING 99\n",
                "",
            )
        if command[0] == "tasklist":
            return subprocess.CompletedProcess(command, 0, '"python.exe","1234"\n', "")
        if command[0] == "powershell.exe":
            return subprocess.CompletedProcess(command, 0, "C:\\Python\\python.exe -m web\n", "")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(startup.subprocess, "run", fake_run)

    assert startup.cleanup_stale_server_processes() == (1234,)
    assert calls == [
        ["netstat", "-ano", "-p", "tcp"],
        ["tasklist", "/FI", "PID eq 1234", "/FO", "CSV", "/NH"],
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "(Get-CimInstance Win32_Process -Filter 'ProcessId = 1234').CommandLine",
        ],
        ["taskkill", "/PID", "1234", "/T", "/F"],
    ]


def test_cleanup_uses_sigkill_for_old_linux_web_listener(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []
    killed: list[tuple[int, object]] = []
    fake_sigkill = object()
    monkeypatch.setattr(startup.os, "name", "posix")
    monkeypatch.setattr(startup.os, "getpid", lambda: 99)
    monkeypatch.setattr(startup.signal, "SIGKILL", fake_sigkill, raising=False)
    monkeypatch.setenv("WEB_PORT", "5000")

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        if command[0] == "ss":
            return subprocess.CompletedProcess(
                command,
                0,
                'LISTEN 0 128 127.0.0.1:5000 0.0.0.0:* users:(("python3",pid=1234,fd=3))\n',
                "",
            )
        if command[0] == "ps":
            return subprocess.CompletedProcess(command, 0, "python3 python3 -m web\n", "")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(startup.subprocess, "run", fake_run)
    monkeypatch.setattr(
        startup.os,
        "kill",
        lambda pid, sig: killed.append((pid, sig)),
    )

    assert startup.cleanup_stale_server_processes() == (1234,)
    assert killed == [(1234, signal.SIGKILL)]
    assert calls == [
        ["ss", "-ltnp"],
        ["ps", "-p", "1234", "-o", "comm=", "-o", "args="],
    ]


def test_main_cleans_stale_processes_before_starting_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    monkeypatch.setattr(
        server,
        "_cleanup_stale_server_processes",
        lambda: events.append("cleanup") or (),
    )
    monkeypatch.setattr(
        server,
        "serve_web_app",
        lambda *_args, **_kwargs: events.append("serve"),
    )

    server.main()

    assert events == ["cleanup", "serve"]
