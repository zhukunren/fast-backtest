"""
急速回测系统 - 主入口
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
os.environ.setdefault("PLOTLY_RENDERER","browser")# 设置 plotly 默认渲染器为浏览器
# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import pandas as pd

from config import get_config
from core import get_strategy_spec, write_strategy_spec, clear_memory_outputs, set_strategy_module, create_store
from core.config_validator import validate_config
from core.run_logger import get_run_logger, log_kv
from core.run_metadata import build_run_metadata, create_run_id, write_run_metadata
from core.execution_policy import get_execution_policy
from strategies import load_strategy
from backtest import run_portfolio_backtest
from backtest.metrics import compute_max_drawdown


def clear_output_files(cfg, *, store=None) -> None:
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
    clear_memory_outputs(store=store)


def main():
    t0 = time.time()
    cfg = get_config()
    run_id = create_run_id()
    store = create_store()
    output_root = Path(cfg.paths.signal_data).parent
    run_meta_dir = output_root / "run_meta"
    logger = get_run_logger(run_id, output_root / "logs")
    try:
        policy = get_execution_policy(cfg)
        log_kv(
            logger,
            "execution_policy",
            buy_timing=policy.buy_timing,
            sell_timing=policy.sell_timing,
            shift_t1_sell=policy.shift_t1_sell,
            allow_intraday=policy.allow_intraday,
        )
    except Exception as e:
        logger.warning("execution_policy_invalid error=%s", e)

    errors, warnings = validate_config(cfg)
    for msg in warnings:
        print(f"[WARN] {msg}")
        logger.warning("config_warning: %s", msg)
    if errors:
        for msg in errors:
            print(f"[ERROR] {msg}")
            logger.error("config_error: %s", msg)
        meta = build_run_metadata(
            cfg,
            run_id=run_id,
            start_time=cfg.backtest.start_time,
            end_time=cfg.backtest.end_time,
            fast_pipeline=cfg.run.fast_pipeline,
            strategy_module=cfg.strategy.module,
            strategy_meta=None,
            extra={"status": "failed", "reason": "config_validation"},
        )
        write_run_metadata(run_meta_dir, meta, filename=f"{run_id}.json")
        return
    print(
        "[RUN] fast_pipeline=%s compute_metrics=%s build_trade_segments=%s"
        % (
            bool(cfg.run.fast_pipeline),
            bool(cfg.run.compute_metrics),
            bool(getattr(cfg.run, "build_trade_segments", False)),
        )
    )
    prefixes = ",".join(cfg.backtest.universe_prefixes)
    if not prefixes:
        prefixes = "ALL"
    logger.info(
        "run_start run_id=%s module=%s universe_prefixes=%s exclude_bj=%s exclude_st=%s",
        run_id,
        cfg.strategy.module,
        prefixes,
        cfg.backtest.exclude_bj,
        cfg.backtest.exclude_st,
    )

    # 清理输出
    if cfg.run.clear_all_tables:
        print("开始清理文件...")
        for root, dirs, files in os.walk(str(cfg.paths.repo_root)):
            for file in files:
                if file.lower().endswith(('.xlsx', '.csv')):
                    file_path = os.path.join(root, file)
                    try:
                        os.remove(file_path)
                    except FileNotFoundError:
                        # 文件已被删除，无需处理
                        pass
                    except PermissionError as e:
                        # 权限错误不能忽略
                        logger.error("permission_denied file=%s error=%s", file_path, e)
                        print(f"[WARN] 无法删除文件（权限不足）: {file_path}")
                    except Exception as e:
                        # 其他异常记录日志但继续清理
                        logger.warning("file_delete_failed file=%s error=%s", file_path, e)
        clear_memory_outputs(store=store)
        print("清理完成")
    elif cfg.run.clear_outputs:
        print("开始清理输出目录...")
        clear_output_files(cfg, store=store)

    # 加载策略
    try:
        strategy = load_strategy(cfg.strategy.module)
        set_strategy_module(strategy)
        print(f"[STRATEGY] 已加载策略: {strategy}")
    except Exception as e:
        logger.exception("strategy_load_failed module=%s", cfg.strategy.module)
        print(f"[ERROR] 无法加载策略: {e}")
        print("请检查 config.ini 的 [strategy] module 配置或 STRATEGY_MODULE 环境变量")
        meta = build_run_metadata(
            cfg,
            run_id=run_id,
            start_time=cfg.backtest.start_time,
            end_time=cfg.backtest.end_time,
            fast_pipeline=cfg.run.fast_pipeline,
            strategy_module=cfg.strategy.module,
            strategy_meta=None,
            extra={"status": "failed", "reason": f"load_strategy: {e}"},
        )
        write_run_metadata(run_meta_dir, meta, filename=f"{run_id}.json")
        return

    spec = get_strategy_spec()
    try:
        from core.strategy_spec import get_strategy_risk_config

        risk_cfg = get_strategy_risk_config()
        if risk_cfg.enabled:
            warn_dd = float(risk_cfg.warn_dd)
            danger_dd = float(risk_cfg.danger_dd)
            lock_dd = float(risk_cfg.lock_dd)
            if not (lock_dd <= danger_dd <= warn_dd <= 0):
                msg = (
                    "risk_control thresholds not ordered: "
                    f"lock={lock_dd}, danger={danger_dd}, warn={warn_dd} (expected lock<=danger<=warn<=0)"
                )
                print(f"[WARN] {msg}")
                logger.warning("risk_control_config %s", msg)
    except Exception as e:
        logger.warning("risk_control_config_invalid error=%s", e)
    print(
        f"[STRATEGY] TopN={int(spec.top_n)} "
        f"sort_spec={list(spec.sort_spec)} "
        f"portfolio={int(spec.portfolio_num_j)}x{int(spec.portfolio_num_i)}"
    )
    logger.info("strategy_loaded run_id=%s module=%s", run_id, cfg.strategy.module)
    meta = build_run_metadata(
        cfg,
        run_id=run_id,
        start_time=cfg.backtest.start_time,
        end_time=cfg.backtest.end_time,
        fast_pipeline=cfg.run.fast_pipeline,
        strategy_module=cfg.strategy.module,
        strategy_meta=spec,
        extra={"status": "running"},
    )
    write_run_metadata(run_meta_dir, meta, filename=f"{run_id}.json")

    # 执行回测
    try:
        merged_df = run_portfolio_backtest(
            cfg.backtest.start_time,
            cfg.backtest.end_time,
            trade_func=strategy.trade_function,
            fast_pipeline=cfg.run.fast_pipeline,
            logger=logger,
            run_id=run_id,
            store=store,
        )
    except Exception as e:
        logger.exception("run_portfolio_backtest_failed run_id=%s", run_id)
        meta["extra"]["status"] = "failed"
        meta["extra"]["reason"] = f"run_portfolio_backtest: {e}"
        meta["duration_sec"] = float(time.time() - t0)
        write_run_metadata(run_meta_dir, meta, filename=f"{run_id}.json")
        raise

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
        meta["result"] = {
            "final_net_value": float(final_net_value),
            "cum_return": float(final_net_value - 1),
            "max_drawdown": float(max_drawdown),
        }

    meta["duration_sec"] = float(time.time() - t0)
    meta["extra"]["status"] = "completed"
    write_run_metadata(run_meta_dir, meta, filename=f"{run_id}.json")
    logger.info("run_complete run_id=%s duration=%.2f", run_id, meta["duration_sec"])


if __name__ == '__main__':
    main()
