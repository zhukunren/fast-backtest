"""Serial pilot outcome runs with process-tree resource sampling and retained failures."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import read_json, sha256_file, utc_now, write_json_new


def main() -> int:
    root = ROOT / "output/paper_q2_20261028"
    identities = sorted((root / "software").glob("*/paper_source_identity.json"), key=lambda p: str(p).casefold())
    core = Path(read_json(identities[0])["source_root"])
    failures = 0
    for candidate in ("p002", "p003", "p004"):
        job = root / "pilot" / "launcher" / candidate
        if (job / "attempt.json").exists():
            continue
        job.mkdir(parents=True, exist_ok=True)
        command = [
            sys.executable,
            "-X",
            "utf8",
            str(ROOT / "tools/paper_q2_study/evaluate_candidate.py"),
            "--study-root",
            str(root),
            "--source-root",
            str(core),
            "--candidate",
            candidate,
            "--data-label",
            "pilot_8_warmup2018",
            "--judge",
            str(root / "pilot/judge_astra_001/result.json"),
            "--judge",
            str(root / "pilot/judge_sol_001/result.json"),
        ]
        started_utc, started = utc_now(), time.perf_counter()
        peak = 0
        timed_out = False
        with (
            (job / "stdout.log").open("w", encoding="utf-8") as stdout,
            (job / "stderr.log").open("w", encoding="utf-8") as stderr,
        ):
            process = subprocess.Popen(
                command,
                stdout=stdout,
                stderr=stderr,
                cwd=ROOT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            while process.poll() is None:
                try:
                    parent = psutil.Process(process.pid)
                    owned = [parent, *parent.children(recursive=True)]
                    peak = max(peak, sum(item.memory_info().rss for item in owned if item.is_running()))
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
                if time.perf_counter() - started > 240:
                    timed_out = True
                    try:
                        for child in reversed(psutil.Process(process.pid).children(recursive=True)):
                            child.terminate()
                    except psutil.NoSuchProcess:
                        pass
                    process.kill()
                    process.wait(timeout=15)
                    break
                time.sleep(0.1)
        row = {
            "role": "pilot",
            "candidate": candidate,
            "started_at_utc": started_utc,
            "ended_at_utc": utc_now(),
            "command": command,
            "exit_code": process.returncode,
            "timed_out": timed_out,
            "wall_sec": time.perf_counter() - started,
            "peak_process_tree_rss_bytes": peak,
            "sampling_interval_sec": 0.1,
            "stdout_sha256": sha256_file(job / "stdout.log"),
            "stderr_sha256": sha256_file(job / "stderr.log"),
        }
        write_json_new(job / "attempt.json", row)
        failures += int(process.returncode != 0)
        measurement = root / "pilot/outcomes" / candidate / "initial/measurement.json"
        if measurement.exists():
            result = read_json(measurement)
            row["status"] = result["status"]
            row["metrics"] = result.get("metrics")
        print(json.dumps(row, ensure_ascii=False), flush=True)
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
