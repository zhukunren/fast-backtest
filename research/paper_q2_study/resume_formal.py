"""Resume immutable outcome jobs when memory is available, logging deferred time."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    directory = ROOT / "output/paper_q2_20261028/formal"
    log = directory / "resource_waits.jsonl"
    while True:
        available = psutil.virtual_memory().available
        if available < int(1.15 * 1024**3):
            row = {
                "at_utc": datetime.now(timezone.utc).isoformat(),
                "available_memory_bytes": available,
                "status": "waiting_for_memory",
                "wait_sec": 30,
            }
            with log.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row) + "\n")
            print(json.dumps(row), flush=True)
            time.sleep(30)
            continue
        completed = subprocess.run(
            [sys.executable, "-u", "-X", "utf8", str(ROOT / "research/paper_q2_study/run_formal_outcomes.py")],
            cwd=ROOT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            check=False,
        )
        if completed.returncode != 2:
            return completed.returncode
        time.sleep(10)


if __name__ == "__main__":
    raise SystemExit(main())
