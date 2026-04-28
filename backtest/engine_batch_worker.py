"""
Worker lifecycle helpers for batch backtest orchestration.
"""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import is_dataclass, replace
import os
from pathlib import Path
import re
import warnings

import pandas as pd

from core.constants import DIRECTION_BUY, SIGNAL_COL_DIRECTION
from core.exceptions import ConfigurationError
from core.output_utils import is_fast_pipeline
from core.runtime_reset import reset_runtime_state
from core.strategy_runtime import load_strategy_cached

from .engine_one_stock import backtest_one_stock


reset_all = reset_runtime_state

_BATCH_WORKER_PARAMS: dict[str, object] = {}
_BATCH_WORKER_SHARED_PROXY: object | None = None
_BATCH_WORKER_SHARED_PROXY_KEY: tuple[tuple[str, str], ...] | None = None
_BATCH_WORKER_STRATEGY_KEY: tuple[str | None, str, str, int] | None = None


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return str(raw).strip().lower() not in {"0", "false", "no", "off", ""}


def _warning_module_patterns(module: str | None) -> tuple[str, ...]:
    token = str(module or "").strip()
    patterns: set[str] = set()
    if token:
        patterns.add(rf"^{re.escape(token)}(?:$|\.)")
        if token.startswith("strategies."):
            patterns.add(r"^strategies(?:\.|$)")
        if token.endswith(".py") or "/" in token or "\\" in token:
            patterns.add(r"^strategy_module_")
    else:
        patterns.add(r"^strategies(?:\.|$)")
        patterns.add(r"^strategy_module_")
    return tuple(sorted(patterns))


@contextmanager
def _suppress_strategy_module_warnings(module: str | None):
    if not _bool_env("MULTI_STRATEGY_SUPPRESS_STRATEGY_WARNINGS", True):
        yield
        return
    with warnings.catch_warnings():
        for pattern in _warning_module_patterns(module):
            warnings.filterwarnings("ignore", category=Warning, module=pattern)
        yield


def _compact_batch_price_payload(price_df: pd.DataFrame | None) -> pd.DataFrame | None:
    if not isinstance(price_df, pd.DataFrame) or price_df.empty:
        return None
    payload = price_df
    if SIGNAL_COL_DIRECTION in payload.columns:
        buy_mask = (payload[SIGNAL_COL_DIRECTION] == DIRECTION_BUY).to_numpy(dtype=bool, copy=False)
        if buy_mask.any():
            first_buy_pos = int(buy_mask.argmax())
            if first_buy_pos > 0:
                payload = payload.iloc[first_buy_pos - 1:]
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


def _resolve_worker_price_cache_state(
    price_cache: object | None,
    *,
    worker_df_cache_limit: int | None,
    shared_proxy: object | None,
    shared_proxy_key: tuple[tuple[str, str], ...] | None,
) -> tuple[object | None, object | None, tuple[tuple[str, str], ...] | None]:
    worker_price_cache = price_cache
    next_shared_proxy = None
    next_shared_proxy_key = None
    if hasattr(price_cache, "slice_df") and hasattr(price_cache, "signature"):
        cache_key = price_cache.signature()
        if shared_proxy is None or shared_proxy_key != cache_key:
            shared_proxy = _WorkerSharedPriceCacheProxy(
                price_cache,
                max_entries=int(worker_df_cache_limit or 128),
            )
        next_shared_proxy = shared_proxy
        next_shared_proxy_key = cache_key
        worker_price_cache = shared_proxy
    return worker_price_cache, next_shared_proxy, next_shared_proxy_key


def _build_batch_worker_params(
    *,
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
    stock_industry_map: Mapping[str, object] | None,
) -> dict[str, object]:
    return {
        "start_time": start_time,
        "end_time": end_time,
        "base_trade_func": trade_func,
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
        "price_cache": price_cache,
        "stock_industry_map": dict(stock_industry_map or {}),
        "strategy": None,
    }


def _build_batch_worker_runtime_key(
    params: Mapping[str, object],
    strategy_module_name: str | None,
) -> tuple[str | None, str, str, int]:
    module_key = str(strategy_module_name or "").strip() or None
    cfg = params.get("cfg")
    return (
        module_key,
        str(params.get("start_time") or ""),
        str(params.get("end_time") or ""),
        int(getattr(getattr(cfg, "backtest", None), "offset_days", 0) or 0),
    )


def _require_batch_worker_params() -> dict[str, object]:
    params = _BATCH_WORKER_PARAMS
    if not params:
        raise RuntimeError("batch worker params not initialized")
    return params


def _build_batch_worker_run_kwargs(params: Mapping[str, object]) -> dict[str, object]:
    return {
        "strategy": params.get("strategy"),
        "compute_metrics": bool(params["compute_metrics"]),
        "return_payload": bool(params["return_payload"]),
        "return_status": bool(params["return_status"]),
        "execution_policy": params["execution_policy"],
        "resolved_window": params["resolved_window"],
        "strategy_module_name": params["strategy_module_name"],
        "aggregate_t1_stats": bool(params["aggregate_t1_stats"]),
        "offset_clamp_log": bool(params["offset_clamp_log"]),
        "cfg": params["cfg"],
        "spec": params["spec"],
        "price_cache": params["price_cache"],
        "stock_industry_map": params.get("stock_industry_map"),
    }


def _resolve_batch_worker_strategy_state(
    params: Mapping[str, object],
    *,
    strategy_module_name: str | None,
) -> tuple[object | None, object | None]:
    module_key = str(strategy_module_name or "").strip() or None
    strategy = None
    trade_func = params.get("base_trade_func", params.get("trade_func"))
    if module_key:
        strategy = load_strategy_cached(module_key)
        trade_func = getattr(strategy, "trade_function", None)
        if not callable(trade_func):
            raise ConfigurationError(f"策略缺少可调用的 trade_function: {module_key}")
    return strategy, trade_func


def _apply_batch_worker_runtime_state(
    params: dict[str, object],
    *,
    runtime_key: tuple[str | None, str, str, int],
    strategy_module_name: str | None,
) -> None:
    global _BATCH_WORKER_STRATEGY_KEY
    if _BATCH_WORKER_STRATEGY_KEY is not None:
        reset_all(
            strategy=params.get("strategy"),
            clear_strategy_cache=True,
        )
    strategy, trade_func = _resolve_batch_worker_strategy_state(
        params,
        strategy_module_name=strategy_module_name,
    )
    params["strategy"] = strategy
    params["trade_func"] = trade_func
    params["strategy_module_name"] = strategy_module_name
    _BATCH_WORKER_STRATEGY_KEY = runtime_key


def _ensure_batch_worker_runtime(strategy_module_name: str | None, spec) -> None:
    """
    Ensure worker strategy/runtime state matches the current batch runtime key.

    When the strategy module or backtest window changes, the previous worker
    runtime is reset before loading the next strategy so process-global caches
    do not leak across logically separate batch runs.
    """
    global _BATCH_WORKER_STRATEGY_KEY
    params = _require_batch_worker_params()

    runtime_key = _build_batch_worker_runtime_key(params, strategy_module_name)
    if _BATCH_WORKER_STRATEGY_KEY != runtime_key:
        _apply_batch_worker_runtime_state(
            params,
            runtime_key=runtime_key,
            strategy_module_name=strategy_module_name,
        )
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
    """
    Initialize per-worker static state for a batch run.

    Shared price caches are wrapped once per shared-cache signature so worker
    processes can reuse the proxy across strategy swaps, while strategy/runtime
    state is reset to be re-resolved by `_ensure_batch_worker_runtime()`.
    """
    global _BATCH_WORKER_PARAMS, _BATCH_WORKER_SHARED_PROXY, _BATCH_WORKER_SHARED_PROXY_KEY, _BATCH_WORKER_STRATEGY_KEY
    if hasattr(pd.options.mode, "copy_on_write"):
        pd.options.mode.copy_on_write = True
    (
        worker_price_cache,
        _BATCH_WORKER_SHARED_PROXY,
        _BATCH_WORKER_SHARED_PROXY_KEY,
    ) = _resolve_worker_price_cache_state(
        price_cache,
        worker_df_cache_limit=worker_df_cache_limit,
        shared_proxy=_BATCH_WORKER_SHARED_PROXY,
        shared_proxy_key=_BATCH_WORKER_SHARED_PROXY_KEY,
    )

    _BATCH_WORKER_STRATEGY_KEY = None
    _BATCH_WORKER_PARAMS = _build_batch_worker_params(
        start_time=start_time,
        end_time=end_time,
        trade_func=trade_func,
        compute_metrics=compute_metrics,
        return_payload=return_payload,
        return_status=return_status,
        execution_policy=execution_policy,
        resolved_window=resolved_window,
        aggregate_t1_stats=aggregate_t1_stats,
        offset_clamp_log=offset_clamp_log,
        cfg=cfg,
        price_cache=worker_price_cache,
        stock_industry_map=stock_industry_map,
    )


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
    with _suppress_strategy_module_warnings(strategy_module_name):
        _ensure_batch_worker_runtime(strategy_module_name, spec)
        params = _require_batch_worker_params()
        return _run_batch_single_stock(
            stock_code,
            params["start_time"],
            params["end_time"],
            params["trade_func"],
            **_build_batch_worker_run_kwargs(params),
        )


__all__ = [
    "_BATCH_WORKER_PARAMS",
    "_BATCH_WORKER_SHARED_PROXY",
    "_BATCH_WORKER_SHARED_PROXY_KEY",
    "_BATCH_WORKER_STRATEGY_KEY",
    "_WorkerSharedPriceCacheProxy",
    "_build_batch_worker_params",
    "_build_batch_worker_run_kwargs",
    "_build_batch_worker_runtime_key",
    "_build_parallel_worker_cfg",
    "_apply_batch_worker_runtime_state",
    "_ensure_batch_worker_runtime",
    "_init_batch_worker",
    "_require_batch_worker_params",
    "_resolve_batch_worker_strategy_state",
    "_resolve_worker_price_cache_state",
    "_run_batch_single_stock",
    "_run_batch_single_stock_worker",
    "_suppress_strategy_module_warnings",
    "_worker_df_cache_limit",
    "reset_all",
]
