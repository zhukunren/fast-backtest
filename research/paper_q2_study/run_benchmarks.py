"""Serial, interleaved native baselines; pilot parity precedes the frozen series."""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study import recorded_source_name, recorded_source_path
from tools.paper_q2_study.benchmark_fixture import prepare_case
from tools.paper_q2_study.common import read_json, sha256_file, utc_now, write_json_new
from tools.paper_q2_study.run_formal_outcomes import measured_process

METHODS = ("jshs", "backtrader", "vectorbt_numba", "vectorbt_rust")
CASES = ((64, 252), (64, 756), (256, 756))


def ensure_no_other_study_worker() -> None:
    for process in psutil.process_iter(["pid", "name"]):
        if process.pid == os.getpid() or "python" not in process.info["name"].lower():
            continue
        try:
            command = " ".join(process.cmdline())
            if "evaluate_formal.py" in command or "resume_formal.py" in command:
                raise RuntimeError("financial-cohort measurement is still active; do not overlap benchmarks")
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue


def run_one(root: Path, folder: Path, output: Path, method: str) -> dict:
    record_path = output / "worker/measurement.json"
    if record_path.exists():
        return read_json(record_path)
    while psutil.virtual_memory().available < int(1.15 * 1024**3):
        row = {
            "at_utc": utc_now(),
            "status": "waiting_for_memory",
            "case": folder.name,
            "method": method,
            "available_memory_bytes": psutil.virtual_memory().available,
            "wait_sec": 30,
        }
        with (root / "benchmarks/resource_waits.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
        print(json.dumps(row), flush=True)
        time.sleep(30)
    command = [
        sys.executable,
        "-X",
        "utf8",
        str(ROOT / "research/paper_q2_study/benchmark_worker.py"),
        "--method",
        method,
        "--fixture",
        str(folder),
        "--output",
        str(output / "worker"),
    ]
    measured_process(command, output / "process", 600)
    if not record_path.exists():
        raise RuntimeError(f"worker did not write measurement: {output}")
    record = read_json(record_path)
    print(
        json.dumps(
            {
                "case": folder.name,
                "method": method,
                "status": record["status"],
                "runs": record["runs"],
                "error": record.get("error"),
            }
        ),
        flush=True,
    )
    return record


def freeze_plan(root: Path, pilot: str) -> dict:
    target = root / "benchmarks/protocol_v2.json"
    if target.exists():
        plan = read_json(target)
        for path, identity in plan["code_sha256"].items():
            if sha256_file(recorded_source_path(ROOT, path)) != identity:
                raise ValueError("formal benchmark implementation changed")
        return plan
    for method in METHODS:
        record = read_json(root / "benchmarks/pilot" / pilot / method / "worker/measurement.json")
        if record["status"] != "completed" or not all(all(run["exact"].values()) for run in record["runs"]):
            raise ValueError("pilot parity must pass for every native implementation")
    fixtures = []
    for stocks, days in CASES:
        folder = prepare_case(root, stocks, days)
        fixtures.append(
            {
                "stocks": stocks,
                "days": days,
                "directory": str(folder),
                "files": {
                    path.name: sha256_file(path)
                    for path in sorted(folder.iterdir(), key=lambda path: path.name.casefold())
                    if path.is_file()
                },
            }
        )
    jobs = []
    for repeat in range(3):
        cases = fixtures if repeat % 2 == 0 else list(reversed(fixtures))
        for case_number, fixture in enumerate(cases):
            offset = (repeat + case_number) % len(METHODS)
            for method in METHODS[offset:] + METHODS[:offset]:
                jobs.append({"repeat": repeat + 1, "method": method, "fixture": fixture["directory"]})
    dependencies = root / "baseline_deps"
    plan = {
        "schema_version": 1,
        "series": "formal_v2",
        "previous_series": "formal_v1 timings excluded by formal_v1_invalidation.json; financial-cohort data unchanged",
        "frozen_at_utc": utc_now(),
        "role": "formal_synthetic_accounting_comparison",
        "pilot": pilot,
        "methods": list(METHODS),
        "fixtures": fixtures,
        "jobs": jobs,
        "repetitions": 3,
        "clock": "worker setup and each native pipeline measured separately; outer process includes all four evaluations and evidence checks",
        "cache": "new empty NUMBA_CACHE_DIR for each process, then first/warm/changed/warm-changed in that process; operating-system page cache is not flushed",
        "change": "rotation period 42 to 43; source update for JSHS, native parameter update for baseline adapters",
        "semantic_scope": "zero costs, one shared-cash position, 100-unit lots, next-open execution using previous-close decisions, no blocked fills, close marking; no full-market parity claim",
        "account_oracle": "exact dates, cash, equity, per-asset holdings and ordered fills; binary-representable 1/8 prices",
        "minimum_available_memory_bytes": 1024**3,
        "timeout_sec": 600,
        "machine": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "python": sys.version,
            "logical_cpus": psutil.cpu_count(),
            "physical_cpus": psutil.cpu_count(logical=False),
            "total_memory_bytes": psutil.virtual_memory().total,
        },
        "code_sha256": {
            recorded_source_name(path, ROOT): sha256_file(path)
            for path in [
                ROOT / "research/paper_q2_study/benchmark_fixture.py",
                ROOT / "research/paper_q2_study/benchmark_worker.py",
                Path(__file__),
            ]
        },
        "dependency_metadata_sha256": {
            str(path.relative_to(dependencies)).replace("\\", "/"): sha256_file(path)
            for path in sorted(dependencies.glob("*.dist-info/METADATA"), key=lambda path: str(path).casefold())
        },
        "limitations": [
            "Single shared Windows workstation; CPU frequency and operating-system scheduling are not pinned",
            "The synthetic common subset is smaller than the production account semantics",
            "Three process repetitions per scenario; descriptive distributions, not broad platform superiority",
        ],
    }
    write_json_new(target, plan)
    return plan


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("pilot", "formal"))
    parser.add_argument("--pilot-id", default="v1")
    parser.add_argument("--method", choices=METHODS)
    args = parser.parse_args()
    ensure_no_other_study_worker()
    root = ROOT / "output/paper_q2_20261028"
    if args.phase == "pilot":
        folder = prepare_case(root, 1, 84)
        methods = (args.method,) if args.method else METHODS
        for method in methods:
            record = run_one(root, folder, root / "benchmarks/pilot" / args.pilot_id / method, method)
            if record["status"] != "completed":
                return 1
        return 0
    plan = freeze_plan(root, args.pilot_id)
    for job in plan["jobs"]:
        folder = Path(job["fixture"])
        output = root / "benchmarks/formal_v2" / folder.name / f"repeat_{job['repeat']:02}" / job["method"]
        record = run_one(root, folder, output, job["method"])
        if record["status"] != "completed":
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
