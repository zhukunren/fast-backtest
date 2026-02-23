"""
组合回测编排
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from config import get_config
from core import (
    get_strategy_spec,
    write_strategy_spec,
    get_store,
    MemoryStore,
    ExecutionContext,
    get_execution_context,
)
from core.pipeline_io import is_fast_pipeline
from core.logging_utils import log_info, log_warn, log_metric
from core.timing import StageTimer

from .engine import backtest_all_stocks
from .signal_processor import save_signal_data
from .trading_processor import build_trade_segments
from .net_value_processor import merge_net_value_from_trading_dfs, plot_net_value
from .broker_engine import run_broker_portfolio
from .metrics import compute_max_drawdown


def run_portfolio_backtest(
    start_time: str,
    end_time: str,
    trade_func: callable,
    *,
    logger=None,
    run_id: str | None = None,
    store: MemoryStore | None = None,
) -> Optional[pd.DataFrame]:
    """
    执行完整的组合回测流程

    流程:
    1. 批量单票回测
    2. TopN信号提取
    3. 滚动持仓生成
    4. 组合净值计算

    Args:
        start_time: 回测开始日期 (YYYYMMDD)
        end_time: 回测结束日期 (YYYYMMDD)
        trade_func: 交易策略函数
    Returns:
        合并后的净值DataFrame
    """
    t0 = time.time()
    cfg = get_config()
    fast_pipeline = is_fast_pipeline(cfg)
    if fast_pipeline:
        from core.global_store import require_store
        store = require_store(store, name="run_portfolio_backtest")
    else:
        store = store or get_store()
    spec = get_strategy_spec()
    execution_policy = get_execution_context(cfg).execution_policy
    ctx = get_execution_context(cfg)
    output_root = Path(cfg.paths.signal_data).parent
    timer = StageTimer(enabled=bool(cfg.run.profile_timing))

    log_info(
        f"[STRATEGY] TopN={int(spec.top_n)} "
        f"sort_spec={list(spec.sort_spec)} "
        f"portfolio={int(spec.portfolio_num_j)}x{int(spec.portfolio_num_i)}",
        logger,
    )
    if logger is not None:
        logger.info(
            "run_portfolio_backtest start run_id=%s start=%s end=%s fast=%s",
            run_id,
            start_time,
            end_time,
            fast_pipeline,
        )
        policy = execution_policy
        logger.info(
            "execution_policy buy_timing=%s sell_timing=%s shift_t1_sell=%s allow_intraday=%s",
            policy.buy_timing,
            policy.sell_timing,
            policy.shift_t1_sell,
            policy.allow_intraday,
        )

    # 记录策略参数
    Path(cfg.paths.signal_data).mkdir(parents=True, exist_ok=True)
    write_strategy_spec(Path(cfg.paths.signal_data) / "strategy_spec.json", spec)

    # Pipeline: batch backtest -> TopN -> rolling portfolio -> net value
    # 1. 批量回测（每次回测独立生成信号）
    with timer.measure("backtest_all_stocks"):
        results = backtest_all_stocks(start_time, end_time, trade_func, store=store, execution_policy=execution_policy)

    def _print_backtest_summary_stats(items: list) -> None:
        if not items:
            return
        rows = [r for r in items if isinstance(r, dict)]
        if not rows:
            return
        df_summary = pd.DataFrame(rows)
        if df_summary.empty:
            return

        log_metric("signal_stock_count", logger=logger, count=len(df_summary))

        def _sum_col(name: str) -> float:
            if name not in df_summary.columns:
                return 0.0
            return float(pd.to_numeric(df_summary[name], errors="coerce").fillna(0).sum())

        trade_cnt = _sum_col("交易笔数")
        pos_cnt = _sum_col("收益率为正的交易笔数")
        neg_cnt = _sum_col("收益率为负的交易笔数")
        zero_cnt = _sum_col("收益率为0的交易笔数")
        trade_mul = _sum_col("单笔平均收益率*交易笔数")

        if trade_cnt:
            avg_rate = trade_mul / trade_cnt
            log_metric("trade_count", logger=logger, count=int(trade_cnt))
            log_metric("avg_trade_return", logger=logger, value=f"{avg_rate:.2%}")
        else:
            log_metric("trade_count", logger=logger, count=0)
            log_metric("avg_trade_return", logger=logger, value="N/A")

        if pos_cnt or neg_cnt or zero_cnt:
            log_metric("trade_positive", logger=logger, count=int(pos_cnt))
            log_metric("trade_negative", logger=logger, count=int(neg_cnt))
            log_metric("trade_zero", logger=logger, count=int(zero_cnt))
            denom = pos_cnt + neg_cnt
            if denom:
                win_rate = pos_cnt / denom
                log_metric("win_rate", logger=logger, value=f"{win_rate * 100:.2f}%")
            else:
                log_metric("win_rate", logger=logger, value="N/A")

    if bool(cfg.run.compute_metrics):
        _print_backtest_summary_stats(results)

    def _extract_signal_codes(items: list) -> list[str]:
        codes = []
        seen = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            code_val = item.get("stock_code") or item.get("代码")
            if code_val is None:
                continue
            code = str(code_val).strip()
            if not code or code in seen:
                continue
            seen.add(code)
            codes.append(code)
        return codes

    signal_codes = _extract_signal_codes(results)
    if not signal_codes:
        log_warn("本次回测未产生任何信号，跳过后续流程", logger)
        if logger is not None:
            logger.info("no_signal run_id=%s", run_id)
        return None

    merged_df = None

    with timer.measure("save_signal_data"):
        top10_df, trade_days = save_signal_data(
            build_trade_segments=cfg.run.build_trade_segments,
            return_data=True,
            start_time=start_time,
            end_time=end_time,
            trade_func=trade_func,
            allowed_stock_codes=set(signal_codes),
            store=store,
            execution_policy=execution_policy,
            ctx=ctx,
            logger=logger,
        )

    if top10_df is None or top10_df.empty:
        log_warn("Top10 信号为空，跳过组合净值计算", logger)
        if logger is not None:
            logger.info("top10_empty run_id=%s", run_id)
        return None

    use_broker = str(getattr(cfg.portfolio, "engine", "legacy")).lower() == "broker"

    if use_broker:
        with timer.measure("broker_portfolio"):
            merged_df = run_broker_portfolio(
                top10_df,
                trade_days,
                store=store,
                logger=logger,
                run_id=run_id,
                log_dir=output_root / "logs",
            )
    else:
        with timer.measure("build_trade_segments"):
            trading_dfs = build_trade_segments(
                clear_outputs=cfg.run.clear_outputs,
                signal_df=top10_df,
                trade_days=trade_days,
                trade_func=trade_func,
                store=store,
                execution_policy=execution_policy,
                ctx=ctx,
            )
        with timer.measure("merge_net_value"):
            merged_df = merge_net_value_from_trading_dfs(
                trading_dfs,
                store=store,
                execution_policy=execution_policy,
            )

    # 打印结果
    if merged_df is not None and not merged_df.empty:
        final_net_value = merged_df['sum_net_value'].iloc[-1]
        max_drawdown = compute_max_drawdown(merged_df['sum_net_value'])

        log_info("=" * 50, logger)
        log_info(f"回测周期: {start_time} ~ {end_time}", logger)
        log_info(f"出现买入信号的股票数量: {len(results)}", logger)
        log_info(f"累计收益率: {(final_net_value-1)*100:.2f}%", logger)
        log_info(f"最大回撤: {max_drawdown*100:.2f}%", logger)
        log_info(f"总耗时: {time.time()-t0:.2f}秒", logger)
        if logger is not None:
            logger.info(
                "run_portfolio_backtest summary run_id=%s return=%.6f drawdown=%.6f duration=%.2f",
                run_id,
                final_net_value - 1,
                max_drawdown,
                time.time() - t0,
            )
        if cfg.run.plot_net_value:
            with timer.measure("plot_net_value"):
                plot_net_value(merged_df)

    if timer.enabled and timer.times:
        summary = ", ".join(timer.summary())
        log_info(f"[PROFILE] stage timings: {summary}", logger)
        if logger is not None:
            logger.info("profile_timing run_id=%s %s", run_id, summary)

    return merged_df
