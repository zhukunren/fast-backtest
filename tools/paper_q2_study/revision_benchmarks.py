"""Freeze and run five randomized process repetitions for the two timing anomalies."""

from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import read_json, sha256_file, utc_now, write_json_new
from tools.paper_q2_study.run_benchmarks import METHODS, ensure_no_other_study_worker
from tools.paper_q2_study.run_formal_outcomes import measured_process


def main():
    study = ROOT / "output/paper_q2_20261028"
    destination = study / "revision01/benchmarks"
    destination.mkdir(parents=True, exist_ok=True)
    plan_path = destination / "plan.json"
    scripts = ["benchmark_worker.py", "revision_benchmark_worker.py", "revision_benchmarks.py", "benchmark_fixture.py"]
    identities = {name: sha256_file(Path(__file__).parent / name) for name in scripts}
    if plan_path.exists():
        plan = read_json(plan_path)
        if plan["implementation_sha256"] != identities:
            raise ValueError("diagnostic series implementation changed")
    else:
        rng = random.Random(20261030)
        jobs = []
        for repeat in range(1, 6):
            cases = ["s64_d252", "s64_d756"]
            rng.shuffle(cases)
            for case in cases:
                methods = list(METHODS)
                rng.shuffle(methods)
                jobs.extend({"case": case, "repeat": repeat, "method": method} for method in methods)
        plan = {
            "role": "post_hoc_timing_diagnostic",
            "frozen_at_utc": utc_now(),
            "seed": 20261030,
            "repetitions_per_method_case": 5,
            "jobs": jobs,
            "implementation_sha256": identities,
            "original_formal_v2_retained": True,
            "cache": "same fresh process NUMBA_CACHE_DIR boundary as formal_v2",
            "timing": "unchanged adapter plus process CPU and Backtrader native-run timers",
            "worker_limit_sec": 600,
            "minimum_available_memory_bytes": int(1.15 * 1024**3),
            "hypothesis": "locate original repeated-versus-changed timing anomaly; descriptive, not a causal attribution of historical contention",
            "fixture_hashes": {
                case: sha256_file(study / "benchmarks/fixtures" / case / "stock_daily.parquet")
                for case in ["s64_d252", "s64_d756"]
            },
        }
        write_json_new(plan_path, plan)
    for i, job in enumerate(plan["jobs"]):
        output = destination / job["case"] / f"repeat_{job['repeat']:02}" / job["method"]
        completed = output / "worker/measurement.json"
        if completed.exists():
            if read_json(completed)["status"] != "completed":
                raise RuntimeError("preserved diagnostic failure requires a new attempt directory")
            continue
        ensure_no_other_study_worker()
        while psutil.virtual_memory().available < plan["minimum_available_memory_bytes"]:
            row = {
                "at_utc": utc_now(),
                "job": job,
                "status": "waiting_for_memory",
                "available_bytes": psutil.virtual_memory().available,
            }
            with (destination / "resource_waits.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            print(json.dumps(row), flush=True)
            time.sleep(30)
        command = [
            sys.executable,
            "-X",
            "utf8",
            str(Path(__file__).with_name("revision_benchmark_worker.py")),
            "--method",
            job["method"],
            "--fixture",
            str(study / "benchmarks/fixtures" / job["case"]),
            "--output",
            str(output / "worker"),
        ]
        measured_process(command, output / "process", plan["worker_limit_sec"])
        record = read_json(completed)
        if record["status"] != "completed" or not all(all(x["exact"].values()) for x in record["runs"]):
            raise RuntimeError(f"diagnostic failed: {job}")
        print(
            json.dumps(
                {
                    "completed": i + 1,
                    "total": len(plan["jobs"]),
                    **job,
                    "wall_sec": [round(x["wall_sec"], 3) for x in record["runs"]],
                }
            ),
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
