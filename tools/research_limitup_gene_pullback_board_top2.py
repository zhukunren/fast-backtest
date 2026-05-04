"""用途:
- 面向 `strategies.custom.limitup_gene_pullback_board_top2` 的定向研究脚本，用固定参数集跑 baseline 或 sweep。
- 输出每个变体的核心回测结果，便于快速比较参数改动对表现的影响。

用法:
- 跑参数扫描：`python tools/research_limitup_gene_pullback_board_top2.py --mode sweep`
- 仅跑基线并导出 JSON：`python tools/research_limitup_gene_pullback_board_top2.py --mode baseline --json-out output/tools/research_limitup.json`
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import config.app_config as app_config_module
from backtest.context import create_backtest_context
from backtest.engine_batch import resolve_backtest_stock_codes
from backtest.portfolio_runner import PortfolioBacktestRunner
from backtest.results import PortfolioRunResult
from config import get_config
from core.execution_policy import get_execution_policy
from core.reset_registry import reset_all
from core.strategy_runtime import clear_loaded_strategy_cache
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
from strategies import load_strategy


MODULE_NAME = "strategies.custom.limitup_gene_pullback_board_top2"
START_DATE = "20240101"
END_DATE = "20251231"
OFFSET_DAYS = 250
UNIVERSE_PREFIXES = ("000", "001", "002", "003", "300", "301", "600", "601", "603", "605", "688")
JOBLIB_TEMP_FOLDER = r"C:\Users\11705\.codex\memories\joblib_tmp"

BASELINE_PARAMS = {
    "index_code": "000001.SH",
    "index_ret20_min": -0.04,
    "index_ret60_min": -0.08,
    "board_top_n": 2,
    "board_ret1_weight": 1.0,
    "board_ret3_weight": 0.35,
    "board_intraday_weight": 0.35,
    "board_ret1_min": 0.0,
    "board_intraday_min": -0.005,
    "limitup_lookback": 40,
    "limitup_min_count": 1,
    "limitup_tol": 0.004,
    "trend_ret20_min": 0.08,
    "trend_ret60_min": 0.18,
    "pullback_from_high_min": -0.16,
    "pullback_from_high_max": -0.03,
    "near_ma5_tol": 0.028,
    "near_ma10_tol": 0.032,
    "ma20_guard_min": -0.06,
    "confirm_strength_min": 0.0,
    "confirm_close_pos_min": 0.55,
    "confirm_ret1_min": -0.01,
    "hold_days": 4,
    "take_profit_ret3": 0.10,
    "take_profit_ma5_dev": 0.06,
    "stop_loss_ret2": -0.075,
    "stop_loss_ma10_dev": -0.05,
}

VARIANTS = [
    ("baseline", {}),
    (
        "relax_confirm_board",
        {
            "confirm_close_pos_min": 0.50,
            "board_intraday_min": -0.01,
            "hold_days": 5,
            "take_profit_ret3": 0.12,
        },
    ),
    (
        "frontier_tight",
        {
            "limitup_lookback": 30,
            "pullback_from_high_max": -0.02,
            "confirm_close_pos_min": 0.60,
            "board_intraday_min": 0.0,
            "hold_days": 3,
            "take_profit_ret3": 0.08,
            "stop_loss_ret2": -0.06,
        },
    ),
    (
        "deeper_pullback",
        {
            "pullback_from_high_max": -0.04,
            "near_ma5_tol": 0.032,
            "near_ma10_tol": 0.036,
            "confirm_close_pos_min": 0.50,
            "board_intraday_min": -0.01,
        },
    ),
    (
        "frontier_balanced",
        {
            "limitup_lookback": 30,
            "pullback_from_high_max": -0.02,
            "confirm_close_pos_min": 0.50,
            "board_intraday_min": -0.01,
            "hold_days": 5,
            "take_profit_ret3": 0.10,
        },
    ),
]


def ensure_runtime_env() -> None:
    os.environ.setdefault("JOBLIB_BACKEND", "loky")
    os.environ["JOBLIB_TEMP_FOLDER"] = JOBLIB_TEMP_FOLDER
    Path(JOBLIB_TEMP_FOLDER).mkdir(parents=True, exist_ok=True)


def build_cfg():
    cfg = get_config(reload=True)
    cfg = replace(
        cfg,
        strategy=replace(cfg.strategy, module=MODULE_NAME),
        backtest=replace(
            cfg.backtest,
            start_time=START_DATE,
            end_time=END_DATE,
            offset_days=OFFSET_DAYS,
            universe_prefixes=UNIVERSE_PREFIXES,
        ),
        run=replace(
            cfg.run,
            run_mode="curve",
            fast_pipeline=True,
            plot_net_value=False,
            quiet=True,
            compute_metrics=False,
            clear_outputs=False,
            clear_all_tables=False,
            build_topn_trade_segments_report=False,
        ),
        joblib=replace(cfg.joblib, n_jobs=1),
    )
    app_config_module.replace_config_cache(cfg)
    return cfg


def prepare_runtime(cfg):
    strategy = load_strategy(MODULE_NAME)
    spec = get_strategy_spec(module=strategy)
    risk_cfg = get_strategy_risk_config(module=strategy)
    execution_policy = get_execution_policy(cfg)
    stock_code_list = tuple(resolve_backtest_stock_codes(cfg=cfg))
    return strategy, spec, risk_cfg, execution_policy, stock_code_list


def apply_params(strategy_module, params: dict[str, Any]) -> dict[str, Any]:
    merged = dict(BASELINE_PARAMS)
    merged.update(params)
    strategy_module.PARAMS.clear()
    strategy_module.PARAMS.update(merged)
    return merged


def _sum_col(df: pd.DataFrame | None, name: str) -> int:
    if df is None or df.empty or name not in df.columns:
        return 0
    return int(pd.to_numeric(df[name], errors="coerce").fillna(0).sum())


def evaluate_variant(name: str, params: dict[str, Any]) -> dict[str, Any]:
    cfg = build_cfg()
    strategy_module = importlib.import_module(MODULE_NAME)
    applied_params = apply_params(strategy_module, params)

    reset_all()
    clear_loaded_strategy_cache(module_name=MODULE_NAME)

    strategy, spec, risk_cfg, execution_policy, stock_code_list = prepare_runtime(cfg)
    ctx = create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        stock_code_list=stock_code_list,
        strategy=strategy,
    )
    runner = PortfolioBacktestRunner(
        ctx=ctx,
        start_time=cfg.backtest.start_time,
        end_time=cfg.backtest.end_time,
        trade_func=strategy.trade_function,
    )

    started_at = time.time()
    pipeline_result = runner.signal_pipeline.run(
        compute_metrics_override=False,
        build_topn_trade_segments=False,
        no_signal_warn="no_signal",
        topn_empty_warn="topn_empty",
        log_empty_info=False,
    )
    stock_results = pipeline_result.stock_results
    topn_df = pipeline_result.topn_df
    trade_days = pipeline_result.trade_days
    signal_daily_summary = pipeline_result.daily_summary_df
    pre_topn_buy_rows = _sum_col(signal_daily_summary, "signal_cnt")
    candidate_buy_rows = _sum_col(signal_daily_summary, "candidate_cnt")
    topn_buy_rows = 0 if topn_df is None else int(len(topn_df))
    signal_days = 0 if topn_df is None or topn_df.empty else int(topn_df["trade_date"].nunique())
    topn_stock_count = 0 if topn_df is None or topn_df.empty else int(topn_df["stock_code"].nunique())

    if topn_df is None or topn_df.empty or trade_days is None:
        return {
            "name": name,
            "elapsed_sec": round(time.time() - started_at, 3),
            "result": "no_signal",
            "stock_results": int(len(stock_results)),
            "pre_topn_buy_rows": pre_topn_buy_rows,
            "candidate_buy_rows": candidate_buy_rows,
            "topn_buy_rows": topn_buy_rows,
            "signal_days": signal_days,
            "topn_stock_count": topn_stock_count,
            "params": applied_params,
        }

    stage_result = runner.portfolio_stage.run(
        top10_df=topn_df,
        trade_days=trade_days,
        candidate_df=pipeline_result.candidate_df,
        price_frames=pipeline_result.price_frames,
    )
    artifacts = runner._build_artifacts(
        pipeline_result=pipeline_result,
        stage_result=stage_result,
    )
    result = PortfolioRunResult.from_data(
        mode="curve",
        data=stage_result.merged_df,
        artifacts=artifacts,
        signal_stock_count=len(stock_results),
        duration_sec=time.time() - started_at,
    )
    return {
        "name": name,
        "elapsed_sec": round(float(result.duration_sec or 0.0), 3),
        "result": "ok",
        "stock_results": int(len(stock_results)),
        "pre_topn_buy_rows": pre_topn_buy_rows,
        "candidate_buy_rows": candidate_buy_rows,
        "topn_buy_rows": topn_buy_rows,
        "signal_days": signal_days,
        "topn_stock_count": topn_stock_count,
        "final_net_value": None if result.final_net_value is None else round(float(result.final_net_value), 6),
        "cum_return": None if result.final_net_value is None else round(float(result.final_net_value - 1.0), 6),
        "max_drawdown": None if result.max_drawdown is None else round(float(result.max_drawdown), 6),
        "actual_segment_trade_count": int(result.actual_segment_trade_count),
        "actual_segment_avg_trade_return": round(float(result.actual_segment_avg_trade_return), 6),
        "actual_segment_win_rate": round(float(result.actual_segment_win_rate), 6),
        "params": applied_params,
    }


def build_variant_plan(mode: str) -> list[tuple[str, dict[str, Any]]]:
    if mode == "baseline":
        return [VARIANTS[0]]
    return list(VARIANTS)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="对 limitup_gene_pullback_board_top2 策略做基线或参数扫描研究。",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "示例:\n"
            "  python tools/research_limitup_gene_pullback_board_top2.py --mode sweep\n"
            "  python tools/research_limitup_gene_pullback_board_top2.py --mode baseline --json-out output/tools/research_limitup.json"
        ),
    )
    parser.add_argument("--mode", choices=["baseline", "sweep"], default="sweep", help="运行模式：`baseline` 只跑基线，`sweep` 跑全部变体。")
    parser.add_argument("--json-out", default="", help="可选：把所有结果写入 JSON 文件。")
    args = parser.parse_args()

    ensure_runtime_env()
    rows: list[dict[str, Any]] = []
    for name, params in build_variant_plan(args.mode):
        row = evaluate_variant(name, params)
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False))

    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
