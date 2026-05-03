"""
Universe/industry/backend helpers for batch backtest orchestration.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Iterable

import pandas as pd

from core.market_rules import register_st_codes
from core.logging import log_warn
from data import get_all_stocks


def _normalize_stock_code_key(value: object) -> str:
    return str(value or "").strip().upper()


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
    stock_code_series = all_stocks["stock_code"].astype(str)

    if "stock_name" in all_stocks.columns:
        st_mask = _st_stock_mask(all_stocks["stock_name"])
        register_st_codes(_registered_st_stock_codes(all_stocks, st_mask))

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
    universe_df = build_backtest_universe_df(cfg=cfg)
    return _backtest_stock_code_list(universe_df)


def _requires_thread_backend(price_cache: object | None) -> bool:
    return price_cache is not None and not hasattr(price_cache, "slice_df")


def _normalize_parallel_backend_name(backend_name: object | None) -> str:
    normalized = str(backend_name or "").strip().lower()
    if normalized in {"loky", "threading"}:
        return normalized
    return "loky"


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


__all__ = [
    "_load_stock_industry_map",
    "_normalize_parallel_backend_name",
    "_requires_thread_backend",
    "_resolve_parallel_backend",
    "_should_attach_industry_to_signals",
    "build_backtest_universe_df",
    "get_all_stocks",
    "resolve_backtest_stock_codes",
]
