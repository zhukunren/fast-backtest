"""
Worker lifecycle helpers for batch backtest orchestration.
"""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass, is_dataclass, replace
import os
from pathlib import Path
import re
import warnings

import pandas as pd

from core.constants import DIRECTION_BUY, SIGNAL_COL_BUY, SIGNAL_COL_BUY_RAW, SIGNAL_COL_DIRECTION
from core.exceptions import ConfigurationError
from core.runtime_flags import RuntimeFlags, runtime_flags_snapshot_scope
from runtime_lifecycle.reset import reset_runtime_state
from strategies.runtime_resolver import load_strategy_cached

from .engine_one_stock import backtest_one_stock


reset_all = reset_runtime_state


@dataclass
class BatchWorkerRuntime:
    params: dict[str, object]
    shared_proxy: object | None = None
    shared_proxy_key: tuple[tuple[str, str], ...] | None = None
    strategy_key: tuple[str | None, str, str, int] | None = None
    session_token: str | None = None


_WORKER_RUNTIME: BatchWorkerRuntime | None = BatchWorkerRuntime(params={})


def _get_worker_runtime() -> BatchWorkerRuntime:
    global _WORKER_RUNTIME
    if _WORKER_RUNTIME is None:
        _WORKER_RUNTIME = BatchWorkerRuntime(params={})
    return _WORKER_RUNTIME


def _set_worker_runtime(runtime: BatchWorkerRuntime | None) -> None:
    global _WORKER_RUNTIME
    _WORKER_RUNTIME = runtime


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
    buy_mask = None
    for col in (SIGNAL_COL_BUY, SIGNAL_COL_BUY_RAW):
        if col in payload.columns:
            col_mask = payload[col].fillna(False).to_numpy(dtype=bool, copy=False)
            buy_mask = col_mask if buy_mask is None else (buy_mask | col_mask)
    if buy_mask is None and SIGNAL_COL_DIRECTION in payload.columns:
        buy_mask = (payload[SIGNAL_COL_DIRECTION] == DIRECTION_BUY).to_numpy(dtype=bool, copy=False)
    if buy_mask is not None and buy_mask.any():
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


def _price_cache_uses_worker_shared_proxy(price_cache: object | None) -> bool:
    marker = getattr(price_cache, "worker_shared_proxy_enabled", None)
    if marker is not None:
        return bool(marker)
    return hasattr(price_cache, "slice_df") and hasattr(price_cache, "signature")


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
    if _price_cache_uses_worker_shared_proxy(price_cache):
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
    market_rank_store: object | None = None,
    trade_state_runtime=None,
    trade_calendar_cache=None,
) -> dict[str, object]:
    params: dict[str, object] = {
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
        "market_rank_store": market_rank_store,
        "strategy": None,
    }
    if trade_state_runtime is not None:
        params["trade_state_runtime"] = trade_state_runtime
    if trade_calendar_cache is not None:
        params["trade_calendar_cache"] = trade_calendar_cache
    return params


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
    runtime = _get_worker_runtime()
    params = runtime.params
    if not params:
        raise RuntimeError("batch worker params not initialized")
    return params


def _build_batch_worker_run_kwargs(params: Mapping[str, object]) -> dict[str, object]:
    kwargs: dict[str, object] = {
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
        "market_rank_store": params.get("market_rank_store"),
    }
    if params.get("trade_state_runtime") is not None:
        kwargs["trade_state_runtime"] = params["trade_state_runtime"]
    if params.get("trade_calendar_cache") is not None:
        kwargs["trade_calendar_cache"] = params["trade_calendar_cache"]
    return kwargs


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
    session_token: str | None = None,
) -> None:
    runtime = _get_worker_runtime()
    if runtime.strategy_key is not None:
        reset_all(
            strategy=params.get("strategy"),
            clear_strategy_cache=True,
        )
    from backtest.trade_state_machine import create_trade_state_runtime
    from data.trade_calendar import create_trade_calendar_cache

    params["trade_state_runtime"] = create_trade_state_runtime()
    params["trade_calendar_cache"] = create_trade_calendar_cache()
    strategy, trade_func = _resolve_batch_worker_strategy_state(
        params,
        strategy_module_name=strategy_module_name,
    )
    params["strategy"] = strategy
    params["trade_func"] = trade_func
    params["strategy_module_name"] = strategy_module_name
    runtime.params = params
    runtime.strategy_key = runtime_key
    runtime.session_token = session_token


def _ensure_batch_worker_runtime(
    strategy_module_name: str | None,
    spec,
    *,
    session_token: str | None = None,
) -> None:
    """
    Ensure worker strategy/runtime state matches the current batch runtime key.

    When the strategy module or backtest window changes, the previous worker
    runtime is reset before loading the next strategy so process-global caches
    do not leak across logically separate batch runs.
    """
    runtime = _get_worker_runtime()
    params = _require_batch_worker_params()

    runtime_key = _build_batch_worker_runtime_key(params, strategy_module_name)
    normalized_session_token = str(session_token or "").strip() or None
    if runtime.strategy_key != runtime_key or runtime.session_token != normalized_session_token:
        _apply_batch_worker_runtime_state(
            params,
            runtime_key=runtime_key,
            strategy_module_name=strategy_module_name,
            session_token=normalized_session_token,
        )
    params["spec"] = spec
    runtime.params = params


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
    market_rank_store: object | None = None,
) -> None:
    """
    Initialize per-worker static state for a batch run.

    Shared price caches are wrapped once per shared-cache signature so worker
    processes can reuse the proxy across strategy swaps, while strategy/runtime
    state is reset to be re-resolved by `_ensure_batch_worker_runtime()`.
    """
    runtime = _get_worker_runtime()

    if hasattr(pd.options.mode, "copy_on_write"):
        pd.options.mode.copy_on_write = True
    (
        worker_price_cache,
        shared_proxy,
        shared_proxy_key,
    ) = _resolve_worker_price_cache_state(
        price_cache,
        worker_df_cache_limit=worker_df_cache_limit,
        shared_proxy=runtime.shared_proxy,
        shared_proxy_key=runtime.shared_proxy_key,
    )

    _set_worker_runtime(
        BatchWorkerRuntime(
            params=_build_batch_worker_params(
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
                market_rank_store=market_rank_store,
            ),
            shared_proxy=shared_proxy,
            shared_proxy_key=shared_proxy_key,
            strategy_key=None,
        )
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
    market_rank_store: object | None = None,
    trade_state_runtime=None,
    trade_calendar_cache=None,
    runtime_flags: RuntimeFlags | None = None,
):
    with runtime_flags_snapshot_scope(runtime_flags):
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
            market_rank_store=market_rank_store,
            trade_state_runtime=trade_state_runtime,
            trade_calendar_cache=trade_calendar_cache,
        )
    if not return_payload or not isinstance(item, dict) or "summary" not in item:
        return item
    return {
        "summary": item["summary"],
        "stock_code": item.get("stock_code"),
        "signal_df": item.get("signal_df"),
        "runtime_signal_df": item.get("runtime_signal_df"),
        "price_df": _compact_batch_price_payload(item.get("price_df")),
    }


def _run_batch_single_stock_worker(
    stock_code: str,
    strategy_module_name: str | None,
    spec,
    session_token: str | None = None,
    runtime_flags: RuntimeFlags | None = None,
):
    with runtime_flags_snapshot_scope(runtime_flags), _suppress_strategy_module_warnings(
        strategy_module_name
    ):
        _ensure_batch_worker_runtime(
            strategy_module_name,
            spec,
            session_token=session_token,
        )
        params = _require_batch_worker_params()
        return _run_batch_single_stock(
            stock_code,
            params["start_time"],
            params["end_time"],
            params["trade_func"],
            runtime_flags=runtime_flags,
            **_build_batch_worker_run_kwargs(params),
        )


__all__ = [
    "BatchWorkerRuntime",
    "_WORKER_RUNTIME",
    "_WorkerSharedPriceCacheProxy",
    "_build_batch_worker_params",
    "_build_batch_worker_run_kwargs",
    "_build_batch_worker_runtime_key",
    "_build_parallel_worker_cfg",
    "_apply_batch_worker_runtime_state",
    "_ensure_batch_worker_runtime",
    "_get_worker_runtime",
    "_init_batch_worker",
    "_price_cache_uses_worker_shared_proxy",
    "_require_batch_worker_params",
    "_resolve_batch_worker_strategy_state",
    "_resolve_worker_price_cache_state",
    "_run_batch_single_stock",
    "_run_batch_single_stock_worker",
    "_set_worker_runtime",
    "_suppress_strategy_module_warnings",
    "_worker_df_cache_limit",
    "reset_all",
]
