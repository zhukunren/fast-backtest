"""Separate process-order and garbage-collection diagnostics after timing repeats."""

from __future__ import annotations

import argparse
import gc
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STUDY = ROOT / "output/paper_q2_20261028"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import read_json, sha256_file, utc_now, write_json_new

SEQUENCES = {"reversed": [43, 43, 42, 42], "unchanged": [42, 42, 42, 42], "pre_collect": [42, 42, 42, 42]}


def worker(name):
    import psutil

    if psutil.virtual_memory().available < 1024**3:
        raise RuntimeError("at least 1 GiB available memory required")
    sys.path.append(str(STUDY / "baseline_deps"))
    import numpy as np
    import pandas as pd

    from tools.paper_q2_study.benchmark_worker import backtrader_adapter

    fixture = STUDY / "benchmarks/fixtures/s64_d252"
    frame = pd.read_parquet(fixture / "stock_daily.parquet").sort_values(["stock_code", "trade_date"], kind="mergesort")
    codes = read_json(fixture / "fixture.json")["codes"]
    evaluate = backtrader_adapter(frame, codes)
    collected = {"seconds": 0.0, "cycles": 0}
    began = {}

    def on_gc(phase, info):
        generation = info["generation"]
        if phase == "start":
            began[generation] = time.perf_counter()
        elif generation in began:
            collected["seconds"] += time.perf_counter() - began.pop(generation)
            collected["cycles"] += 1

    gc.callbacks.append(on_gc)
    rows = []
    for ordinal, period in enumerate(SEQUENCES[name], start=1):
        pre_gc_sec = 0.0
        if name == "pre_collect":
            start = time.perf_counter()
            gc.collect()
            pre_gc_sec = time.perf_counter() - start
        collected.update(seconds=0.0, cycles=0)
        cpu, wall = time.process_time(), time.perf_counter()
        actual, _ = evaluate(period, f"ordinal_{ordinal}")
        elapsed, cpu_sec = time.perf_counter() - wall, time.process_time() - cpu
        gc_sec, cycles = collected["seconds"], collected["cycles"]
        expected = read_json(fixture / f"oracle_p{period}.json")
        exact = {
            key: bool(np.array_equal(np.asarray(actual[key]), np.asarray(expected[key])))
            for key in ("cash", "equity", "positions")
        }
        exact.update(dates=actual["dates"] == expected["dates"], fills=actual["fills"] == expected["fills"])
        if not all(exact.values()):
            raise ValueError("diagnostic parity failed")
        rows.append(
            {
                "ordinal": ordinal,
                "period": period,
                "wall_sec": elapsed,
                "cpu_sec": cpu_sec,
                "gc_inside_sec": gc_sec,
                "gc_inside_cycles": cycles,
                "pre_gc_sec": pre_gc_sec,
                "inclusive_with_pre_gc_sec": elapsed + pre_gc_sec,
                "exact": exact,
            }
        )
        del actual
    gc.callbacks.remove(on_gc)
    output = STUDY / "revision01/backtrader_probe" / f"{name}.json"
    write_json_new(
        output,
        {
            "role": "post_hoc_order_and_gc_probe",
            "sequence": name,
            "runs": rows,
            "script_sha256": sha256_file(Path(__file__)),
            "created_at_utc": utc_now(),
        },
    )
    print(json.dumps({"sequence": name, "runs": rows}), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sequence", choices=tuple(SEQUENCES))
    args = parser.parse_args()
    if args.sequence:
        worker(args.sequence)
        return 0
    root = STUDY / "revision01/backtrader_probe"
    root.mkdir(exist_ok=True)
    plan_path = root / "plan.json"
    if not plan_path.exists():
        write_json_new(
            plan_path,
            {
                "role": "post_hoc_followup_to_repeated_anomaly",
                "created_at_utc": utc_now(),
                "sequences": SEQUENCES,
                "repetitions": "one process per diagnostic, not inferential replication",
                "changes": "same adapter; GC observer in all runs; explicit pre-evaluation collect in one sequence, charged separately",
                "script_sha256": sha256_file(Path(__file__)),
            },
        )
    else:
        if read_json(plan_path)["script_sha256"] != sha256_file(Path(__file__)):
            raise ValueError("probe implementation changed")
    for name in SEQUENCES:
        if (root / f"{name}.json").exists():
            continue
        process = subprocess.run(
            [sys.executable, "-X", "utf8", str(Path(__file__)), "--sequence", name],
            cwd=ROOT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            check=False,
        )
        if process.returncode:
            return process.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
