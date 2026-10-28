"""Live command output and elapsed-time feedback for validation entrypoints."""

from __future__ import annotations

import argparse
import codecs
import io
import math
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from queue import Empty, Queue
from time import perf_counter
from typing import BinaryIO, TextIO

DEFAULT_HEARTBEAT_SECONDS = 30.0


def heartbeat_interval(value: str | float) -> float:
    try:
        seconds = float(value)
    except (TypeError, ValueError) as exc:
        raise argparse.ArgumentTypeError("heartbeat seconds must be a positive finite number") from exc
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("heartbeat seconds must be a positive finite number")
    return seconds


def elapsed_text(seconds: float) -> str:
    seconds = max(0.0, seconds)
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, remainder = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m {remainder:02d}s" if hours else f"{minutes}m {remainder:02d}s"


def write_console(value: str, *, stream: TextIO | None = None) -> None:
    target = sys.stdout if stream is None else stream
    encoding = getattr(target, "encoding", None) or "utf-8"
    target.write(value.encode(encoding, errors="replace").decode(encoding, errors="replace"))
    target.flush()


def _read_pipe(pipe: BinaryIO, channel: int, events: Queue[tuple[int, str | OSError | None]]) -> None:
    decoder = io.IncrementalNewlineDecoder(codecs.getincrementaldecoder("utf-8")(errors="replace"), translate=True)
    try:
        while chunk := pipe.read(8192):
            value = decoder.decode(chunk)
            if value:
                events.put((channel, value))
        tail = decoder.decode(b"", final=True)
        if tail:
            events.put((channel, tail))
    except OSError as exc:
        events.put((channel, exc))
    finally:
        events.put((channel, None))


def _stop_process(process: subprocess.Popen[bytes]) -> None:
    if os.name == "nt":
        import psutil

        try:
            parent = psutil.Process(process.pid)
            owned = [parent, *parent.children(recursive=True)]
        except psutil.NoSuchProcess:
            owned = []
        for child in reversed(owned):
            try:
                child.kill()
            except psutil.NoSuchProcess:
                pass
        _, alive = psutil.wait_procs(owned, timeout=5)
        if alive:
            raise OSError("validation process tree did not stop")
    else:
        try:
            getattr(os, "killpg")(process.pid, getattr(signal, "SIGKILL"))
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()
    process.wait(timeout=5)


def run_live_command(
    command: Sequence[str],
    *,
    cwd: Path | str,
    label: str,
    env: Mapping[str, str] | None = None,
    heartbeat_seconds: float = DEFAULT_HEARTBEAT_SECONDS,
    overall_started: float | None = None,
    capture_output: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Tee both pipes immediately; keep progress messages out of evidence output."""
    interval = heartbeat_interval(heartbeat_seconds)
    child_env = dict(os.environ if env is None else env)
    child_env.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONUNBUFFERED="1")
    started = perf_counter()
    total_started = started if overall_started is None else overall_started
    next_heartbeat = started + interval
    last_output = started
    events: Queue[tuple[int, str | OSError | None]] = Queue()
    output: tuple[list[str], list[str]] = ([], [])
    process = subprocess.Popen(
        list(command),
        cwd=cwd,
        env=child_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
        start_new_session=os.name != "nt",
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0,
    )
    assert process.stdout is not None and process.stderr is not None
    pipes = (process.stdout, process.stderr)
    readers = [
        threading.Thread(target=_read_pipe, args=(pipe, channel, events), daemon=True)
        for channel, pipe in enumerate(pipes)
    ]
    try:
        for reader in readers:
            reader.start()
        closed = 0
        while closed < len(pipes) or process.poll() is None:
            try:
                channel, value = events.get(timeout=min(0.1, max(0.0, next_heartbeat - perf_counter())))
            except Empty:
                value = ""
            else:
                if value is None:
                    closed += 1
                elif isinstance(value, OSError):
                    raise value
                else:
                    if capture_output:
                        output[channel].append(value)
                    write_console(value)
                    last_output = perf_counter()
            now = perf_counter()
            if now >= next_heartbeat:
                state = "running" if process.poll() is None else "draining output"
                write_console(
                    f"\n[WAIT] {label}: {state}; elapsed={elapsed_text(now - started)} "
                    f"total={elapsed_text(now - total_started)} "
                    f"output_idle={elapsed_text(now - last_output)}\n"
                )
                next_heartbeat = now + interval
        return subprocess.CompletedProcess(list(command), process.wait(), "".join(output[0]), "".join(output[1]))
    except BaseException as exc:
        try:
            _stop_process(process)
        except Exception as cleanup_error:
            exc.add_note(f"validation process cleanup failed: {cleanup_error}")
        raise
    finally:
        for reader in readers:
            if reader.ident is not None:
                reader.join(timeout=1)
        for pipe in pipes:
            pipe.close()
