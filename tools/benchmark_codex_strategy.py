"""Benchmark specific strategy: codex_2021_now_star_chinext_3x2.py

This strategy uses market_features.  The feature stage may be partitioned by
stock, while market ranks and signal generation remain on the full panel.
The benchmark compares the resulting end-to-end timings.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import subprocess
from pathlib import Path


def run_benchmark_strategy():
    """Benchmark the codex_2021_now_star_chinext_3x2 strategy."""
    print("=" * 80)
    print("Strategy-Specific Benchmark: codex_2021_now_star_chinext_3x2")
    print("=" * 80)
    print()

    strategy = "codex_2021_now_star_chinext_3x2"
    strategy_module = "strategy_library.validated.codex_2021_now_star_chinext_3x2"

    print(f"Strategy: {strategy}")
    print("Note: This strategy uses market_features = True")
    print("      Stock-local features may run in parallel; market stages stay full-panel")
    print()

    # Test with different kernel thread counts to measure stock-feature partitioning.  The
    # market stage remains on the merged full panel and memory guards may lower
    # the actual worker count.
    configs = [
        {"kernel_threads": 1, "desc": "单线程基准"},
        {"kernel_threads": 24, "desc": "24线程请求（按内存保护实际启用）"},
    ]

    results = []

    for config in configs:
        kernel_threads = config["kernel_threads"]
        desc = config["desc"]

        print("=" * 80)
        print(f"测试配置: {desc} (kernel_threads={kernel_threads})")
        print("=" * 80)

        # Set environment
        env = os.environ.copy()
        env['KERNEL_THREADS'] = str(kernel_threads)
        env['PARALLEL_PARTITION_THRESHOLD'] = '50000'
        env['STRATEGY_MODULE'] = strategy_module

        # Run 3 times
        times = []
        for run in range(1, 4):
            print(f"  运行 {run}/3...", end=" ", flush=True)
            start = time.perf_counter()

            try:
                result = subprocess.run(
                    [sys.executable, 'main.py'],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=600,  # 10 minute timeout
                )

                elapsed = time.perf_counter() - start

                if result.returncode == 0:
                    times.append(elapsed)
                    print(f"{elapsed:.2f}s [OK]")
                else:
                    print(f"失败 (exit code {result.returncode})")
                    if result.stderr:
                        print(f"    错误: {result.stderr[:200]}")

            except subprocess.TimeoutExpired:
                print("超时")
            except Exception as e:
                print(f"失败: {e}")

        # Calculate median
        if times:
            times_sorted = sorted(times)
            median = times_sorted[len(times_sorted) // 2]
            print(f"  -> 中位时间: {median:.2f}s")
            results.append({
                "config": desc,
                "kernel_threads": kernel_threads,
                "median_time": median,
                "times": times,
            })
        else:
            print("  -> 所有运行失败")

        print()

    # Analysis
    print("=" * 80)
    print("测试结果")
    print("=" * 80)
    print()

    if len(results) < 2:
        print("[WARN] 测试不完整，无法对比")
        return

    baseline = results[0]
    parallel = results[1]

    print(f"{'配置':<30} {'中位时间':<15} {'备注'}")
    print("-" * 70)
    print(f"{baseline['config']:<30} {baseline['median_time']:>10.2f}s     基准")
    print(f"{parallel['config']:<30} {parallel['median_time']:>10.2f}s     ", end="")

    # Compare
    if abs(parallel['median_time'] - baseline['median_time']) < 2:
        print("几乎相同（符合预期）")
        print()
        print("[INFO] 结果接近，未观察到明显加速")
        print("   - 可能是 worker 启动、序列化或内存带宽开销")
        print("   - 请以逐列、逐信号和最终财务结果等价测试为准")
    elif parallel['median_time'] < baseline['median_time']:
        speedup = baseline['median_time'] / parallel['median_time']
        print(f"加速 {speedup:.2f}x")
        print()
        print("[OK] 股票特征分区并行产生了实际加速")
        print("   - 全 panel 市场聚合与信号阶段仍在主进程执行")
    else:
        print(f"变慢 {parallel['median_time'] / baseline['median_time']:.2f}x")
        print()
        print("[WARN] 并行配置出现性能退化")
        print("   - 可能是并行化开销、内存压力或系统资源争用")

    print()
    print("=" * 80)
    print("策略特征分析")
    print("=" * 80)
    print()
    print("该策略特点：")
    print("  - 使用 market_features（市场特征）")
    print("  - 需要全局横截面统计（market_rank_specs）")
    print("  - 涉及 5 个市场聚合指标（market_aggregate_specs）")
    print("  - 当前实现：股票特征可按完整股票历史分区并行")
    print("  - 市场聚合、排名、横截面变换和信号阶段在完整 panel 上执行")
    print()
    print("为什么不能把整个流程拆到 worker？")
    print("  - market_features 需要每天看到所有股票")
    print("  - 日期分区会截断 rolling/shift 历史或改变组合顺序")
    print("  - 因此 worker 只计算股票内特征，完整 panel 阶段留在主进程")
    print()
    print("运行建议：")
    print("  - 先用 kernel_threads=1 固定结果，再从 2 或 4 开始测量")
    print("  - 只有在内存充足且实测收益明确时才提高到 24")
    print("  - 注意大 panel 的内存保护可能自动降低 worker 数")

    print()
    print("=" * 80)
    print("性能优化建议")
    print("=" * 80)
    print()
    print("对于这个策略，最佳优化方式是：")
    print()
    print("1. 参数优化（强烈推荐）：")
    print("   - 网格搜索不同参数组合")
    print("   - 每个参数组合独立运行")
    print("   - 预期 20-24x 加速")
    print()
    print("2. 多策略对比：")
    print("   - 与其他策略并行回测")
    print("   - 预期 15-20x 加速")
    print()
    print("3. 单次大 panel 回测：")
    print("   - 只并行股票内特征/信号计算，组合与 broker 保持顺序")
    print("   - 先做 kernel_threads=1 与 2/4 的逐列和财务结果对比")

    # Save results
    import json
    output_path = Path("benchmark_codex_strategy_results.json")
    with open(output_path, "w", encoding='utf-8') as f:
        json.dump({
            "strategy": strategy,
            "note": "market_features=True, stock-feature partitioning with full-panel market stage",
            "results": results,
        }, f, indent=2, ensure_ascii=False)

    print()
    print(f"结果已保存到: {output_path}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark stock-feature partitioning for the canonical market-feature strategy."
    )
    parser.parse_args(argv)
    run_benchmark_strategy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
