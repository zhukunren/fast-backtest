"""Measure stock partition requests using the real CLI in fresh processes."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STRATEGY = "strategy_library.builtin.offline_smoke"


def measure_cli_sample(kernel_threads: int, *, strategy_module: str, timeout: int) -> dict:
    env = os.environ.copy()
    env.update(
        KERNEL_THREADS=str(kernel_threads), PARALLEL_PARTITION_THRESHOLD="50000", STRATEGY_MODULE=strategy_module
    )
    started = time.perf_counter()
    try:
        result = subprocess.run(
            [sys.executable, "main.py"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=timeout
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"error": str(exc)}
    if result.returncode:
        return {"error": f"exit={result.returncode}: {result.stderr[:200]}"}
    workers = sorted({int(value) for value in re.findall(r"effective_workers=(\d+)", result.stdout + result.stderr)})
    return {
        "wall_sec": time.perf_counter() - started,
        "effective_workers": workers,
        "phase": "fresh_process",
        "worker_observation": "logged_memory_guard" if workers else "not_reported",
    }


def run_single_benchmark(kernel_threads: int, run_num: int) -> float | None:
    """Retain the single-sample Python entrypoint and return contract."""
    sample = measure_cli_sample(kernel_threads, strategy_module=DEFAULT_STRATEGY, timeout=300)
    print(f"Run {run_num}/3: {sample}")
    return sample.get("wall_sec")


def measure_thread_configs(thread_configs, *, strategy_module: str, timeout: int) -> list[dict]:
    results = []
    for workers in thread_configs:
        samples = [measure_cli_sample(workers, strategy_module=strategy_module, timeout=timeout) for _ in range(3)]
        times = [sample["wall_sec"] for sample in samples if "wall_sec" in sample]
        print(f"requested_workers={workers}: {samples}")
        if times:
            # Preserve the historical upper-middle statistic for partial samples.
            results.append(
                {
                    "kernel_threads": workers,
                    "median_time_s": sorted(times)[len(times) // 2],
                    "times": times,
                    "samples": samples,
                }
            )
    return results


def run_benchmark(
    *,
    thread_configs=(1, 2, 4, 8, 12, 16, 24),
    strategy_module=DEFAULT_STRATEGY,
    timeout=300,
    json_out="benchmark_parallel_results.json",
) -> None:
    results = measure_thread_configs(thread_configs, strategy_module=strategy_module, timeout=timeout)
    if not results:
        print("No successful benchmark runs!")
        return
    baseline = next((row for row in results if row["kernel_threads"] == 1), results[0])["median_time_s"]
    best = min(results, key=lambda row: row["median_time_s"])
    payload = {
        "strategy_module": strategy_module,
        "baseline_time_s": baseline,
        "results": results,
        "best_config": {
            "kernel_threads": best["kernel_threads"],
            "speedup": baseline / best["median_time_s"],
            "time_s": best["median_time_s"],
        },
    }
    output = Path(json_out)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Saved {output}; fresh-process CLI timings include startup and configured I/O.")
    print("Use reported effective workers when available; requested threads do not establish parallel efficiency.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure panel stock-partition execution across kernel thread counts.")
    parser.add_argument("--threads", nargs="+", type=int, default=[1, 2, 4, 8, 12, 16, 24])
    parser.add_argument("--strategy-module", default=DEFAULT_STRATEGY)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--json-out", default="benchmark_parallel_results.json")
    args = parser.parse_args(argv)
    if args.timeout <= 0 or any(value <= 0 for value in args.threads):
        parser.error("threads and timeout must be positive")
    run_benchmark(
        thread_configs=args.threads, strategy_module=args.strategy_module, timeout=args.timeout, json_out=args.json_out
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
