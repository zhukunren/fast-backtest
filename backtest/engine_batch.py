"""
Batch backtest orchestration extracted from backtest.engine.
"""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import is_dataclass, replace
import os
import sys
from pathlib import Path

import pandas as pd

from core.constants import DIRECTION_BUY, SIGNAL_COL_DIRECTION
from core.exceptions import ConfigurationError
from core.global_store import MemoryStore, require_store
from core.logging_utils import log_info, log_warn
from core.market_rules import register_st_codes
from core.pipeline_io import is_fast_pipeline, should_write_outputs
from core.runtime_reset import reset_runtime_state
from core.strategy_runtime import load_strategy_cached
from data import compute_trade_date_offset, get_all_stocks

from .engine_one_stock import backtest_one_stock

# Keep a module-level reset hook name so tests and local patches can intercept
# worker runtime resets without changing the underlying implementation.
reset_all = reset_runtime_state

_BATCH_WORKER_PARAMS: dict[str, object] = {}
_BATCH_WORKER_SHARED_PROXY: object | None = None
_BATCH_WORKER_SHARED_PROXY_KEY: tuple[tuple[str, str], ...] | None = None
_BATCH_WORKER_STRATEGY_KEY: tuple[str | None, str, str, int] | None = None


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


class _WorkerSharedPriceCacheProxy:
    def __init__(self, shared_cache: object, *, max_entries: int = 128) -> None:
        self._shared_cache = shared_cache
        self._max_entries = max(1, int(max_entries))
        self._cache: OrderedDict[tuple[str, str, str], pd.DataFrame] = OrderedDict()

    def slice_df(self, stock_code: str, start_date: str, end_date: str) -> pd.DataFrame | None:
        key = (str(stock_code).strip(), str(start_date), str(end_date))
        base_df = self._cache.get(key)
        if base_df is None:
            base_df = self._shared_cache.slice_df(key[0], key[1], key[2])
            if base_df is None:
                return None
            self._cache[key] = base_df
            if len(self._cache) > self._max_entries:
                self._cache.popitem(last=False)
        else:
            self._cache.move_to_end(key)

        if bool(getattr(pd.options.mode, "copy_on_write", False)):
            return base_df.copy(deep=False)
        return base_df.copy(deep=True)


def _worker_df_cache_limit(
    *,
    price_cache: object | None = None,
    stock_count: int = 0,
    n_jobs: int = 1,
) -> int:
    raw = os.environ.get("BATCH_PRICE_DF_CACHE_SIZE")
    if raw is not None and str(raw).strip():
        try:
            return max(1, int(str(raw).strip()))
        except Exception:
            pass

    total_entries = max(0, int(stock_count or 0))
    if total_entries <= 0:
        try:
            total_entries = max(0, int(len(price_cache)))  # type: ignore[arg-type]
        except Exception:
            total_entries = 0
    if total_entries <= 0:
        return 128

    worker_count = max(1, int(n_jobs or 1))
    per_worker = max(1, (total_entries + worker_count - 1) // worker_count)
    buffer_entries = max(16, per_worker // 8)
    return max(128, min(total_entries, per_worker + buffer_entries))


def _build_parallel_worker_cfg(cfg, *, fast_pipeline: bool, write_outputs: bool):
    if write_outputs or (not fast_pipeline) or (not is_dataclass(cfg)):
        return cfg
    try:
        repo_root = Path(getattr(cfg.paths, "repo_root"))
        stable_root = repo_root / "output" / "_batch_worker_shared"
        return replace(
            cfg,
            strategy=replace(cfg.strategy, module=""),
            paths=replace(
                cfg.paths,
                data_root=stable_root,
                signal_data=stable_root / "signal_data",
                stock_data=stable_root / "stock_data",
                trade_data=stable_root / "trade_data",
                return_date=stable_root / "return_date",
                return_date_with_returns=stable_root / "return_date_with_returns",
                net_value_unique_date=stable_root / "net_value_unique_date",
            ),
        )
    except Exception:
        return cfg


def _normalize_stock_code_key(value: object) -> str:
    return str(value or "").strip().upper()


def _should_attach_industry_to_signals(cfg) -> bool:
    portfolio_cfg = getattr(cfg, "portfolio", None)
    if portfolio_cfg is None:
        return False
    if not bool(getattr(portfolio_cfg, "enable_group_diversify", False)):
        return False
    group_by = str(getattr(portfolio_cfg, "diversify_group_by", "none") or "").strip().lower()
    return group_by == "industry"


def _build_stock_industry_map_from_df(
    universe_df: pd.DataFrame,
    *,
    stock_code_list: list[str] | None = None,
) -> dict[str, object]:
    if universe_df is None or universe_df.empty:
        return {}
    if "stock_code" not in universe_df.columns or "industry" not in universe_df.columns:
        return {}

    work_df = universe_df.loc[:, ["stock_code", "industry"]].copy()
    work_df["stock_code"] = work_df["stock_code"].map(_normalize_stock_code_key)
    work_df = work_df.loc[work_df["stock_code"].ne("")]

    if stock_code_list:
        keep_codes = {
            _normalize_stock_code_key(code)
            for code in stock_code_list
            if _normalize_stock_code_key(code)
        }
        work_df = work_df.loc[work_df["stock_code"].isin(keep_codes)]

    if work_df.empty:
        return {}

    work_df = work_df.drop_duplicates(subset=["stock_code"], keep="first").reset_index(drop=True)
    return {
        stock_code: industry
        for stock_code, industry in work_df[["stock_code", "industry"]].itertuples(index=False, name=None)
    }


def _load_stock_industry_map(
    *,
    cfg,
    stock_code_list: list[str],
    universe_df: pd.DataFrame | None = None,
) -> dict[str, object]:
    if universe_df is None:
        universe_df = get_all_stocks(cfg=cfg)
    return _build_stock_industry_map_from_df(
        universe_df,
        stock_code_list=stock_code_list,
    )


def _ensure_batch_worker_runtime(strategy_module_name: str | None, spec) -> None:
    global _BATCH_WORKER_STRATEGY_KEY
    params = _BATCH_WORKER_PARAMS
    if not params:
        raise RuntimeError("batch worker params not initialized")

    module_key = str(strategy_module_name or "").strip() or None
    cfg = params.get("cfg")
    runtime_key = (
        module_key,
        str(params.get("start_time") or ""),
        str(params.get("end_time") or ""),
        int(getattr(getattr(cfg, "backtest", None), "offset_days", 0) or 0),
    )
    if _BATCH_WORKER_STRATEGY_KEY != runtime_key:
        if _BATCH_WORKER_STRATEGY_KEY is not None:
            reset_all(
                strategy=params.get("strategy"),
                clear_strategy_cache=True,
            )
        strategy = None
        trade_func = params.get("trade_func")
        if module_key:
            strategy = load_strategy_cached(module_key)
            trade_func = getattr(strategy, "trade_function", None)
            if not callable(trade_func):
                raise ConfigurationError(f"策略缺少可调用的 trade_function: {module_key}")
        params["strategy"] = strategy
        params["trade_func"] = trade_func
        params["strategy_module_name"] = strategy_module_name
        _BATCH_WORKER_STRATEGY_KEY = runtime_key
    params["spec"] = spec


def _init_batch_worker(
    start_time: str,
    end_time: str,
    trade_func: callable | None,
    compute_metrics: bool,
    return_payload: bool,
    return_status: bool,
    execution_policy,
    resolved_window,
    aggregate_t1_stats: bool,
    offset_clamp_log: bool,
    cfg,
    price_cache: object | None,
    worker_df_cache_limit: int | None,
    stock_industry_map: Mapping[str, object] | None = None,
) -> None:
    global _BATCH_WORKER_PARAMS, _BATCH_WORKER_SHARED_PROXY, _BATCH_WORKER_SHARED_PROXY_KEY, _BATCH_WORKER_STRATEGY_KEY
    worker_price_cache = price_cache
    if hasattr(pd.options.mode, "copy_on_write"):
        pd.options.mode.copy_on_write = True
    if hasattr(price_cache, "slice_df") and hasattr(price_cache, "signature"):
        cache_key = price_cache.signature()
        if _BATCH_WORKER_SHARED_PROXY is None or _BATCH_WORKER_SHARED_PROXY_KEY != cache_key:
            _BATCH_WORKER_SHARED_PROXY = _WorkerSharedPriceCacheProxy(
                price_cache,
                max_entries=int(worker_df_cache_limit or 128),
            )
            _BATCH_WORKER_SHARED_PROXY_KEY = cache_key
        worker_price_cache = _BATCH_WORKER_SHARED_PROXY
    else:
        _BATCH_WORKER_SHARED_PROXY = None
        _BATCH_WORKER_SHARED_PROXY_KEY = None

    _BATCH_WORKER_STRATEGY_KEY = None

    _BATCH_WORKER_PARAMS = {
        "start_time": start_time,
        "end_time": end_time,
        "trade_func": trade_func,
        "compute_metrics": compute_metrics,
        "return_payload": return_payload,
        "return_status": return_status,
        "execution_policy": execution_policy,
        "resolved_window": resolved_window,
        "strategy_module_name": None,
        "aggregate_t1_stats": aggregate_t1_stats,
        "offset_clamp_log": offset_clamp_log,
        "cfg": cfg,
        "spec": None,
        "price_cache": worker_price_cache,
        "stock_industry_map": dict(stock_industry_map or {}),
        "strategy": None,
    }


def _run_batch_single_stock(
    stock_code: str,
    start_time: str,
    end_time: str,
    trade_func: callable | None,
    *,
    strategy=None,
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
    price_cache: object | None = None,
    stock_industry_map: Mapping[str, object] | None = None,
):
    item = backtest_one_stock(
        stock_code,
        start_time,
        end_time,
        trade_func,
        strategy=strategy,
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
        price_cache=price_cache,
        stock_industry_map=stock_industry_map,
    )
    if not return_payload or not isinstance(item, dict) or "summary" not in item:
        return item
    return {
        "summary": item["summary"],
        "stock_code": item.get("stock_code"),
        "signal_df": item.get("signal_df"),
        "price_df": _compact_batch_price_payload(item.get("price_df")),
    }


def _run_batch_single_stock_worker(stock_code: str, strategy_module_name: str | None, spec):
    _ensure_batch_worker_runtime(strategy_module_name, spec)
    params = _BATCH_WORKER_PARAMS
    return _run_batch_single_stock(
        stock_code,
        params["start_time"],
        params["end_time"],
        params["trade_func"],
        strategy=params.get("strategy"),
        compute_metrics=bool(params["compute_metrics"]),
        return_payload=bool(params["return_payload"]),
        return_status=bool(params["return_status"]),
        execution_policy=params["execution_policy"],
        resolved_window=params["resolved_window"],
        strategy_module_name=params["strategy_module_name"],
        aggregate_t1_stats=bool(params["aggregate_t1_stats"]),
        offset_clamp_log=bool(params["offset_clamp_log"]),
        cfg=params["cfg"],
        spec=params["spec"],
        price_cache=params["price_cache"],
        stock_industry_map=params.get("stock_industry_map"),
    )


def build_backtest_universe_df(*, cfg) -> pd.DataFrame:
    all_stocks = get_all_stocks(cfg=cfg)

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
    return all_stocks.loc[cond].reset_index(drop=True)


def resolve_backtest_stock_codes(*, cfg) -> list[str]:
    universe_df = build_backtest_universe_df(cfg=cfg)
    return universe_df["stock_code"].astype(str).tolist()


def _requires_thread_backend(price_cache: object | None) -> bool:
    return price_cache is not None and not hasattr(price_cache, "slice_df")


def _available_price_cache_codes(price_cache: object | None) -> set[str] | None:
    if price_cache is None:
        return None
    if isinstance(price_cache, Mapping):
        out: set[str] = set()
        try:
            for raw_code, value in price_cache.items():
                code = str(raw_code or "").strip()
                if code == "" or value is None:
                    continue
                out.add(code)
        except Exception:
            return None
        return out
    if hasattr(price_cache, "signature"):
        try:
            entries = price_cache.signature()
        except Exception:
            return None
        out: set[str] = set()
        for entry in entries:
            if not isinstance(entry, tuple) or not entry:
                return None
            code = str(entry[0] or "").strip()
            if code:
                out.add(code)
        return out
    return None


def _thread_backend_mysql_guard_message(
    *,
    price_cache: object | None,
    stock_code_list: list[str],
    n_jobs: int,
) -> str | None:
    if max(1, int(n_jobs or 1)) <= 1:
        return None

    available_codes = _available_price_cache_codes(price_cache)
    normalized_codes = [str(code or "").strip() for code in stock_code_list if str(code or "").strip()]
    if not normalized_codes:
        return None

    if available_codes is not None:
        missing_codes = [code for code in normalized_codes if code not in available_codes]
        if not missing_codes:
            return None
        unique_missing = sorted(set(missing_codes), key=str.casefold)
        sample = ", ".join(unique_missing[:5])
        coverage_msg = (
            f"price_cache 未覆盖全部股票（缺失 {len(unique_missing)} 支，sample={sample}）"
        )
    elif price_cache is None:
        coverage_msg = "未提供 price_cache"
    else:
        coverage_msg = f"无法证明 {type(price_cache).__name__} 已覆盖全部股票"

    return (
        "检测到 n_jobs>1 且 backend=threading，但 "
        f"{coverage_msg}，worker 仍可能回退到 MySQL 实时读取。"
        "当前 data/mysql_support 将 SQLAlchemy engine 固定为 "
        "pool_size=1, max_overflow=0，多线程会共享单连接池并导致读取近似串行；"
        "已显式回退串行模式。建议保留 loky，或预加载完整 SharedPriceFrameCache/price_cache，"
        "或将 n_jobs=1。"
    )


def _resolve_parallel_backend(
    backend_name: str,
    *,
    price_cache: object | None,
    stock_code_list: list[str],
    n_jobs: int,
) -> tuple[str, str | None]:
    if str(backend_name).strip().lower() != "threading":
        return backend_name, None
    guard_msg = _thread_backend_mysql_guard_message(
        price_cache=price_cache,
        stock_code_list=stock_code_list,
        n_jobs=n_jobs,
    )
    if guard_msg is not None:
        return "serial", guard_msg
    return "threading", None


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

    universe_df: pd.DataFrame | None = None
    if getattr(ctx, "stock_code_list", None) is not None:
        stock_code_list = list(ctx.stock_code_list)
    else:
        universe_df = build_backtest_universe_df(cfg=cfg)
        stock_code_list = universe_df["stock_code"].astype(str).tolist()
    price_cache = getattr(ctx, "price_cache", None)
    stock_industry_map: Mapping[str, object] | None = None
    if _should_attach_industry_to_signals(cfg):
        stock_industry_map = _load_stock_industry_map(
            cfg=cfg,
            stock_code_list=stock_code_list,
            universe_df=universe_df,
        )

    compute_metrics = cfg.run.compute_metrics
    if compute_metrics_override is not None:
        compute_metrics = compute_metrics_override
    if execution_policy is None:
        execution_policy = ctx.execution_policy
    n_jobs = cfg.joblib.n_jobs
    batch_size = cfg.joblib.batch_size
    worker_cfg = _build_parallel_worker_cfg(cfg, fast_pipeline=fast_pipeline, write_outputs=write_outputs)
    shared_worker_df_cache_limit = _worker_df_cache_limit(
        price_cache=price_cache,
        stock_count=len(stock_code_list),
        n_jobs=int(n_jobs or 1),
    )

    backend_env_raw = os.environ.get("JOBLIB_BACKEND")
    if backend_env_raw is None or str(backend_env_raw).strip() == "":
        # Default to loky for CPU-bound workloads; allow explicit override via JOBLIB_BACKEND.
        joblib_backend = "loky"
    else:
        joblib_backend = str(backend_env_raw).strip().lower()
    if joblib_backend not in {"loky", "threading"}:
        joblib_backend = "loky"
    if _requires_thread_backend(price_cache) and int(n_jobs) > 1 and joblib_backend == "loky":
        # In-memory OHLCV cache is cheap to share across threads but very expensive
        # to pickle/copy into loky worker processes on Windows.
        joblib_backend = "threading"
    joblib_backend, thread_guard_msg = _resolve_parallel_backend(
        joblib_backend,
        price_cache=price_cache,
        stock_code_list=stock_code_list,
        n_jobs=int(n_jobs or 1),
    )
    if thread_guard_msg:
        log_warn(thread_guard_msg)
    log_info(
        f"开始 Joblib 回测，共 {len(stock_code_list)} 支股票... n_jobs={n_jobs} backend={joblib_backend}"
    )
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

    quiet_run = bool(cfg.run.quiet) or not sys.stdout.isatty()

    def _iter_stock_codes():
        return stock_code_list if quiet_run else tqdm(stock_code_list)

    def _run_serial_results():
        return (
            _run_batch_single_stock(
                code,
                start_time,
                end_time,
                trade_func,
                strategy=None,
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
                price_cache=price_cache,
                stock_industry_map=stock_industry_map,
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
            parallel_kwargs["inner_max_num_threads"] = 1
            parallel_kwargs["initializer"] = _init_batch_worker
            parallel_kwargs["initargs"] = (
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
            )
            return Parallel(
                **parallel_kwargs,
            )(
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
                price_cache=price_cache,
                stock_industry_map=stock_industry_map,
            )
            for code in _iter_stock_codes()
        )

    if int(n_jobs) == 1 or joblib_backend == "serial":
        results_iter = _run_serial_results()
    else:
        if joblib_backend == "loky":
            try:
                results_iter = _run_parallel_results("loky")
            except PermissionError as exc:
                log_warn(f"Joblib loky 初始化失败，尝试回退 threading backend: {exc}")
                fallback_backend, fallback_guard_msg = _resolve_parallel_backend(
                    "threading",
                    price_cache=price_cache,
                    stock_code_list=stock_code_list,
                    n_jobs=int(n_jobs or 1),
                )
                if fallback_guard_msg:
                    log_warn(f"Joblib loky 初始化失败后禁止回退 threading: {fallback_guard_msg}")
                    results_iter = _run_serial_results()
                else:
                    try:
                        results_iter = _run_parallel_results("threading")
                    except PermissionError as thread_exc:
                        log_warn(f"Joblib threading 初始化失败，已回退串行模式: {thread_exc}")
                        results_iter = _run_serial_results()
        else:
            try:
                results_iter = _run_parallel_results(joblib_backend)
            except PermissionError as exc:
                log_warn(f"Joblib {joblib_backend} 初始化失败，已回退串行模式: {exc}")
                results_iter = _run_serial_results()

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
