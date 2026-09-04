"""Benchmark script for parallel panel partitioning.

Measures actual speedup on multi-core machine with various n_jobs settings.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import subprocess
from pathlib import Path


def run_single_benchmark(n_jobs: int, run_num: int) -> float | None:
    """Run a single benchmark iteration."""
    print(f"  Run {run_num}/3...", end=" ", flush=True)

    # Set environment variables
    env = os.environ.copy()
    env['N_JOBS'] = str(n_jobs)
    env['PARALLEL_PARTITION_THRESHOLD'] = '50000'
    env['STRATEGY_MODULE'] = 'strategy_library.builtin.offline_smoke'

    # Run backtest as subprocess
    start = time.perf_counter()

    try:
        result = subprocess.run(
            [sys.executable, 'main.py'],
            env=env,
            capture_output=True,
            text=True,
            timeout=300,  # 5 minute timeout
        )

        elapsed = time.perf_counter() - start

        if result.returncode == 0:
            print(f"{elapsed:.2f}s")
            return elapsed
        else:
            print(f"FAILED (exit code {result.returncode})")
            if result.stderr:
                print(f"    Error: {result.stderr[:200]}")
            return None

    except subprocess.TimeoutExpired:
        print("TIMEOUT")
        return None
    except Exception as e:
        print(f"FAILED: {e}")
        return None


def run_benchmark():
    """Run comprehensive benchmark of parallel partitioning."""
    print("=" * 80)
    print("Panel Parallelization Benchmark")
    print("=" * 80)
    print()
    print("Strategy: strategy_library.builtin.offline_smoke")
    print("Threshold: 50,000 rows")
    print("Runs per config: 3")
    print()

    # Test configurations
    n_jobs_configs = [1, 2, 4, 8, 12, 16, 24]

    results = []

    for n_jobs in n_jobs_configs:
        print(f"{'=' * 80}")
        print(f"Testing n_jobs={n_jobs}")
        print(f"{'=' * 80}")

        # Run 3 times and take median
        times = []
        for run in range(1, 4):
            elapsed = run_single_benchmark(n_jobs, run)
            if elapsed is not None:
                times.append(elapsed)

        # Calculate median time
        if times:
            times_sorted = sorted(times)
            median_time = times_sorted[len(times_sorted) // 2]
            print(f"  -> Median time: {median_time:.2f}s")
            results.append({
                "n_jobs": n_jobs,
                "median_time_s": median_time,
                "times": times,
            })
        else:
            print(f"  -> All runs failed for n_jobs={n_jobs}")

        print()

    # Analysis
    print("=" * 80)
    print("BENCHMARK RESULTS")
    print("=" * 80)
    print()

    if not results:
        print("No successful benchmark runs!")
        return

    # Baseline (n_jobs=1)
    baseline = next((r for r in results if r["n_jobs"] == 1), None)

    if not baseline:
        print("Warning: No baseline (n_jobs=1) result!")
        baseline_time = results[0]["median_time_s"]
    else:
        baseline_time = baseline["median_time_s"]

    # Print results table
    print(f"{'n_jobs':<8} {'Median Time':<15} {'Speedup':<12} {'Efficiency':<12}")
    print("-" * 50)

    for r in results:
        n_jobs = r["n_jobs"]
        median = r["median_time_s"]
        speedup = baseline_time / median
        efficiency = (speedup / n_jobs) * 100

        print(f"{n_jobs:<8} {median:>10.2f}s     {speedup:>6.2f}x      {efficiency:>6.1f}%")

    print()
    print("=" * 80)
    print("ANALYSIS")
    print("=" * 80)
    print()

    # Find best configuration
    best = max(results, key=lambda r: baseline_time / r["median_time_s"])
    best_speedup = baseline_time / best["median_time_s"]

    print(f"[OK] Best configuration: n_jobs={best['n_jobs']}")
    print(f"   Speedup: {best_speedup:.2f}x")
    print(f"   Time: {best['median_time_s']:.2f}s (vs {baseline_time:.2f}s baseline)")
    print()

    # Check for optimal scaling
    if best['n_jobs'] >= 24:
        eff_24 = (best_speedup / 24) * 100
        if eff_24 > 50:
            print(f"[OK] Good scaling at 24 cores: {eff_24:.1f}% efficiency")
        else:
            print(f"[WARN] Limited scaling at 24 cores: {eff_24:.1f}% efficiency")
            print("   Consider reducing n_jobs for better efficiency")

    print()
    print("Recommendation:")
    if best_speedup > 10:
        print(f"  Use n_jobs={best['n_jobs']} for this workload (excellent speedup)")
    elif best_speedup > 5:
        print(f"  Use n_jobs={best['n_jobs']} for this workload (good speedup)")
    elif best_speedup > 2:
        print(f"  Use n_jobs={best['n_jobs']} for this workload (moderate speedup)")
    else:
        print("  Consider n_jobs=1 (limited benefit from parallelization)")

    # Save results
    import json
    output_path = Path("benchmark_parallel_results.json")
    with open(output_path, "w") as f:
        json.dump({
            "baseline_time_s": baseline_time,
            "results": results,
            "best_config": {
                "n_jobs": best["n_jobs"],
                "speedup": best_speedup,
                "time_s": best["median_time_s"],
            }
        }, f, indent=2)

    print()
    print(f"Results saved to: {output_path}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Measure panel stock-partition execution across n_jobs values."
    )
    parser.parse_args(argv)
    run_benchmark()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
