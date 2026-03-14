"""
Batch backtest orchestration extracted from backtest.engine.
"""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

from core.constants import DIRECTION_BUY, SIGNAL_COL_DIRECTION
from core.exceptions import ConfigurationError
from core.global_store import MemoryStore, require_store
from core.logging_utils import log_info, log_warn
from core.market_rules import register_st_codes
from core.pipeline_io import is_fast_pipeline, should_write_outputs
from data import compute_trade_date_offset, get_all_stocks

from .engine_one_stock import backtest_one_stock


def _compact_batch_price_payload(price_df: pd.DataFrame | None) -> pd.DataFrame | None:
    if not isinstance(price_df, pd.DataFrame) or price_df.empty:
        return None
    payload = price_df
    if SIGNAL_COL_DIRECTION in payload.columns:
        buy_mask = (payload[SIGNAL_COL_DIRECTION] == DIRECTION_BUY).to_numpy(dtype=bool, copy=False)
        if buy_mask.any():
            first_buy_pos = int(buy_mask.argmax())
            if first_buy_pos > 0:
                payload = payload.iloc[first_buy_pos:]
    if not isinstance(payload.index, pd.RangeIndex):
        payload = payload.reset_index(drop=True)
    payload.attrs["_normalized_price_frame"] = True
    return payload


def _run_batch_single_stock(
    stock_code: str,
    start_time: str,
    end_time: str,
    trade_func: callable | None,
    *,
    compute_metrics: bool,
    return_payload: bool,
    return_status: bool,
    execution_policy=None,
    resolved_window=None,
    strategy_module_name: str | None = None,
    aggregate_t1_stats: bool = True,
    offset_clamp_log: bool = False,
    cfg=None,
    spec=None,
):
    item = backtest_one_stock(
        stock_code,
        start_time,
        end_time,
        trade_func,
        compute_metrics=compute_metrics,
        return_payload=return_payload,
        return_status=return_status,
        execution_policy=execution_policy,
        resolved_window=resolved_window,
        strategy_module_name=strategy_module_name,
        aggregate_t1_stats=aggregate_t1_stats,
        offset_clamp_log=offset_clamp_log,
        include_detail_outputs=False,
        cfg=cfg,
        spec=spec,
    )
    if not return_payload or not isinstance(item, dict) or "summary" not in item:
        return item
    return {
        "summary": item["summary"],
        "stock_code": item.get("stock_code"),
        "signal_df": item.get("signal_df"),
        "price_df": _compact_batch_price_payload(item.get("price_df")),
    }


def run_backtest_all_stocks(
    start_time: str,
    end_time: str,
    trade_func: callable,
    *,
    store: MemoryStore,
    execution_policy=None,
    compute_metrics_override: bool | None = None,
    ctx,
) -> list:
    """
    批量回测所有股票。
    """
    from joblib import Parallel, delayed
    from tqdm import tqdm

    if ctx is None:
        raise ConfigurationError("run_backtest_all_stocks 需要显式传入 ctx。")
    cfg = ctx.cfg
    fast_pipeline = is_fast_pipeline(cfg)
    write_outputs = should_write_outputs(cfg)
    store = require_store(store, name="backtest_all_stocks")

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
        except Exception as e:
            raise ConfigurationError(f"offset_days 总览计算失败: {e}") from e

    all_stocks = get_all_stocks(cfg=cfg)

    # Register ST stock codes for limit-price inference
    if "stock_name" in all_stocks.columns:
        st_mask = all_stocks["stock_name"].astype(str).str.strip().str.upper().str.match(r"^[*＊]?\s*ST", na=False)
        st_codes = set(all_stocks.loc[st_mask, "stock_code"].astype(str).str.upper().str.strip())
        register_st_codes(st_codes)

    cond = pd.Series(True, index=all_stocks.index)
    if cfg.backtest.exclude_bj:
        cond &= ~(all_stocks["stock_code"].astype(str).str.contains("BJ", na=False))
    if cfg.backtest.exclude_st:
        cond &= ~(all_stocks["stock_name"].astype(str).str.strip().str.upper().str.match(r"^[*＊]?\s*ST", na=False))
    if cfg.backtest.universe_prefixes:
        cond &= all_stocks["stock_code"].astype(str).str.startswith(cfg.backtest.universe_prefixes)
    all_stocks = all_stocks[cond]
    stock_code_list = all_stocks["stock_code"].tolist()

    compute_metrics = cfg.run.compute_metrics
    if compute_metrics_override is not None:
        compute_metrics = compute_metrics_override
    if execution_policy is None:
        execution_policy = ctx.execution_policy
    n_jobs = cfg.joblib.n_jobs
    batch_size = cfg.joblib.batch_size

    backend_env_raw = os.environ.get("JOBLIB_BACKEND")
    if backend_env_raw is None or str(backend_env_raw).strip() == "":
        # Default to loky for CPU-bound workloads; allow explicit override via JOBLIB_BACKEND.
        joblib_backend = "loky"
    else:
        joblib_backend = str(backend_env_raw).strip().lower()
    if joblib_backend not in {"loky", "threading"}:
        joblib_backend = "loky"
    log_info(
        f"开始 Joblib 回测，共 {len(stock_code_list)} 支股票... n_jobs={n_jobs} backend={joblib_backend}"
    )
    worker_trade_func = trade_func if joblib_backend != "loky" else None
    strategy_module_name = str(cfg.strategy.module)
    worker_spec = ctx.spec

    skip_items = []
    all_results = []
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

    if fast_pipeline:
        store.signals.signal_data_dict.clear()
        store.prices.stock_data_dict.clear()

    parallel_kwargs = dict(
        n_jobs=n_jobs,
        backend=joblib_backend,
        batch_size=batch_size,
        pre_dispatch="2*n_jobs",
        return_as="generator",
    )
    if joblib_backend == "loky":
        parallel_kwargs["inner_max_num_threads"] = 1

    iterable = stock_code_list if bool(cfg.run.quiet) else tqdm(stock_code_list)
    results_iter = Parallel(**parallel_kwargs)(
        delayed(_run_batch_single_stock)(
            code,
            start_time,
            end_time,
            worker_trade_func,
            compute_metrics=compute_metrics,
            return_payload=fast_pipeline,
            return_status=True,
            execution_policy=execution_policy,
            resolved_window=resolved_window,
            strategy_module_name=strategy_module_name,
            aggregate_t1_stats=True,
            offset_clamp_log=False,
            cfg=cfg,
            spec=worker_spec,
        )
        for code in iterable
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
                store.signals.signal_data_dict[item.get("stock_code") or sig["stock_code"].iloc[0]] = sig
            price_df = item.get("price_df")
            if isinstance(price_df, pd.DataFrame) and (not price_df.empty):
                store.prices.stock_data_dict[item.get("stock_code")] = price_df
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
            sample = errors[:5]
            log_info("[DIAG] 读取失败样例:")
            for row in sample:
                code = row.get("stock_code")
                err = row.get("_skip_error")
                log_info(f"[DIAG] - {code}: {err}")

    if t1_total_shift or t1_total_fail:
        log_info(
            f"[T+1] 全回测汇总：顺延{t1_total_shift}次，无法顺延{t1_total_fail}次，涉及{t1_stock_cnt}只股票"
        )

    if offset_days > 0 and (not bool(cfg.run.quiet)):
        warmup_shortfalls = []
        for item in all_results:
            if isinstance(item, dict) and item.get("_warmup_shortfall"):
                warmup_shortfalls.append(item["_warmup_shortfall"])
        for item in skip_items:
            if isinstance(item, dict) and item.get("_warmup_shortfall"):
                warmup_shortfalls.append(item["_warmup_shortfall"])

        if warmup_shortfalls:
            uniq = {}
            for info in warmup_shortfalls:
                code = str(info.get("stock_code") or "")
                if not code:
                    code = f"UNKNOWN_{len(uniq)}"
                uniq[code] = info
            items = list(uniq.values())
            pre_counts = [int(i.get("pre_count", 0) or 0) for i in items]
            min_pre = min(pre_counts)
            max_pre = max(pre_counts)
            avg_pre = sum(pre_counts) / len(pre_counts)
            items_sorted = sorted(items, key=lambda x: int(x.get("pre_count", 0) or 0))
            sample = items_sorted[:5]
            log_warn(
                f"[WARN] 预热不足汇总：{len(items)}只股票 pre_count<offset_days={offset_days} "
                f"(min/mean/max={min_pre}/{avg_pre:.1f}/{max_pre})"
            )
            for info in sample:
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
        t_read = summary.get("_t_read_sec")
        if t_read is not None:
            timing_stats["read"]["sum"] += float(t_read)
            timing_stats["read"]["cnt"] += 1
        t_trade = summary.get("_t_trade_func_sec")
        if t_trade is not None:
            timing_stats["trade_func"]["sum"] += float(t_trade)
            timing_stats["trade_func"]["cnt"] += 1
        t_state = summary.get("_t_state_machine_sec")
        if t_state is not None:
            timing_stats["state_machine"]["sum"] += float(t_state)
            timing_stats["state_machine"]["cnt"] += 1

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

    if all_results:
        df_summary = pd.DataFrame(all_results)
        if fast_pipeline:
            store.signals.backtest_summary_df = df_summary
        elif write_outputs:
            output_root = Path(cfg.paths.signal_data).parent
            output_root.mkdir(parents=True, exist_ok=True)
            df_summary.to_csv(output_root / "backtest_summary.csv", index=False)

    return all_results
