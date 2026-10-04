"""CLI benchmark for the retained market-feature strategy owner."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from .benchmark_parallel import measure_thread_configs
except ImportError:
    from benchmark_parallel import measure_thread_configs


def run_benchmark_strategy() -> None:
    strategy = "codex_2021_now_star_chinext_3x2"
    measured = measure_thread_configs([1, 24], strategy_module=f"strategy_library.validated.{strategy}", timeout=600)
    if len(measured) < 2:
        print("[WARN] 测试不完整，无法对比")
        return
    descriptions = {1: "单线程基准", 24: "24线程请求（按内存保护实际启用）"}
    results = [
        {
            "config": descriptions[row["kernel_threads"]],
            "kernel_threads": row["kernel_threads"],
            "median_time": row["median_time_s"],
            "times": row["times"],
            "samples": row["samples"],
        }
        for row in measured
    ]
    payload = {
        "strategy": strategy,
        "note": "market_features=True, stock-feature partitioning with full-panel market stage",
        "results": results,
    }
    output = Path("benchmark_codex_strategy_results.json")
    output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"结果已保存到: {output}")
    print("独立进程耗时包含启动与配置中的 I/O；实际 worker 以日志观测为准。")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark stock-feature partitioning for the canonical market-feature strategy."
    )
    parser.parse_args(argv)
    run_benchmark_strategy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
