"""
Universe/industry/backend helpers for batch backtest orchestration.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import os
from typing import Iterable

import pandas as pd

from trading.market_rules import register_st_codes
from core.logging import log_warn
from core.caching.price_frame import (
    normalize_price_cache_code,
    normalized_price_cache_codes,
    parse_price_cache_trade_day,
    slice_price_frame_by_date,
)
from core.universe import (
    UniverseResolution,
    build_config_universe_spec,
    build_runtime_symbols_universe_spec,
)
from data import get_all_stocks


def _normalize_stock_code_key(value: object) -> str:
    return normalize_price_cache_code(value)


def _normalized_nonempty_stock_codes(values: Iterable[object]) -> list[str]:
    out: list[str] = []
    for value in values:
        code = _normalize_stock_code_key(value)
        if code:
            out.append(code)
    return out


def _st_stock_mask(stock_name_series: pd.Series) -> pd.Series:
    return (
        stock_name_series.astype(str)
        .str.strip()
        .str.upper()
        .str.match(r"^[*＊]?\s*ST", na=False)
    )


def _should_attach_industry_to_signals(cfg) -> bool:
    portfolio_cfg = getattr(cfg, "portfolio", None)
    if portfolio_cfg is None:
        return False
    if not bool(getattr(portfolio_cfg, "enable_group_diversify", False)):
        return False
    group_by = str(getattr(portfolio_cfg, "diversify_group_by", "none") or "").strip().lower()
    return group_by == "industry"


def _normalize_stock_industry_frame(universe_df: pd.DataFrame) -> pd.DataFrame | None:
    if universe_df is None or universe_df.empty:
        return None
    if "stock_code" not in universe_df.columns or "industry" not in universe_df.columns:
        return None

    work_df = universe_df.loc[:, ["stock_code", "industry"]].copy()
    work_df["stock_code"] = work_df["stock_code"].map(_normalize_stock_code_key)
    work_df = work_df.loc[work_df["stock_code"].ne("")]
    if work_df.empty:
        return None
    return work_df


def _registered_st_stock_codes(all_stocks: pd.DataFrame, st_mask: pd.Series) -> set[str]:
    return set(_normalized_nonempty_stock_codes(all_stocks.loc[st_mask, "stock_code"]))


def _filter_stock_industry_frame_by_codes(
    work_df: pd.DataFrame,
    stock_code_list: list[str] | None,
) -> pd.DataFrame:
    if not stock_code_list:
        return work_df
    keep_codes = set(_normalized_nonempty_stock_codes(stock_code_list))
    return work_df.loc[work_df["stock_code"].isin(keep_codes)]


def _build_stock_industry_map_from_df(
    universe_df: pd.DataFrame,
    *,
    stock_code_list: list[str] | None = None,
) -> dict[str, object]:
    work_df = _normalize_stock_industry_frame(universe_df)
    if work_df is None:
        return {}

    work_df = _filter_stock_industry_frame_by_codes(work_df, stock_code_list)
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
    if not stock_code_list:
        return {}
    if universe_df is None:
        universe_df = get_all_stocks(cfg=cfg)
    return _build_stock_industry_map_from_df(
        universe_df,
        stock_code_list=stock_code_list,
    )


def build_backtest_universe_df(*, cfg) -> pd.DataFrame:
    all_stocks = get_all_stocks(cfg=cfg)
    st_mask: pd.Series | None = None
    st_codes: set[str] = set()
    stock_code_series = all_stocks["stock_code"].astype(str)

    if "stock_name" in all_stocks.columns:
        st_mask = _st_stock_mask(all_stocks["stock_name"])
        st_codes = _registered_st_stock_codes(all_stocks, st_mask)
    register_st_codes(st_codes)

    cond = pd.Series(True, index=all_stocks.index)
    if cfg.backtest.exclude_bj:
        cond &= ~(stock_code_series.str.contains("BJ", na=False))
    if cfg.backtest.exclude_st:
        if st_mask is None:
            log_warn("exclude_st=1 但股票池缺少 stock_name 列，已跳过名称 ST 过滤。")
        else:
            cond &= ~st_mask
    if cfg.backtest.universe_prefixes:
        cond &= stock_code_series.str.startswith(cfg.backtest.universe_prefixes)
    return all_stocks.loc[cond].reset_index(drop=True)


def _backtest_stock_code_list(universe_df: pd.DataFrame) -> list[str]:
    return universe_df["stock_code"].astype(str).tolist()


def resolve_backtest_stock_codes(*, cfg) -> list[str]:
    return list(resolve_backtest_universe(cfg=cfg).stock_code_list)


def resolve_backtest_universe(
    *,
    cfg,
    stock_code_list: Iterable[object] | None = None,
    strategy_spec: object | None = None,
) -> UniverseResolution:
    if stock_code_list is not None:
        raw_codes = list(stock_code_list)
        normalized_codes = tuple(_normalized_nonempty_stock_codes(raw_codes))
        return UniverseResolution(
            spec=build_runtime_symbols_universe_spec(
                symbols=normalized_codes,
                cfg=cfg,
                strategy_spec=strategy_spec,
            ),
            stock_code_list=normalized_codes,
            source="runtime.stock_code_list",
            metadata={
                "input_count": len(raw_codes),
                "resolved_count": len(normalized_codes),
            },
        )

    universe_df = build_backtest_universe_df(cfg=cfg)
    stock_codes = tuple(_backtest_stock_code_list(universe_df))
    return UniverseResolution(
        spec=build_config_universe_spec(cfg=cfg, strategy_spec=strategy_spec),
        stock_code_list=stock_codes,
        source="config.backtest",
        metadata={
            "stock_basic_rows_after_filters": int(len(universe_df)),
            "resolved_count": len(stock_codes),
        },
    )


@dataclass(frozen=True)
class BatchBackendPolicy:
    requested_mode: str
    candidate_backend: str
    effective_backend: str
    reason: str
    guard_message: str | None = None
    fallback_backends: tuple[str, ...] = ()
    fallback_guard_message: str | None = None

    @property
    def backend(self) -> str:
        return self.effective_backend

    @property
    def is_serial(self) -> bool:
        return self.effective_backend == "serial"


@dataclass(frozen=True)
class BatchPlan:
    stock_code_list: tuple[str, ...]
    n_jobs: int
    batch_size: object
    backend_policy: BatchBackendPolicy

    @property
    def backend(self) -> str:
        return self.backend_policy.backend

    @property
    def thread_guard_msg(self) -> str | None:
        return self.backend_policy.guard_message

    @property
    def should_run_serial(self) -> bool:
        return self.n_jobs <= 1 or self.backend_policy.is_serial


def _slice_batch_price_frame(
    cached_df: pd.DataFrame,
    *,
    stock_code: str,
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    return slice_price_frame_by_date(
        cached_df,
        stock_code=stock_code,
        start_date=start_date,
        end_date=end_date,
    )


class MappingPriceFrameCacheAdapter:
    requires_thread_backend = True
    worker_shared_proxy_enabled = False
    _batch_price_cache_adapter = True

    def __init__(
        self,
        price_cache: Mapping[object, pd.DataFrame],
        *,
        start_date: object | None = None,
        end_date: object | None = None,
    ) -> None:
        self._price_cache = price_cache
        self._full_window: tuple[pd.Timestamp, pd.Timestamp] | None = None
        if start_date is not None and end_date is not None:
            self._full_window = (
                parse_price_cache_trade_day(start_date),
                parse_price_cache_trade_day(end_date),
            )
        self._key_by_code: dict[str, object] = {}
        for raw_code, value in price_cache.items():
            code = _normalize_stock_code_key(raw_code)
            if code and value is not None and code not in self._key_by_code:
                self._key_by_code[code] = raw_code

    def __len__(self) -> int:
        return len(self._key_by_code)

    def available_codes(self) -> set[str]:
        return set(self._key_by_code)

    def slice_df(self, stock_code: str, start_date: str, end_date: str) -> pd.DataFrame | None:
        code = _normalize_stock_code_key(stock_code)
        raw_key = self._key_by_code.get(code)
        if raw_key is None:
            return None
        cached_df = self._price_cache.get(raw_key)
        if cached_df is None:
            return None
        if self._full_window is not None:
            start_ts = parse_price_cache_trade_day(start_date)
            end_ts = parse_price_cache_trade_day(end_date)
            if (start_ts, end_ts) == self._full_window:
                return cached_df.copy(deep=False).reset_index(drop=True)
        return _slice_batch_price_frame(
            cached_df,
            stock_code=code,
            start_date=start_date,
            end_date=end_date,
        )


class SlicePriceFrameCacheAdapter:
    _batch_price_cache_adapter = True

    def __init__(self, price_cache: object) -> None:
        self._price_cache = price_cache
        self.requires_thread_backend = bool(getattr(price_cache, "requires_thread_backend", False))
        self.worker_shared_proxy_enabled = hasattr(price_cache, "signature")

    def __len__(self) -> int:
        try:
            return int(len(self._price_cache))  # type: ignore[arg-type]
        except Exception:
            return 0

    def available_codes(self) -> set[str] | None:
        if not hasattr(self._price_cache, "signature"):
            return None
        try:
            entries = self._price_cache.signature()
        except Exception:
            return None
        return _signature_price_cache_codes(entries)

    def signature(self) -> tuple[tuple[str, str], ...]:
        return self._price_cache.signature()

    def slice_df(self, stock_code: str, start_date: str, end_date: str) -> pd.DataFrame | None:
        return self._price_cache.slice_df(str(stock_code).strip(), str(start_date), str(end_date))


def adapt_batch_price_cache(
    price_cache: object | None,
    *,
    start_date: object | None = None,
    end_date: object | None = None,
) -> object | None:
    if price_cache is None:
        return None
    if bool(getattr(price_cache, "_batch_price_cache_adapter", False)):
        return price_cache
    if isinstance(price_cache, Mapping):
        return MappingPriceFrameCacheAdapter(price_cache, start_date=start_date, end_date=end_date)
    if hasattr(price_cache, "slice_df"):
        return SlicePriceFrameCacheAdapter(price_cache)
    return price_cache


def _requires_thread_backend(price_cache: object | None) -> bool:
    if price_cache is None:
        return False
    marker = getattr(price_cache, "requires_thread_backend", None)
    if marker is not None:
        return bool(marker)
    return not hasattr(price_cache, "slice_df")


def _normalize_parallel_backend_name(backend_name: object | None) -> str:
    normalized = str(backend_name or "").strip().lower()
    if normalized in {"loky", "threading"}:
        return normalized
    return "loky"


def _normalize_batch_backend_mode(backend_mode: object | None) -> str:
    normalized = str(backend_mode or "").strip().lower()
    if normalized in {"auto", "serial", "loky", "threading"}:
        return normalized
    return "auto"


def _select_batch_backend_candidate(
    requested_mode: str,
    *,
    n_jobs: int,
    price_cache: object | None,
) -> tuple[str, str]:
    if max(1, int(n_jobs or 1)) <= 1:
        return "serial", "single_job_serial"
    if requested_mode == "serial":
        return "serial", "requested_serial"
    if requested_mode == "threading":
        return "threading", "requested_threading"
    if _requires_thread_backend(price_cache):
        return "threading", "price_cache_requires_thread_backend"
    return "loky", f"requested_{requested_mode}" if requested_mode == "loky" else "auto_loky"


def _mapping_price_cache_codes(price_cache: Mapping[object, object]) -> set[str] | None:
    out: set[str] = set()
    try:
        for raw_code, value in price_cache.items():
            code = _normalize_stock_code_key(raw_code)
            if code == "" or value is None:
                continue
            out.add(code)
    except Exception:
        return None
    return out


def _signature_price_cache_codes(entries: object) -> set[str] | None:
    out: set[str] = set()
    for entry in entries:
        if not isinstance(entry, tuple) or not entry:
            return None
        code = _normalize_stock_code_key(entry[0])
        if code:
            out.add(code)
    return out


def _available_price_cache_codes(price_cache: object | None) -> set[str] | None:
    if price_cache is None:
        return None
    if isinstance(price_cache, Mapping):
        return _mapping_price_cache_codes(price_cache)
    if hasattr(price_cache, "available_codes"):
        try:
            codes = price_cache.available_codes()
        except Exception:
            return None
        if codes is None:
            return None
        return set(normalized_price_cache_codes(codes))
    if hasattr(price_cache, "signature"):
        try:
            entries = price_cache.signature()
        except Exception:
            return None
        return _signature_price_cache_codes(entries)
    return None


def _missing_price_cache_codes(
    stock_code_list: list[str],
    available_codes: set[str],
) -> list[str]:
    normalized_codes = _normalized_nonempty_stock_codes(stock_code_list)
    if not normalized_codes:
        return []
    return sorted(
        {code for code in normalized_codes if code not in available_codes},
        key=str.casefold,
    )


def _format_missing_price_cache_coverage_message(missing_codes: list[str]) -> str | None:
    if not missing_codes:
        return None
    sample = ", ".join(missing_codes[:5])
    return f"price_cache 未覆盖全部股票（缺失 {len(missing_codes)} 支，sample={sample}）"


def _format_thread_backend_mysql_guard_message(coverage_msg: str) -> str:
    return (
        "检测到 n_jobs>1 且 backend=threading，但 "
        f"{coverage_msg}，worker 仍可能回退到 MySQL 实时读取。"
        "当前 data/mysql_support 将 SQLAlchemy engine 固定为 "
        "pool_size=1, max_overflow=0，多线程会共享单连接池并导致读取近似串行；"
        "已显式回退串行模式。建议保留 loky，或预加载完整 SharedPriceFrameCache/price_cache，"
        "或将 n_jobs=1。"
    )


def _thread_backend_coverage_message(
    *,
    price_cache: object | None,
    stock_code_list: list[str],
) -> str | None:
    available_codes = _available_price_cache_codes(price_cache)
    if not stock_code_list:
        return None

    if available_codes is not None:
        missing_codes = _missing_price_cache_codes(stock_code_list, available_codes)
        return _format_missing_price_cache_coverage_message(missing_codes)
    if price_cache is None:
        return "未提供 price_cache"
    return f"无法证明 {type(price_cache).__name__} 已覆盖全部股票"


def _price_cache_estimated_rows(price_cache: object | None, stock_code: str) -> int:
    if price_cache is None:
        return 0
    code = _normalize_stock_code_key(stock_code)
    if isinstance(price_cache, Mapping):
        for raw_code, value in price_cache.items():
            if _normalize_stock_code_key(raw_code) == code:
                try:
                    return max(0, int(len(value)))  # type: ignore[arg-type]
                except Exception:
                    return 0
        return 0
    if hasattr(price_cache, "row_count"):
        try:
            return max(0, int(price_cache.row_count(code)))
        except Exception:
            return 0
    return 0


def _sort_stock_codes_for_batch_schedule(
    stock_code_list: list[str],
    *,
    price_cache: object | None,
) -> tuple[str, ...]:
    mode = str(os.environ.get("BATCH_SCHEDULE_MODE") or "size_desc").strip().lower()
    normalized_codes = tuple(str(code) for code in stock_code_list)
    if mode in {"none", "input", "off", "0"}:
        return normalized_codes
    if mode in {"code", "code_asc"}:
        return tuple(sorted(normalized_codes, key=str.casefold))
    if mode not in {"size_desc", "rows_desc", "length_desc"}:
        mode = "size_desc"
    if price_cache is None:
        return normalized_codes
    return tuple(
        sorted(
            normalized_codes,
            key=lambda code: (-_price_cache_estimated_rows(price_cache, code), str(code).casefold()),
        )
    )


def _thread_backend_mysql_guard_message(
    *,
    price_cache: object | None,
    stock_code_list: list[str],
    n_jobs: int,
) -> str | None:
    if max(1, int(n_jobs or 1)) <= 1:
        return None

    coverage_msg = _thread_backend_coverage_message(
        price_cache=price_cache,
        stock_code_list=stock_code_list,
    )
    if coverage_msg is None:
        return None

    return _format_thread_backend_mysql_guard_message(coverage_msg)


def _resolve_parallel_backend(
    backend_name: str,
    *,
    price_cache: object | None,
    stock_code_list: list[str],
    n_jobs: int,
) -> tuple[str, str | None]:
    normalized_backend = _normalize_parallel_backend_name(backend_name)
    if normalized_backend != "threading":
        return normalized_backend, None
    guard_msg = _thread_backend_mysql_guard_message(
        price_cache=price_cache,
        stock_code_list=stock_code_list,
        n_jobs=n_jobs,
    )
    if guard_msg is not None:
        return "serial", guard_msg
    return "threading", None


def _build_batch_backend_policy(
    backend_mode: object | None,
    *,
    n_jobs: int,
    price_cache: object | None,
    stock_code_list: list[str],
) -> BatchBackendPolicy:
    requested_mode = _normalize_batch_backend_mode(backend_mode)
    candidate_backend, reason = _select_batch_backend_candidate(
        requested_mode,
        n_jobs=n_jobs,
        price_cache=price_cache,
    )
    if candidate_backend == "serial":
        return BatchBackendPolicy(
            requested_mode=requested_mode,
            candidate_backend=candidate_backend,
            effective_backend="serial",
            reason=reason,
        )
    if candidate_backend == "loky":
        fallback_backend, fallback_guard_msg = _resolve_parallel_backend(
            "threading",
            price_cache=price_cache,
            stock_code_list=stock_code_list,
            n_jobs=n_jobs,
        )
        fallback_backends = ("loky", "threading") if fallback_backend == "threading" else ("loky",)
        return BatchBackendPolicy(
            requested_mode=requested_mode,
            candidate_backend=candidate_backend,
            effective_backend="loky",
            reason=reason,
            fallback_backends=fallback_backends,
            fallback_guard_message=fallback_guard_msg,
        )

    backend, guard_msg = _resolve_parallel_backend(
        candidate_backend,
        price_cache=price_cache,
        stock_code_list=stock_code_list,
        n_jobs=n_jobs,
    )
    if backend == "serial":
        reason = "threading_guard_blocked"
    return BatchBackendPolicy(
        requested_mode=requested_mode,
        candidate_backend=candidate_backend,
        effective_backend=backend,
        reason=reason,
        guard_message=guard_msg,
        fallback_backends=(backend,) if backend != "serial" else (),
    )


def _build_batch_plan(
    *,
    stock_code_list: list[str],
    n_jobs: int,
    batch_size: object,
    backend_mode: object | None,
    price_cache: object | None,
) -> BatchPlan:
    normalized_jobs = max(1, int(n_jobs or 1))
    normalized_stock_codes = _sort_stock_codes_for_batch_schedule(
        stock_code_list,
        price_cache=price_cache,
    )
    return BatchPlan(
        stock_code_list=normalized_stock_codes,
        n_jobs=normalized_jobs,
        batch_size=batch_size,
        backend_policy=_build_batch_backend_policy(
            backend_mode,
            n_jobs=normalized_jobs,
            price_cache=price_cache,
            stock_code_list=stock_code_list,
        ),
    )


__all__ = [
    "BatchBackendPolicy",
    "BatchPlan",
    "MappingPriceFrameCacheAdapter",
    "SlicePriceFrameCacheAdapter",
    "_build_batch_backend_policy",
    "_build_batch_plan",
    "_load_stock_industry_map",
    "_normalize_batch_backend_mode",
    "_normalize_parallel_backend_name",
    "_price_cache_estimated_rows",
    "_requires_thread_backend",
    "_resolve_parallel_backend",
    "_should_attach_industry_to_signals",
    "_sort_stock_codes_for_batch_schedule",
    "adapt_batch_price_cache",
    "build_backtest_universe_df",
    "get_all_stocks",
    "resolve_backtest_universe",
    "resolve_backtest_stock_codes",
]
