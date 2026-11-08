"""Run sandbox experiments through the existing parent-EOF owning worker."""

import json
import os
import subprocess
import sys
import time

from web.codex_sdk_process import ROOT, worker_tree_rss
from web.library_worker_process import terminate_worker_tree


def run_experiment_process(directory, command, settings, *, checkpoint, cleanup):
    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NO_WINDOW
    process: subprocess.Popen[bytes] | None = None
    try:
        with (directory / "experiment.log").open("wb") as log:
            process = subprocess.Popen(
                [sys.executable, "-m", "web.codex_backtest_worker"],
                cwd=ROOT,
                stdin=subprocess.PIPE,
                stdout=log,
                stderr=log,
                text=False,
                creationflags=creationflags,
                start_new_session=os.name != "nt",
            )
            if process.stdin is None:
                raise RuntimeError("experiment worker pipe unavailable")
            process.stdin.write((json.dumps(command) + "\n").encode("utf-8"))
            process.stdin.flush()
            deadline = time.monotonic() + min(settings.timeout_sec, 60) + 10
            while process.poll() is None:
                checkpoint()
                if time.monotonic() >= deadline:
                    raise TimeoutError("experiment worker timed out")
                rss = worker_tree_rss(process)
                if rss is not None and rss > settings.memory_bytes:
                    raise MemoryError("experiment worker exceeded memory budget")
                time.sleep(0.1)
            checkpoint()
            if process.returncode != 0:
                raise RuntimeError("isolated experiment failed")
            with (directory / "experiment.json").open("rb") as result:
                encoded = result.read(128 * 1024 + 1)
            if len(encoded) > 128 * 1024:
                raise ValueError("experiment result exceeds limit")
            decoded = json.loads(encoded)
            if type(decoded) is not dict:
                raise ValueError("invalid experiment result")
            return decoded
    finally:
        try:
            if process is not None:
                terminate_worker_tree(process)
                if process.stdin is not None:
                    try:
                        process.stdin.close()
                    except OSError:
                        pass
        finally:
            cleanup()
