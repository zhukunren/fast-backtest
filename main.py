"""
急速回测系统 - 主入口
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import pandas as pd

from config import get_config
from core import get_strategy_spec, write_strategy_spec, clear_memory_outputs, set_strategy_module
from strategies import load_strategy
from backtest import run_portfolio_backtest


def compute_max_drawdown(series: pd.Series) -> float:
    """计算最大回撤率"""
    roll_max = series.cummax()
    drawdown = (series - roll_max) / roll_max
    max_drawdown = drawdown.min()
    return abs(max_drawdown)


def clear_output_files(cfg) -> None:
    """清理输出文件"""
    for p in [
        cfg.paths.signal_data,
        cfg.paths.stock_data,
        cfg.paths.trade_data,
        cfg.paths.return_date,
        cfg.paths.return_date_with_returns,
        cfg.paths.net_value_unique_date,
    ]:
        p = Path(p)
        if not p.is_dir():
            continue
        for child in sorted(p.iterdir(), key=lambda x: str(x.name).casefold()):
            if not child.is_file():
                continue
            if child.suffix.lower() not in {".csv", ".xlsx", ".xls"}:
                continue
            child.unlink()
    print("输出目录清理完成")
    clear_memory_outputs()


def main():
    t0 = time.time()
    cfg = get_config()

    # 清理输出
    if cfg.run.clear_all_tables:
        print("开始清理文件...")
        for root, dirs, files in os.walk(str(cfg.paths.repo_root)):
            for file in files:
                if file.lower().endswith(('.xlsx', '.csv')):
                    file_path = os.path.join(root, file)
                    try:
                        os.remove(file_path)
                    except:
                        pass
        clear_memory_outputs()
        print("清理完成")
    elif cfg.run.clear_outputs:
        print("开始清理输出目录...")
        clear_output_files(cfg)

    # 加载策略
    try:
        strategy = load_strategy(cfg.strategy.module)
        set_strategy_module(strategy)
        print(f"[STRATEGY] 已加载策略: {strategy}")
    except Exception as e:
        print(f"[ERROR] 无法加载策略: {e}")
        print("请检查 config.ini 的 [strategy] module 配置或 STRATEGY_MODULE 环境变量")
        return

    spec = get_strategy_spec()
    print(
        f"[STRATEGY] TopN={int(spec.top_n)} "
        f"sort_spec={list(spec.sort_spec)} "
        f"portfolio={int(spec.portfolio_num_j)}x{int(spec.portfolio_num_i)}"
    )

    # 执行回测
    merged_df = run_portfolio_backtest(
        cfg.backtest.start_time,
        cfg.backtest.end_time,
        trade_func=strategy.trade_function,
        fast_pipeline=cfg.run.fast_pipeline,
    )

    # 输出结果
    print("\n" + "=" * 50)
    print("全部任务完成")
    print(f"回测周期: {cfg.backtest.start_time} ~ {cfg.backtest.end_time}")
    print(f"回测范围: 创业板、科创板")
    print(f"总耗时: {time.time() - t0:.2f} 秒")

    if merged_df is not None and not merged_df.empty and 'sum_net_value' in merged_df.columns:
        final_net_value = merged_df['sum_net_value'].iloc[-1]
        max_drawdown = compute_max_drawdown(merged_df['sum_net_value'])
        print(f"累计收益率: {(final_net_value - 1) * 100:.2f}%")
        print(f"最大回撤: {max_drawdown * 100:.2f}%")


if __name__ == '__main__':
    main()
