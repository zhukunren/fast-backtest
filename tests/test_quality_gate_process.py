from __future__ import annotations

import argparse
import io
import json
import sys
import time

import psutil
import pytest

from tools._support.validation import quality_gate_process as progress

pytestmark = pytest.mark.unit


def test_partial_output_is_forwarded_before_child_can_finish(tmp_path, monkeypatch):
    release = tmp_path / "release"
    emitted = []

    def receive(text):
        emitted.append(text)
        if "ready" in "".join(emitted):
            release.write_text("continue", encoding="utf-8")

    monkeypatch.setattr(progress, "write_console", receive)
    source = """
import os, sys, time
from pathlib import Path
sys.stdout.write('ready')
sys.stdout.flush()
deadline = time.monotonic() + 5
while not Path(sys.argv[1]).exists():
    if time.monotonic() > deadline:
        sys.exit(9)
    time.sleep(.01)
os.write(1, bytes([0xe4]))
time.sleep(.02)
os.write(1, bytes([0xb8, 0xad]))
sys.stderr.write('warning')
sys.stdout.write('done')
"""
    result = progress.run_live_command([sys.executable, "-c", source, str(release)], cwd=tmp_path, label="partial")
    assert result.returncode == 0
    assert result.stdout == "ready中done"
    assert result.stderr == "warning"
    assert "\ufffd" not in "".join(emitted)


def test_quiet_child_gets_heartbeat_without_polluting_captured_evidence(tmp_path, monkeypatch):
    release = tmp_path / "heartbeat"
    emitted = []

    def receive(text):
        emitted.append(text)
        if text.startswith("\n[WAIT]"):
            release.write_text("continue", encoding="utf-8")

    monkeypatch.setattr(progress, "write_console", receive)
    source = """
import os, sys, time
from pathlib import Path
deadline = time.monotonic() + 5
while not Path(sys.argv[1]).exists():
    if time.monotonic() > deadline:
        sys.exit(9)
    time.sleep(.01)
assert os.environ['PYTHONUNBUFFERED'] == '1'
print('1 passed')
"""
    result = progress.run_live_command(
        [sys.executable, "-c", source, str(release)], cwd=tmp_path, label="2/4 tests", heartbeat_seconds=0.05
    )
    assert result.returncode == 0
    assert result.stdout == "1 passed\n" and result.stderr == ""
    heartbeat = next(text for text in emitted if text.startswith("\n[WAIT]"))
    assert "2/4 tests" in heartbeat
    assert "elapsed=" in heartbeat and "total=" in heartbeat and "output_idle=" in heartbeat


def test_large_stdout_stderr_are_drained_and_failure_is_preserved(tmp_path, monkeypatch):
    monkeypatch.setattr(progress, "write_console", lambda text: None)
    source = "import sys; sys.stdout.write('stdout' * 20000); sys.stderr.write('stderr' * 20000); sys.exit(7)"
    result = progress.run_live_command([sys.executable, "-c", source], cwd=tmp_path, label="two pipes")
    assert result.returncode == 7
    assert result.stdout == "stdout" * 20000
    assert result.stderr == "stderr" * 20000


def test_console_failure_cleans_up_the_started_process_tree(tmp_path, monkeypatch):
    identities = tmp_path / "children.json"
    owned = []
    interrupted_at = []

    def interrupt(text):
        if "ready" in text:
            owned.extend(psutil.Process(pid) for pid in json.loads(identities.read_text(encoding="utf-8")))
            interrupted_at.append(time.monotonic())
            raise KeyboardInterrupt()

    monkeypatch.setattr(progress, "write_console", interrupt)
    source = """
import json, os, subprocess, sys, time
from pathlib import Path
child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
Path(sys.argv[1]).write_text(json.dumps([os.getpid(), child.pid]), encoding='utf-8')
print('ready', flush=True)
time.sleep(60)
"""
    try:
        with pytest.raises(KeyboardInterrupt):
            progress.run_live_command([sys.executable, "-c", source, str(identities)], cwd=tmp_path, label="cancel")
        assert time.monotonic() - interrupted_at[0] < 10
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and any(_alive(process) for process in owned):
            time.sleep(0.02)
        assert len(owned) == 2
        assert not any(_alive(process) for process in owned)
    finally:
        for process in owned:
            if _alive(process):
                process.kill()


def _alive(process):
    try:
        return process.is_running() and process.status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


@pytest.mark.parametrize("value", [0, -1, float("nan"), float("inf"), "bad"])
def test_invalid_heartbeat_is_rejected_before_starting_a_command(tmp_path, value):
    with pytest.raises(argparse.ArgumentTypeError, match="positive finite"):
        progress.run_live_command(["missing-command"], cwd=tmp_path, label="invalid", heartbeat_seconds=value)


def test_console_encoding_replaces_unrepresentable_characters():
    data = io.BytesIO()
    stream = io.TextIOWrapper(data, encoding="ascii")
    progress.write_console("text: 中文", stream=stream)
    assert data.getvalue() == b"text: ??"


def test_missing_command_is_not_reported_as_completed(tmp_path):
    with pytest.raises(OSError):
        progress.run_live_command([str(tmp_path / "missing-program")], cwd=tmp_path, label="missing")
