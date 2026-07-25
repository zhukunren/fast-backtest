"""Result collection and owned-resource helpers for batch backtests."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Protocol, cast

import pandas as pd

from core.logging import log_info, log_warn

from .engine_batch_worker import (
    _init_batch_worker,
    _run_batch_single_stock,
    _run_batch_single_stock_worker,
)
from .pipeline_result import BatchBacktestResult


def _unique_warmup_shortfalls(*groups: Sequence[object]) -> list[dict]:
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


class _CleanupCache(Protocol):
    def cleanup(self) -> None: ...


@dataclass(slots=True)
class BatchSharedCacheOwner:
    logger: object | None = None
    _cache: _CleanupCache | None = field(default=None, init=False, repr=False)

    def replace(
        self,
        cache: _CleanupCache | None,
        *,
        stage: str,
        primary_error: BaseException | None = None,
    ) -> None:
        if cache is self._cache:
            return
        previous, self._cache = self._cache, cache
        if previous is None:
            return
        try:
            previous.cleanup()
        except Exception as exc:
            try:
                primary_error_type = type(primary_error).__name__ if primary_error is not None else "none"
                log_warn(
                    "[WARN] [BATCH_SHARED_CACHE_CLEANUP_FAILED] "
                    f"owner=run_backtest_all_stocks stage={stage} "
                    f"cache_type={type(previous).__name__} error_type={type(exc).__name__} "
                    f"primary_error_type={primary_error_type} error={exc}",
                    self.logger,
                )
            except Exception:
                pass

    def close(
        self,
        *,
        stage: str,
        primary_error: BaseException | None = None,
    ) -> None:
        self.replace(None, stage=stage, primary_error=primary_error)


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


def _iter_batch_stock_codes(stock_code_list: list[str], *, quiet_run: bool):
    if quiet_run or len(stock_code_list) <= 1:
        return stock_code_list
    from tqdm import tqdm

    return tqdm(stock_code_list)


def _run_serial_batch_results(
    *,
    stock_code_list: list[str],
    quiet_run: bool,
    start_time: str,
    end_time: str,
    trade_func: Callable[..., object],
    serial_strategy,
    single_stock_run_kwargs: dict,
):
    return (
        _run_batch_single_stock(
            code,
            start_time,
            end_time,
            trade_func,
            strategy=serial_strategy,
            **single_stock_run_kwargs,
        )
        for code in _iter_batch_stock_codes(stock_code_list, quiet_run=quiet_run)
    )


def _run_parallel_batch_results(
    backend_name: str,
    *,
    stock_code_list: list[str],
    quiet_run: bool,
    n_jobs: int,
    batch_size,
    start_time: str,
    end_time: str,
    trade_func: Callable[..., object],
    strategy_module_name: str,
    session_token: str,
    runtime_flags,
    worker_spec,
    compute_metrics: bool,
    fast_pipeline: bool,
    execution_policy,
    resolved_window,
    worker_cfg,
    price_cache,
    shared_worker_df_cache_limit: int,
    stock_industry_map,
    market_rank_store,
    single_stock_run_kwargs: dict,
):
    from joblib import Parallel, delayed

    parallel_kwargs = {
        "n_jobs": n_jobs,
        "backend": backend_name,
        "batch_size": batch_size,
        "pre_dispatch": "2*n_jobs",
        "return_as": "generator",
    }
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
            delayed(_run_batch_single_stock_worker)(
                code,
                strategy_module_name,
                worker_spec,
                session_token,
                runtime_flags,
            )
            for code in _iter_batch_stock_codes(stock_code_list, quiet_run=quiet_run)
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
        for code in _iter_batch_stock_codes(stock_code_list, quiet_run=quiet_run)
    )


@dataclass(slots=True)
class BatchResultAccumulator:
    all_results: list[object] = field(default_factory=list)
    skip_items: list[dict[str, object]] = field(default_factory=list)
    signal_frames: dict[str, pd.DataFrame] = field(default_factory=dict)
    price_frames: dict[str, pd.DataFrame] = field(default_factory=dict)
    t1_total_shift: int = 0
    t1_total_fail: int = 0
    t1_stock_cnt: int = 0

    def collect(self, item: object, *, fast_pipeline: bool) -> None:
        if isinstance(item, dict) and item.get("_skip_reason"):
            self.skip_items.append(item)
            return
        if item is None:
            return

        if fast_pipeline and isinstance(item, dict) and "summary" in item:
            summary = item["summary"]
            self._collect_t1(summary)
            self.all_results.append(summary)
            sig = item.get("signal_df")
            if isinstance(sig, pd.DataFrame) and (not sig.empty):
                signal_code = cast(str, item.get("stock_code") or sig["stock_code"].iloc[0])
                self.signal_frames[signal_code] = sig
            price_df = item.get("price_df")
            if isinstance(price_df, pd.DataFrame) and (not price_df.empty):
                price_code = cast(str, item.get("stock_code"))
                self.price_frames[price_code] = price_df
            return

        self._collect_t1(item)
        self.all_results.append(item)

    def log_diagnostics(self, *, offset_days: int, quiet: bool, profile_timing: bool) -> None:
        if self.skip_items:
            reason_counts = Counter([s.get("_skip_reason", "unknown") for s in self.skip_items])
            parts = [f"{k}={v}" for k, v in sorted(reason_counts.items())]
            log_info(f"[DIAG] 跳过股票数: {len(self.skip_items)} ({', '.join(parts)})")

            errors = [s for s in self.skip_items if s.get("_skip_error")]
            if errors:
                log_info("[DIAG] 读取失败样例:")
                for row in errors[:5]:
                    log_info(f"[DIAG] - {row.get('stock_code')}: {row.get('_skip_error')}")

        if self.t1_total_shift or self.t1_total_fail:
            log_info(
                f"[T+1] 全回测汇总：顺延{self.t1_total_shift}次，"
                f"无法顺延{self.t1_total_fail}次，涉及{self.t1_stock_cnt}只股票"
            )

        if offset_days > 0 and (not quiet):
            self._log_warmup_shortfalls(offset_days=offset_days)

        self._log_timing_detail()

        if profile_timing:
            log_info(
                "[PROFILE_DETAIL] batch_counts "
                f"results={len(self.all_results)} skipped={len(self.skip_items)} "
                f"signal_frames={len(self.signal_frames)}"
            )

    def to_batch_result(self, *, stage_timings: dict[str, float] | None = None) -> BatchBacktestResult:
        df_summary = pd.DataFrame(self.all_results) if self.all_results else None
        return BatchBacktestResult(
            summaries=self.all_results,
            summary_df=df_summary,
            signal_frames=self.signal_frames or None,
            price_frames=self.price_frames or None,
            skipped=self.skip_items or None,
            stage_timings_sec=stage_timings or None,
        )

    def _collect_t1(self, summary: object) -> None:
        if not isinstance(summary, dict):
            return
        shift = int(summary.pop("_t1_shift_cnt", 0) or 0)
        fail = int(summary.pop("_t1_shift_fail_cnt", 0) or 0)
        if shift or fail:
            self.t1_total_shift += shift
            self.t1_total_fail += fail
            self.t1_stock_cnt += 1

    def _log_warmup_shortfalls(self, *, offset_days: int) -> None:
        warmup_shortfalls = _unique_warmup_shortfalls(self.all_results, self.skip_items)
        if not warmup_shortfalls:
            return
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

    def _log_timing_detail(self) -> None:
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

        for item in self.all_results:
            _collect_timing(item)
        for item in self.skip_items:
            _collect_timing(item)

        if not any(stats["cnt"] > 0 for stats in timing_stats.values()):
            return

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


__all__ = [
    "BatchResultAccumulator",
    "BatchSharedCacheOwner",
    "_build_loky_parallel_kwargs",
    "_iter_batch_stock_codes",
    "_run_parallel_batch_results",
    "_run_serial_batch_results",
    "_unique_warmup_shortfalls",
]
