"""
Batch backtest orchestration.
"""
from __future__ import annotations

import os
import sys

import pandas as pd

from core.exceptions import ConfigurationError
from core.logging import log_info, log_warn
from core.output_utils import is_fast_pipeline, should_write_outputs
from core.shared_price_cache import SharedPriceFrameCache
from data import compute_trade_date_offset, preload_ohlcv_frames

from .joblib_backend import classify_joblib_backend_error
from .engine_batch_support import (
    _backtest_stock_code_list,
    _build_batch_plan,
    _load_stock_industry_map,
    _should_attach_industry_to_signals,
    adapt_batch_price_cache,
    build_backtest_universe_df,
    resolve_backtest_stock_codes,
)
from .engine_batch_worker import (
    _WorkerSharedPriceCacheProxy,
    _build_parallel_worker_cfg,
    _ensure_batch_worker_runtime,
    _init_batch_worker,
    _run_batch_single_stock,
    _run_batch_single_stock_worker,
    _worker_df_cache_limit,
)
from .market_rank import build_market_rank_store, market_rank_enabled
from .results import BatchBacktestResult


def _unique_warmup_shortfalls(*groups: list[object]) -> list[dict]:
    uniq: dict[str, dict] = {}
    for group in groups:
        for item in group:
            if not isinstance(item, dict):
                continue
            info = item.get("_warmup_shortfall")
            if not info:
                continue
            code = str(info.get("stock_code") or "")
            if not code:
                code = f"UNKNOWN_{len(uniq)}"
            uniq[code] = info
    return list(uniq.values())


def _run_parallel_results_with_fallback(
    backend_policy,
    *,
    run_parallel_results,
    run_serial_results,
):
    fallback_backends = tuple(backend_policy.fallback_backends or ())
    if not fallback_backends:
        return run_serial_results()

    for index, backend_name in enumerate(fallback_backends):
        try:
            return run_parallel_results(backend_name)
        except Exception as exc:
            backend_error = classify_joblib_backend_error(backend_name, exc)
            if not backend_error.is_recoverable:
                raise
            remaining_backends = fallback_backends[index + 1:]
            if backend_name == "loky":
                if "threading" in remaining_backends:
                    log_warn(
                        f"Joblib loky 初始化失败 ({backend_error.error_type})，"
                        f"尝试回退 threading backend: {exc}"
                    )
                    continue
                log_warn(
                    f"Joblib loky 初始化失败 ({backend_error.error_type})，"
                    f"尝试回退 threading backend: {exc}"
                )
                if backend_policy.fallback_guard_message:
                    log_warn(
                        f"Joblib loky 初始化失败后禁止回退 threading: "
                        f"{backend_policy.fallback_guard_message}"
                    )
                else:
                    log_warn(f"Joblib loky 初始化失败，已回退串行模式: {exc}")
                return run_serial_results()
            log_warn(f"Joblib {backend_name} 初始化失败 ({backend_error.error_type})，已回退串行模式: {exc}")
            return run_serial_results()

    return run_serial_results()


def _build_loky_parallel_kwargs(
    *,
    start_time: str,
    end_time: str,
    compute_metrics: bool,
    fast_pipeline: bool,
    execution_policy,
    resolved_window,
    worker_cfg,
    price_cache: object | None,
    shared_worker_df_cache_limit: int | None,
    stock_industry_map,
    market_rank_store: object | None,
) -> dict[str, object]:
    return {
        "inner_max_num_threads": 1,
        "initializer": _init_batch_worker,
        "initargs": (
            start_time,
            end_time,
            None,
            compute_metrics,
            fast_pipeline,
            True,
            execution_policy,
            resolved_window,
            True,
            False,
            worker_cfg,
            price_cache,
            shared_worker_df_cache_limit,
            stock_industry_map,
            market_rank_store,
        ),
    }


def _build_single_stock_run_kwargs(
    *,
    compute_metrics: bool,
    fast_pipeline: bool,
    execution_policy,
    resolved_window,
    strategy_module_name: str | None,
    cfg,
    worker_spec,
    price_cache: object | None,
    stock_industry_map,
    market_rank_store: object | None,
) -> dict[str, object]:
    return {
        "compute_metrics": compute_metrics,
        "return_payload": fast_pipeline,
        "return_status": True,
        "execution_policy": execution_policy,
        "resolved_window": resolved_window,
        "strategy_module_name": strategy_module_name,
        "aggregate_t1_stats": True,
        "offset_clamp_log": False,
        "cfg": cfg,
        "spec": worker_spec,
        "price_cache": price_cache,
        "stock_industry_map": stock_industry_map,
        "market_rank_store": market_rank_store,
    }


def run_backtest_all_stocks(
    start_time: str,
    end_time: str,
    trade_func: callable,
    *,
    execution_policy=None,
    compute_metrics_override: bool | None = None,
    ctx,
) -> BatchBacktestResult:
    """
    批量回测所有股票。
    """
    if ctx is None:
        raise ConfigurationError("run_backtest_all_stocks 需要显式传入 ctx。")
    cfg = ctx.cfg
    fast_pipeline = is_fast_pipeline(cfg)
    write_outputs = should_write_outputs(cfg)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    resolved_window: tuple[str, str, pd.Timestamp | None, pd.Timestamp | None] | None = None
    if offset_days > 0:
        try:
            start_time_read, end_time_read = compute_trade_date_offset(
                start_time,
                end_time,
                offset_days,
                cfg=cfg,
                exchange=cfg.tushare.exchange,
                cal_start=cfg.tushare.trade_cal_start,
                cal_end=cfg.tushare.trade_cal_end,
                allow_clamp=True,
                stock_code="ALL",
                offset_clamp_log=False,
            )
            start_eval = pd.to_datetime(start_time, format="%Y%m%d", errors="raise").normalize()
            end_eval = pd.to_datetime(end_time, format="%Y%m%d", errors="raise").normalize()
            resolved_window = (start_time_read, end_time_read, start_eval, end_eval)
        except Exception as exc:
            raise ConfigurationError(f"offset_days 总览计算失败: {exc}") from exc

    universe_df: pd.DataFrame | None = None
    if getattr(ctx, "stock_code_list", None) is not None:
        stock_code_list = list(ctx.stock_code_list)
    else:
        universe_df = build_backtest_universe_df(cfg=cfg)
        stock_code_list = _backtest_stock_code_list(universe_df)
    price_cache = adapt_batch_price_cache(getattr(ctx, "price_cache", None))
    stock_industry_map = None
    if _should_attach_industry_to_signals(cfg):
        stock_industry_map = _load_stock_industry_map(
            cfg=cfg,
            stock_code_list=stock_code_list,
            universe_df=universe_df,
        )

    compute_metrics = cfg.run.compute_metrics if compute_metrics_override is None else compute_metrics_override
    if execution_policy is None:
        execution_policy = ctx.execution_policy
    batch_plan = _build_batch_plan(
        stock_code_list=stock_code_list,
        n_jobs=int(cfg.joblib.n_jobs or 1),
        batch_size=cfg.joblib.batch_size,
        backend_mode=os.environ.get("JOBLIB_BACKEND"),
        price_cache=price_cache,
    )
    stock_code_list = list(batch_plan.stock_code_list)
    n_jobs = batch_plan.n_jobs
    batch_size = batch_plan.batch_size
    strategy_module_name = str(cfg.strategy.module)
    worker_spec = ctx.spec
    serial_strategy = getattr(ctx, "strategy", None)
    market_rank_store = None
    rank_precompute_cache = None
    owned_shared_cache = None
    if market_rank_enabled(worker_spec):
        if serial_strategy is None:
            raise ConfigurationError("use_market_rank=True 时，run context 必须提供 strategy。")
        market_rank_start_read = resolved_window[0] if resolved_window is not None else start_time
        market_rank_end_read = resolved_window[1] if resolved_window is not None else end_time
        if price_cache is None:
            owned_shared_cache = SharedPriceFrameCache.from_mysql(
                stock_code_list,
                start_date=market_rank_start_read,
                end_date=market_rank_end_read,
                cfg=cfg,
                allow_missing=True,
                progress_desc="MarketRank preload",
                show_progress=not bool(cfg.run.quiet),
            )
            price_cache = adapt_batch_price_cache(owned_shared_cache)
            batch_plan = _build_batch_plan(
                stock_code_list=stock_code_list,
                n_jobs=int(cfg.joblib.n_jobs or 1),
                batch_size=cfg.joblib.batch_size,
                backend_mode=os.environ.get("JOBLIB_BACKEND"),
                price_cache=price_cache,
            )
            stock_code_list = list(batch_plan.stock_code_list)
            n_jobs = batch_plan.n_jobs
            batch_size = batch_plan.batch_size
        else:
            rank_precompute_cache = price_cache
        market_rank_store = build_market_rank_store(
            stock_code_list=stock_code_list,
            start_time_read=market_rank_start_read,
            end_time_read=market_rank_end_read,
            strategy=serial_strategy,
            spec=worker_spec,
            cfg=cfg,
            price_cache=rank_precompute_cache if rank_precompute_cache is not None else price_cache,
        )
    single_stock_run_kwargs = _build_single_stock_run_kwargs(
        compute_metrics=compute_metrics,
        fast_pipeline=fast_pipeline,
        execution_policy=execution_policy,
        resolved_window=resolved_window,
        strategy_module_name=strategy_module_name,
        cfg=cfg,
        worker_spec=worker_spec,
        price_cache=price_cache,
        stock_industry_map=stock_industry_map,
        market_rank_store=market_rank_store,
    )

    skip_items = []
    all_results = []
    signal_frames: dict[str, pd.DataFrame] = {}
    price_frames: dict[str, pd.DataFrame] = {}
    t1_total_shift = 0
    t1_total_fail = 0
    t1_stock_cnt = 0

    def _collect_t1(summary: object) -> None:
        nonlocal t1_total_shift, t1_total_fail, t1_stock_cnt
        if not isinstance(summary, dict):
            return
        shift = int(summary.pop("_t1_shift_cnt", 0) or 0)
        fail = int(summary.pop("_t1_shift_fail_cnt", 0) or 0)
        if shift or fail:
            t1_total_shift += shift
            t1_total_fail += fail
            t1_stock_cnt += 1

    quiet_run = bool(cfg.run.quiet) or not sys.stdout.isatty()

    def _iter_stock_codes():
        if quiet_run or len(stock_code_list) <= 1:
            return stock_code_list
        from tqdm import tqdm

        return tqdm(stock_code_list)

    def _run_serial_results():
        return (
            _run_batch_single_stock(
                code,
                start_time,
                end_time,
                trade_func,
                strategy=serial_strategy,
                **single_stock_run_kwargs,
            )
            for code in _iter_stock_codes()
        )

    def _run_parallel_results(backend_name: str):
        from joblib import Parallel, delayed

        parallel_kwargs = dict(
            n_jobs=n_jobs,
            backend=backend_name,
            batch_size=batch_size,
            pre_dispatch="2*n_jobs",
            return_as="generator",
        )
        if backend_name == "loky":
            parallel_kwargs.update(
                _build_loky_parallel_kwargs(
                    start_time=start_time,
                    end_time=end_time,
                    compute_metrics=compute_metrics,
                    fast_pipeline=fast_pipeline,
                    execution_policy=execution_policy,
                    resolved_window=resolved_window,
                    worker_cfg=worker_cfg,
                    price_cache=price_cache,
                    shared_worker_df_cache_limit=shared_worker_df_cache_limit,
                    stock_industry_map=stock_industry_map,
                    market_rank_store=market_rank_store,
                )
            )
            return Parallel(**parallel_kwargs)(
                delayed(_run_batch_single_stock_worker)(code, strategy_module_name, worker_spec)
                for code in _iter_stock_codes()
            )
        return Parallel(**parallel_kwargs)(
            delayed(_run_batch_single_stock)(
                code,
                start_time,
                end_time,
                trade_func,
                strategy=None,
                **single_stock_run_kwargs,
            )
            for code in _iter_stock_codes()
        )

    joblib_backend = batch_plan.backend
    thread_guard_msg = batch_plan.thread_guard_msg
    if thread_guard_msg:
        log_warn(thread_guard_msg)

    log_info(
        f"开始 Joblib 回测，共 {len(stock_code_list)} 支股票... n_jobs={n_jobs} backend={joblib_backend}"
    )
    if batch_plan.should_run_serial:
        results_iter = _run_serial_results()
    else:
        worker_cfg = _build_parallel_worker_cfg(cfg, fast_pipeline=fast_pipeline, write_outputs=write_outputs)
        shared_worker_df_cache_limit = _worker_df_cache_limit(
            price_cache=price_cache,
            stock_count=len(stock_code_list),
            n_jobs=n_jobs,
        )
        results_iter = _run_parallel_results_with_fallback(
            batch_plan.backend_policy,
            run_parallel_results=_run_parallel_results,
            run_serial_results=_run_serial_results,
        )

    for item in results_iter:
        if isinstance(item, dict) and item.get("_skip_reason"):
            skip_items.append(item)
            continue
        if item is None:
            continue

        if fast_pipeline and isinstance(item, dict) and "summary" in item:
            summary = item["summary"]
            _collect_t1(summary)
            all_results.append(summary)
            sig = item.get("signal_df")
            if isinstance(sig, pd.DataFrame) and (not sig.empty):
                signal_code = item.get("stock_code") or sig["stock_code"].iloc[0]
                signal_frames[signal_code] = sig
            price_df = item.get("price_df")
            if isinstance(price_df, pd.DataFrame) and (not price_df.empty):
                price_code = item.get("stock_code")
                price_frames[price_code] = price_df
        else:
            _collect_t1(item)
            all_results.append(item)

    log_info("[OK] 批量回测完成")

    if skip_items:
        from collections import Counter

        reason_counts = Counter([s.get("_skip_reason", "unknown") for s in skip_items])
        parts = [f"{k}={v}" for k, v in sorted(reason_counts.items())]
        log_info(f"[DIAG] 跳过股票数: {len(skip_items)} ({', '.join(parts)})")

        errors = [s for s in skip_items if s.get("_skip_error")]
        if errors:
            log_info("[DIAG] 读取失败样例:")
            for row in errors[:5]:
                log_info(f"[DIAG] - {row.get('stock_code')}: {row.get('_skip_error')}")

    if t1_total_shift or t1_total_fail:
        log_info(
            f"[T+1] 全回测汇总：顺延{t1_total_shift}次，无法顺延{t1_total_fail}次，涉及{t1_stock_cnt}只股票"
        )

    if offset_days > 0 and (not bool(cfg.run.quiet)):
        warmup_shortfalls = _unique_warmup_shortfalls(all_results, skip_items)
        if warmup_shortfalls:
            pre_counts = [int(i.get("pre_count", 0) or 0) for i in warmup_shortfalls]
            min_pre = min(pre_counts)
            max_pre = max(pre_counts)
            avg_pre = sum(pre_counts) / len(pre_counts)
            items_sorted = sorted(warmup_shortfalls, key=lambda x: int(x.get("pre_count", 0) or 0))
            log_warn(
                f"[WARN] 预热不足汇总：{len(warmup_shortfalls)}只股票 pre_count<offset_days={offset_days} "
                f"(min/mean/max={min_pre}/{avg_pre:.1f}/{max_pre})"
            )
            for info in items_sorted[:5]:
                code = info.get("stock_code") or "UNKNOWN"
                pre_cnt = info.get("pre_count")
                start_str = info.get("actual_start") or ""
                end_str = info.get("actual_end") or ""
                range_str = f"{start_str}~{end_str}" if start_str and end_str else "UNKNOWN"
                log_warn(f"[WARN] - {code}: pre_count={pre_cnt}, range={range_str}")

    timing_stats = {
        "read": {"sum": 0.0, "cnt": 0},
        "trade_func": {"sum": 0.0, "cnt": 0},
        "state_machine": {"sum": 0.0, "cnt": 0},
    }

    def _collect_timing(summary: object) -> None:
        if not isinstance(summary, dict):
            return
        for key, bucket in (
            ("_t_read_sec", "read"),
            ("_t_trade_func_sec", "trade_func"),
            ("_t_state_machine_sec", "state_machine"),
        ):
            value = summary.get(key)
            if value is not None:
                timing_stats[bucket]["sum"] += float(value)
                timing_stats[bucket]["cnt"] += 1

    for item in all_results:
        _collect_timing(item)
    for item in skip_items:
        _collect_timing(item)

    if any(stats["cnt"] > 0 for stats in timing_stats.values()):
        read_cnt = timing_stats["read"]["cnt"]
        trade_cnt = timing_stats["trade_func"]["cnt"]
        state_cnt = timing_stats["state_machine"]["cnt"]
        read_avg = timing_stats["read"]["sum"] / read_cnt if read_cnt else 0.0
        trade_avg = timing_stats["trade_func"]["sum"] / trade_cnt if trade_cnt else 0.0
        state_avg = timing_stats["state_machine"]["sum"] / state_cnt if state_cnt else 0.0
        log_info(
            "[PROFILE_DETAIL] per_stock_avg "
            f"read={read_avg:.4f}s(n={read_cnt}) "
            f"trade_func={trade_avg:.4f}s(n={trade_cnt}) "
            f"state_machine={state_avg:.4f}s(n={state_cnt})"
        )

    df_summary = pd.DataFrame(all_results) if all_results else None
    result = BatchBacktestResult(
        summaries=all_results,
        summary_df=df_summary,
        signal_frames=signal_frames or None,
        price_frames=price_frames or None,
        skipped=skip_items or None,
    )
    if owned_shared_cache is not None:
        try:
            owned_shared_cache.cleanup()
        except Exception as exc:
            log_warn(f"shared price cache cleanup failed: {exc}")
    return result


__all__ = [
    "_WorkerSharedPriceCacheProxy",
    "_build_parallel_worker_cfg",
    "_ensure_batch_worker_runtime",
    "_init_batch_worker",
    "_build_loky_parallel_kwargs",
    "_build_single_stock_run_kwargs",
    "_run_parallel_results_with_fallback",
    "_worker_df_cache_limit",
    "build_backtest_universe_df",
    "resolve_backtest_stock_codes",
    "run_backtest_all_stocks",
]
