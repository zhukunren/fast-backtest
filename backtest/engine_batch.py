"""
Batch backtest orchestration.
"""
from __future__ import annotations

from dataclasses import replace
from functools import partial
import os
import sys
import time

import pandas as pd

from core.exceptions import ConfigurationError, DataSourceError, DataValidationError, PriceDataError
from core.logging import log_info, log_warn
from core.output_utils import is_fast_pipeline, should_write_outputs
from core.runtime_flags import get_runtime_flags
from core.universe import UniverseResolution, build_config_universe_spec
from data.trade_calendar import compute_trade_date_offset

from .joblib_backend import classify_joblib_backend_error
from .engine_batch_support import (
    _backtest_stock_code_list,
    _build_batch_plan,
    _load_stock_industry_map,
    _normalized_nonempty_stock_codes,
    _should_attach_industry_to_signals,
    adapt_batch_price_cache,
    build_backtest_universe_df,
    resolve_backtest_universe,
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
from .engine_batch_collect import BatchResultAccumulator, BatchSharedCacheOwner
from .pipeline_result import BatchBacktestResult

_PANEL_SOURCE_AUTO = "auto"
_PANEL_SOURCE_PARQUET = "parquet"
_PANEL_SOURCE_SUMMARY_TABLE = "summary_table"


def __getattr__(name: str):
    if name == "SharedPriceFrameCache":
        from core.caching.shared_price_cache import SharedPriceFrameCache

        globals()[name] = SharedPriceFrameCache
        return SharedPriceFrameCache
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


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


def panel_source_from_env(cfg=None) -> str:
    panel = getattr(cfg, "panel", None) if cfg is not None else None
    if panel is not None and hasattr(panel, "source"):
        raw = str(getattr(panel, "source", "") or "").strip().lower()
        if raw in {_PANEL_SOURCE_SUMMARY_TABLE, _PANEL_SOURCE_PARQUET, _PANEL_SOURCE_AUTO}:
            return raw
        if raw in {"", "off"}:
            return "off"

    from data.market_panel import panel_source_from_env as _impl

    return _impl(cfg)


def summary_table_from_env(*, cfg=None) -> str:
    from data.market_panel import summary_table_from_env as _impl

    return _impl(cfg=cfg)


def panel_path_from_env(*, cfg=None) -> str:
    from data.market_panel import panel_path_from_env as _impl

    return _impl(cfg=cfg)


def panel_batch_codes_from_env(*, cfg=None) -> int:
    from data.market_panel import panel_batch_codes_from_env as _impl

    return _impl(cfg=cfg)


def preload_panel_ohlcv_result(*args, **kwargs):
    from data.market_panel import preload_panel_ohlcv_result as _impl

    return _impl(*args, **kwargs)


def _market_features_enabled(spec: object | None) -> bool:
    return bool(getattr(spec, "use_market_features", False))


def _panel_signal_hook_available(strategy: object | None) -> bool:
    return callable(getattr(strategy, "build_panel_signals", None))


def _panel_signal_hook_enabled(cfg=None) -> bool:
    panel = getattr(cfg, "panel", None) if cfg is not None else None
    if panel is not None:
        for attr in ("use_panel_signal_hook", "use_signal_hook"):
            if hasattr(panel, attr):
                return bool(getattr(panel, attr, False))
    for env_name in ("PRICE_PANEL_USE_PANEL_SIGNAL_HOOK", "PRICE_PANEL_USE_SIGNAL_HOOK"):
        if env_name in os.environ:
            raw = str(os.environ.get(env_name) or "").strip().lower()
            return raw in {"1", "true", "yes", "on"}
    return False


def _preload_panel_codes(panel_preload) -> list[str]:
    if panel_preload is None:
        return []
    frames_by_stock = getattr(panel_preload, "frames_by_stock", None)
    if frames_by_stock:
        return _normalized_nonempty_stock_codes(frames_by_stock.keys())
    panel = getattr(panel_preload, "panel", None)
    if panel is None or getattr(panel, "empty", True) or "stock_code" not in panel.columns:
        return []
    return _normalized_nonempty_stock_codes(panel["stock_code"].dropna().unique())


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
    trade_state_runtime=None,
    trade_calendar_cache=None,
    runtime_flags=None,
) -> dict[str, object]:
    kwargs: dict[str, object] = {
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
    if trade_state_runtime is not None:
        kwargs["trade_state_runtime"] = trade_state_runtime
    if trade_calendar_cache is not None:
        kwargs["trade_calendar_cache"] = trade_calendar_cache
    if runtime_flags is not None:
        kwargs["runtime_flags"] = runtime_flags
    return kwargs


def _try_preload_panel_price_cache(
    *,
    cfg,
    stock_code_list: list[str],
    start_date: str,
    end_date: str,
    strategy,
    columns=None,
    panel_source: str | None = None,
    split_frames: bool = True,
):
    timings: dict[str, float] | None = {} if bool(getattr(cfg.run, "profile_timing", False)) else None
    panel_source = panel_source_from_env(cfg) if panel_source is None else str(panel_source or "")
    if panel_source not in {_PANEL_SOURCE_SUMMARY_TABLE, _PANEL_SOURCE_PARQUET, _PANEL_SOURCE_AUTO}:
        return None
    summary_table = summary_table_from_env(cfg=cfg)
    panel_path = panel_path_from_env(cfg=cfg)

    try:
        preload_start = time.perf_counter()
        result = preload_panel_ohlcv_result(
            stock_code_list,
            start_date=start_date,
            end_date=end_date,
            columns=columns,
            table_name=summary_table,
            batch_codes=panel_batch_codes_from_env(cfg=cfg),
            strategy=strategy,
            split_frames=split_frames,
            cfg=cfg,
        )
        preload_sec = time.perf_counter() - preload_start
        if timings is not None:
            timings["batch_panel_preload"] = preload_sec
            for name, value in sorted((getattr(result, "stage_timings_sec", None) or {}).items()):
                timings[f"batch_{name}"] = float(value)
    except (ConfigurationError, DataSourceError, DataValidationError, OSError, PriceDataError) as exc:
        if panel_source == _PANEL_SOURCE_AUTO:
            log_warn(f"PRICE_PANEL_SOURCE=auto 读取 panel 失败，回退旧行情读取路径: {exc}")
            return None
        raise

    if not _preload_panel_codes(result):
        if panel_source == _PANEL_SOURCE_AUTO:
            log_warn("PRICE_PANEL_SOURCE=auto 未从 panel 读取到行情，回退旧行情读取路径。")
            return None
        raise ConfigurationError(f"PRICE_PANEL_SOURCE={panel_source} 未读取到任何行情。")

    source_detail = summary_table if panel_source == _PANEL_SOURCE_SUMMARY_TABLE else panel_path
    log_info(
        f"PRICE_PANEL_SOURCE={panel_source} 已从 {source_detail} 预加载行情: "
        f"stocks={len(_preload_panel_codes(result))} rows={len(result.panel)} elapsed_sec={preload_sec:.3f}"
    )
    if timings is not None:
        result = replace(result, stage_timings_sec=timings)
    return result


def _panel_rank_injection_enabled(cfg=None) -> bool:
    panel = getattr(cfg, "panel", None) if cfg is not None else None
    if panel is not None and hasattr(panel, "inject_market_rank"):
        return bool(getattr(panel, "inject_market_rank", False))
    raw = str(os.environ.get("PRICE_PANEL_INJECT_MARKET_RANK") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _panel_shared_cache_enabled(cfg=None) -> bool:
    raw = str(os.environ.get("PRICE_PANEL_SHARED_CACHE") or "").strip().lower()
    if raw:
        return raw not in {"0", "false", "no", "off"}
    return True


def _source_off_preload_enabled(cfg=None) -> bool:
    performance = getattr(cfg, "performance", None) if cfg is not None else None
    if performance is not None and hasattr(performance, "source_off_preload"):
        return bool(getattr(performance, "source_off_preload", False))
    raw = str(os.environ.get("SOURCE_OFF_PRELOAD") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _resolve_batch_universe(ctx, *, cfg) -> tuple[UniverseResolution, pd.DataFrame | None]:
    universe_resolution = getattr(ctx, "universe_resolution", None)
    if universe_resolution is not None:
        return universe_resolution, None
    if getattr(ctx, "stock_code_list", None) is not None:
        return (
            resolve_backtest_universe(
                cfg=cfg,
                stock_code_list=getattr(ctx, "stock_code_list", None),
                strategy_spec=getattr(ctx, "spec", None),
            ),
            None,
        )

    universe_df = build_backtest_universe_df(cfg=cfg)
    stock_code_list = tuple(_backtest_stock_code_list(universe_df))
    return (
        UniverseResolution(
            spec=build_config_universe_spec(cfg=cfg, strategy_spec=getattr(ctx, "spec", None)),
            stock_code_list=stock_code_list,
            source="config.backtest",
            metadata={
                "stock_basic_rows_after_filters": int(len(universe_df)),
                "resolved_count": len(stock_code_list),
            },
        ),
        universe_df,
    )


def _adapt_panel_price_cache(
    frames_by_stock: dict[str, pd.DataFrame],
    *,
    start_date: str,
    end_date: str,
    n_jobs: int,
    cfg,
    cache_owner: BatchSharedCacheOwner,
) -> object | None:
    cache_owner.close(stage="panel_cache_before_build")
    if frames_by_stock and max(1, int(n_jobs or 1)) > 1 and _panel_shared_cache_enabled(cfg):
        from core.caching.shared_price_cache import SharedPriceFrameCache

        shared_cache = SharedPriceFrameCache.from_frames(frames_by_stock)
        cache_owner.replace(shared_cache, stage="panel_cache_created")
        log_info(
            "panel price_cache 已写入 SharedPriceFrameCache，允许 loky 多进程共享读取: "
            f"stocks={len(shared_cache)}"
        )
        return adapt_batch_price_cache(shared_cache)
    return adapt_batch_price_cache(frames_by_stock, start_date=start_date, end_date=end_date)


def _try_preload_source_off_price_cache(
    *,
    cfg,
    stock_code_list: list[str],
    start_date: str,
    end_date: str,
    cache_owner: BatchSharedCacheOwner,
) -> object | None:
    if not stock_code_list or not _source_off_preload_enabled(cfg):
        return None
    try:
        from data.shared_price_preload import build_shared_price_frame_cache_from_mysql

        shared_cache = build_shared_price_frame_cache_from_mysql(
            stock_code_list,
            start_date=start_date,
            end_date=end_date,
            cfg=cfg,
            allow_missing=True,
            progress_desc="SourceOff preload",
            show_progress=not bool(cfg.run.quiet),
        )
        cache_owner.replace(shared_cache, stage="source_off_cache_created")
    except (ConfigurationError, DataSourceError, DataValidationError, OSError, PriceDataError) as exc:
        log_warn(f"SOURCE_OFF_PRELOAD=1 预加载旧行情表失败，已回退 source=off 实时逐股读取: {exc}")
        return None
    if len(shared_cache) <= 0:
        cache_owner.close(stage="source_off_cache_empty")
        log_warn("SOURCE_OFF_PRELOAD=1 未预加载到任何行情，已回退 source=off 实时逐股读取。")
        return None
    preload_message = f"SOURCE_OFF_PRELOAD=1 已从旧单股行情表预加载 SharedPriceFrameCache: stocks={len(shared_cache)}"
    log_info(preload_message)
    return shared_cache


def _record_stage_timing(
    stage_timings: dict[str, float],
    profile_timing: bool,
    name: str,
    elapsed: float,
) -> None:
    if profile_timing:
        stage_timings[name] = stage_timings.get(name, 0.0) + float(elapsed)


def _merge_batch_stage_timings(
    stage_timings: dict[str, float],
    profile_timing: bool,
    prefix: str,
    timings: dict[str, float] | None,
) -> None:
    if not profile_timing or not isinstance(timings, dict):
        return
    for name, value in sorted(timings.items()):
        key = name if not prefix else f"{prefix}{name}"
        stage_timings[key] = stage_timings.get(key, 0.0) + float(value)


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
    trade_func: callable,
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
    trade_func: callable,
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


def _run_backtest_all_stocks_impl(
    start_time: str,
    end_time: str,
    trade_func: callable,
    *,
    execution_policy=None,
    compute_metrics_override: bool | None = None,
    ctx,
    cache_owner: BatchSharedCacheOwner,
) -> BatchBacktestResult:
    if ctx is None:
        raise ConfigurationError("run_backtest_all_stocks 需要显式传入 ctx。")
    cfg = ctx.cfg
    session_token = str(getattr(ctx, "run_id", "") or "").strip()
    current_runtime_flags = get_runtime_flags()
    worker_runtime_flags = (
        current_runtime_flags
        if current_runtime_flags.quiet is not None or current_runtime_flags.tag_log_path is not None
        else None
    )
    trade_state_runtime = getattr(ctx, "trade_state_runtime", None)
    trade_calendar_cache = getattr(ctx, "trade_calendar_cache", None)
    profile_timing = bool(getattr(cfg.run, "profile_timing", False))
    stage_timings: dict[str, float] = {}
    _record_stage = partial(_record_stage_timing, stage_timings, profile_timing)
    _merge_stage_timings = partial(_merge_batch_stage_timings, stage_timings, profile_timing)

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
                calendar_cache=trade_calendar_cache,
            )
            start_eval = pd.to_datetime(start_time, format="%Y%m%d", errors="raise").normalize()
            end_eval = pd.to_datetime(end_time, format="%Y%m%d", errors="raise").normalize()
            resolved_window = (start_time_read, end_time_read, start_eval, end_eval)
        except Exception as exc:
            raise ConfigurationError(f"offset_days 总览计算失败: {exc}") from exc

    universe_resolution, universe_df = _resolve_batch_universe(ctx, cfg=cfg)
    stock_code_list = list(universe_resolution.stock_code_list)
    price_cache = adapt_batch_price_cache(getattr(ctx, "price_cache", None))
    serial_strategy = getattr(ctx, "strategy", None)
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
    market_rank_store = None
    worker_market_rank_store = None
    rank_precompute_cache = None
    panel_feature_source = None
    panel_preload = None
    panel_start_read = resolved_window[0] if resolved_window is not None else start_time
    panel_end_read = resolved_window[1] if resolved_window is not None else end_time
    if price_cache is None:
        panel_source = panel_source_from_env(cfg)
        if panel_source in {_PANEL_SOURCE_SUMMARY_TABLE, _PANEL_SOURCE_PARQUET, _PANEL_SOURCE_AUTO}:
            panel_start = time.perf_counter()
            panel_hook_available = _panel_signal_hook_available(serial_strategy)
            panel_signal_hook = panel_hook_available and _panel_signal_hook_enabled(cfg)
            if panel_hook_available and not panel_signal_hook:
                log_info("strategy.build_panel_signals(panel) 存在，但 panel 信号快路径未启用，保留逐股 trade_function 语义")
            panel_preload = _try_preload_panel_price_cache(
                cfg=cfg,
                stock_code_list=stock_code_list,
                start_date=panel_start_read,
                end_date=panel_end_read,
                strategy=serial_strategy,
                columns=getattr(worker_spec, "price_columns", None),
                panel_source=panel_source,
                split_frames=not panel_signal_hook,
            )
            _record_stage("batch_panel_preload_call", time.perf_counter() - panel_start)
        if panel_preload is not None:
            _merge_stage_timings("", getattr(panel_preload, "stage_timings_sec", None))
            panel_feature_source = panel_preload.panel
            panel_codes = _preload_panel_codes(panel_preload)
            missing_panel_codes = sorted(
                set(_normalized_nonempty_stock_codes(stock_code_list)) - set(panel_codes),
                key=str.casefold,
            )
            if missing_panel_codes:
                log_warn(
                    "panel price_cache 未覆盖全部股票，已从批量计划中过滤缺行情股票: "
                    f"missing={len(missing_panel_codes)} sample={', '.join(missing_panel_codes[:5])}"
                )
            stock_code_list = panel_codes
            if stock_industry_map is not None:
                stock_industry_map = {
                    code: stock_industry_map[code]
                    for code in stock_code_list
                    if code in stock_industry_map
                }
            if panel_signal_hook:
                signal_start = time.perf_counter()
                from data.market_panel import _build_panel_signals_if_available

                signal_panel = _build_panel_signals_if_available(
                    panel_feature_source,
                    strategy=serial_strategy,
                )
                _record_stage("batch_panel_build_signals", time.perf_counter() - signal_start)
                if signal_panel is not None:
                    from .engine_batch_panel import build_panel_signal_batch_result

                    log_info("strategy.build_panel_signals(panel) 已生成全市场信号，跳过逐股 trade_function 阶段")
                    return build_panel_signal_batch_result(
                        signal_panel,
                        price_frames_by_stock=panel_preload.frames_by_stock,
                        price_panel=panel_feature_source,
                        stock_code_list=stock_code_list,
                        stock_industry_map=stock_industry_map,
                        compute_metrics=compute_metrics,
                        execution_policy=execution_policy,
                        resolved_window=resolved_window,
                        spec=worker_spec,
                        cfg=cfg,
                        base_stage_timings=stage_timings,
                        trade_state_runtime=trade_state_runtime,
                    )
            adapt_start = time.perf_counter()
            price_cache = _adapt_panel_price_cache(
                panel_preload.frames_by_stock,
                start_date=panel_start_read,
                end_date=panel_end_read,
                n_jobs=int(cfg.joblib.n_jobs or 1),
                cfg=cfg,
                cache_owner=cache_owner,
            )
            _record_stage("batch_panel_adapt_price_cache", time.perf_counter() - adapt_start)
        if price_cache is not None:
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
    if price_cache is None and _source_off_preload_enabled(cfg):
        source_off_start = time.perf_counter()
        preloaded_shared_cache = _try_preload_source_off_price_cache(
            cfg=cfg,
            stock_code_list=stock_code_list,
            start_date=panel_start_read,
            end_date=panel_end_read,
            cache_owner=cache_owner,
        )
        _record_stage("source_off_preload", time.perf_counter() - source_off_start)
        if preloaded_shared_cache is not None:
            price_cache = adapt_batch_price_cache(preloaded_shared_cache)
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
    if _market_features_enabled(worker_spec):
        from .market_rank import (
            attach_market_rank_columns_to_panel,
            build_market_rank_store,
            build_market_rank_store_from_feature_panel,
        )

        if serial_strategy is None:
            raise ConfigurationError("use_market_features=True 时，run context 必须提供 strategy。")
        market_rank_start_read = resolved_window[0] if resolved_window is not None else start_time
        market_rank_end_read = resolved_window[1] if resolved_window is not None else end_time
        if price_cache is None:
            from data.shared_price_preload import build_shared_price_frame_cache_from_mysql

            preloaded_shared_cache = build_shared_price_frame_cache_from_mysql(
                stock_code_list,
                start_date=market_rank_start_read,
                end_date=market_rank_end_read,
                cfg=cfg,
                allow_missing=True,
                progress_desc="MarketRank preload",
                show_progress=not bool(cfg.run.quiet),
            )
            cache_owner.replace(preloaded_shared_cache, stage="market_rank_cache_created")
            price_cache = adapt_batch_price_cache(preloaded_shared_cache)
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
        if panel_feature_source is not None:
            market_rank_store = build_market_rank_store_from_feature_panel(
                feature_panel=panel_feature_source,
                stock_code_list=stock_code_list,
                spec=worker_spec,
            )
        if market_rank_store is None:
            market_rank_store = build_market_rank_store(
                stock_code_list=stock_code_list,
                start_time_read=market_rank_start_read,
                end_time_read=market_rank_end_read,
                strategy=serial_strategy,
                spec=worker_spec,
                cfg=cfg,
                price_cache=rank_precompute_cache if rank_precompute_cache is not None else price_cache,
            )
        worker_market_rank_store = market_rank_store
        if (
            _panel_rank_injection_enabled(cfg)
            and
            panel_preload is not None
            and panel_feature_source is not None
            and market_rank_store is not None
            and str((market_rank_store.diagnostics or {}).get("source") or "") == "feature_panel"
        ):
            panel_with_rank = attach_market_rank_columns_to_panel(
                panel_feature_source,
                rank_store=market_rank_store,
            )
            panel_preload.frames_by_stock.clear()
            panel_preload.frames_by_stock.update(
                {
                    code: group.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
                    for code, group in panel_with_rank.groupby("stock_code", sort=False)
                }
            )
            price_cache = _adapt_panel_price_cache(
                panel_preload.frames_by_stock,
                start_date=panel_start_read,
                end_date=panel_end_read,
                n_jobs=int(cfg.joblib.n_jobs or 1),
                cfg=cfg,
                cache_owner=cache_owner,
            )
            worker_market_rank_store = None
            log_info("market_rank_precompute 已注入 panel price_cache，单股阶段跳过 rank merge")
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
        market_rank_store=worker_market_rank_store,
        trade_state_runtime=trade_state_runtime,
        trade_calendar_cache=trade_calendar_cache,
        runtime_flags=worker_runtime_flags,
    )

    accumulator = BatchResultAccumulator()

    quiet_run = bool(cfg.run.quiet) or not sys.stdout.isatty()

    joblib_backend = batch_plan.backend
    thread_guard_msg = batch_plan.thread_guard_msg
    if thread_guard_msg:
        log_warn(thread_guard_msg)

    log_info(
        f"开始 Joblib 回测，共 {len(stock_code_list)} 支股票... n_jobs={n_jobs} backend={joblib_backend}"
    )
    run_serial_results = partial(
        _run_serial_batch_results,
        stock_code_list=stock_code_list,
        quiet_run=quiet_run,
        start_time=start_time,
        end_time=end_time,
        trade_func=trade_func,
        serial_strategy=serial_strategy,
        single_stock_run_kwargs=single_stock_run_kwargs,
    )
    run_start = time.perf_counter()
    if batch_plan.should_run_serial:
        results_iter = run_serial_results()
    else:
        worker_cfg = _build_parallel_worker_cfg(cfg, fast_pipeline=fast_pipeline, write_outputs=write_outputs)
        shared_worker_df_cache_limit = _worker_df_cache_limit(
            price_cache=price_cache,
            stock_count=len(stock_code_list),
            n_jobs=n_jobs,
        )
        run_parallel_results = partial(
            _run_parallel_batch_results,
            stock_code_list=stock_code_list,
            quiet_run=quiet_run,
            n_jobs=n_jobs,
            batch_size=batch_size,
            start_time=start_time,
            end_time=end_time,
            trade_func=trade_func,
            strategy_module_name=strategy_module_name,
            session_token=session_token,
            runtime_flags=worker_runtime_flags,
            worker_spec=worker_spec,
            compute_metrics=compute_metrics,
            fast_pipeline=fast_pipeline,
            execution_policy=execution_policy,
            resolved_window=resolved_window,
            worker_cfg=worker_cfg,
            price_cache=price_cache,
            shared_worker_df_cache_limit=shared_worker_df_cache_limit,
            stock_industry_map=stock_industry_map,
            market_rank_store=market_rank_store,
            single_stock_run_kwargs=single_stock_run_kwargs,
        )
        results_iter = _run_parallel_results_with_fallback(
            batch_plan.backend_policy,
            run_parallel_results=run_parallel_results,
            run_serial_results=run_serial_results,
        )
    collect_start = time.perf_counter()

    for item in results_iter:
        accumulator.collect(item, fast_pipeline=fast_pipeline)
    _record_stage("batch_collect_results", time.perf_counter() - collect_start)
    _record_stage("batch_worker_run_total", time.perf_counter() - run_start)

    log_info("[OK] 批量回测完成")

    accumulator.log_diagnostics(
        offset_days=offset_days,
        quiet=bool(cfg.run.quiet),
        profile_timing=profile_timing,
    )
    return accumulator.to_batch_result(stage_timings=stage_timings)


def run_backtest_all_stocks(
    start_time: str, end_time: str, trade_func: callable, *,
    execution_policy=None, compute_metrics_override: bool | None = None, ctx,
) -> BatchBacktestResult:
    """批量回测所有股票。"""
    cache_owner = BatchSharedCacheOwner(logger=getattr(ctx, "logger", None))
    primary_error: BaseException | None = None
    try:
        return _run_backtest_all_stocks_impl(
            start_time, end_time, trade_func, execution_policy=execution_policy,
            compute_metrics_override=compute_metrics_override, ctx=ctx, cache_owner=cache_owner)
    except BaseException as exc:
        primary_error = exc
        raise
    finally:
        cache_owner.close(stage="run_exit", primary_error=primary_error)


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
