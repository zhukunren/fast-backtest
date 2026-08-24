"""Local trading-calendar helpers."""
from __future__ import annotations

import datetime as dt
import re
from bisect import bisect_left, bisect_right
from pathlib import Path
from typing import Callable

import pandas as pd

from core.exceptions import DataSourceError, DataValidationError
from data.catalog_paths import (
    prepared_bundle_guidance,
    resolve_trade_calendar_path,
    validate_sidecar_bundle,
)


ConfigLoader = Callable[[], object]

_CALENDAR_COLUMN_ALIASES = {
    "cal_date": ("cal_date", "trade_date", "date", "calendar_date", "日期", "交易日期"),
    "exchange": ("exchange", "market", "交易所"),
    "is_open": ("is_open", "isopen", "open", "是否开市"),
}
_EXCHANGE_ALIASES = {
    "SSE": "SSE",
    "SH": "SSE",
    "SHSE": "SSE",
    "XSHG": "SSE",
    "SZSE": "SZSE",
    "SZ": "SZSE",
    "XSHE": "SZSE",
    "BSE": "BSE",
    "BJ": "BSE",
    "XBEI": "BSE",
}


class TradeCalendarCache:
    """Own trade-day cache and clamp-warning state for one runtime scope."""

    def __init__(self) -> None:
        self._trade_days: dict[
            tuple[str, str, str, str, int, int],
            tuple[pd.Timestamp, ...],
        ] = {}
        self.offset_clamp_warned = False

    def get_trade_days(
        self,
        cal_start: str,
        cal_end: str,
        exchange: str,
        calendar_path: Path,
    ) -> tuple[pd.Timestamp, ...]:
        path = calendar_path.resolve()
        try:
            stat = path.stat()
        except FileNotFoundError:
            raise DataSourceError(
                f"本地 trade_calendar.csv 不存在: {path}。{prepared_bundle_guidance()}"
            ) from None
        key = (cal_start, cal_end, exchange, str(path), stat.st_mtime_ns, stat.st_size)
        cached = self._trade_days.get(key)
        if cached is None:
            cached = _load_trade_days(cal_start, cal_end, exchange, path)
            stale_keys = [item for item in self._trade_days if item[3] == str(path)]
            for stale_key in stale_keys:
                self._trade_days.pop(stale_key, None)
            self._trade_days[key] = cached
        return cached

    def mark_offset_clamp_warned(self) -> bool:
        if self.offset_clamp_warned:
            return False
        self.offset_clamp_warned = True
        return True

    def clear(self) -> None:
        self._trade_days.clear()
        self.offset_clamp_warned = False

    def size(self) -> int:
        return len(self._trade_days)


_TRADE_CALENDAR_CACHE_STATE = TradeCalendarCache()


def create_trade_calendar_cache() -> TradeCalendarCache:
    """Create an isolated trade-calendar cache for tests or explicit embedding."""
    return TradeCalendarCache()


def _should_log_offset_clamp(enabled: bool | None) -> bool:
    if enabled is None:
        return True
    return bool(enabled)


def _format_offset_clamp_warning(
    *,
    stock_code: str | None,
    start_day: pd.Timestamp,
    end_day: pd.Timestamp,
) -> str:
    code_label = f" stock_code={stock_code}" if stock_code else ""
    return (
        "[WARN] offset_days 超出交易日历范围，已使用可用边界："
        f"{code_label} "
        f"start={start_day.strftime('%Y%m%d')} "
        f"end={end_day.strftime('%Y%m%d')}"
    )


def _parse_date_yyyymmdd_or_iso(value):
    if value is None or value == "":
        return None
    if isinstance(value, (pd.Timestamp, dt.datetime, dt.date)):
        return pd.Timestamp(value).normalize()

    text = str(value).strip()
    if text == "":
        return None
    if re.fullmatch(r"\d{8}", text):
        ts_val = pd.to_datetime(text, format="%Y%m%d", errors="raise")
    else:
        ts_val = pd.to_datetime(text, errors="raise")
    if pd.isna(ts_val):
        raise DataValidationError(f"无法解析日期: {value!r}")
    return pd.Timestamp(ts_val).normalize()


def _resolved_cfg(cfg, config_loader: ConfigLoader | None):
    if cfg is not None:
        return cfg
    if config_loader is not None:
        return config_loader()
    return None


def _resolve_calendar_runtime(
    *,
    cfg=None,
    exchange: str = "",
    config_loader: ConfigLoader | None = None,
) -> tuple[str, Path, object | None]:
    resolved_cfg = _resolved_cfg(cfg, config_loader)
    configured_exchange = getattr(getattr(resolved_cfg, "tushare", None), "exchange", "")
    path = resolve_trade_calendar_path(cfg=resolved_cfg)
    validate_sidecar_bundle(cfg=resolved_cfg)
    return exchange or str(configured_exchange or ""), path, resolved_cfg


def _resolve_tushare_runtime(
    *,
    cfg=None,
    exchange: str = "",
    config_loader: ConfigLoader | None = None,
) -> tuple[str, str]:
    """Compatibility alias returning the local calendar path instead of a token."""
    exchange_val, path, _ = _resolve_calendar_runtime(
        cfg=cfg,
        exchange=exchange,
        config_loader=config_loader,
    )
    return exchange_val, str(path)


def _parse_calendar_dates(values: pd.Series, *, path: Path) -> pd.Series:
    raw = values.astype(str).str.strip()
    compact_mask = raw.str.fullmatch(r"\d{8}")
    parsed = pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns]")
    if bool(compact_mask.any()):
        parsed.loc[compact_mask] = pd.to_datetime(
            raw.loc[compact_mask],
            format="%Y%m%d",
            errors="coerce",
        )
    if bool((~compact_mask).any()):
        parsed.loc[~compact_mask] = pd.to_datetime(raw.loc[~compact_mask], errors="coerce")
    if bool(parsed.isna().any()):
        bad = raw.loc[parsed.isna()].head(5).tolist()
        raise DataValidationError(
            f"本地 trade_calendar.csv 的 cal_date 无法解析: {bad} file={path}"
        )
    return parsed.dt.normalize()


def _normalize_calendar_columns(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    frame.columns = [str(column).strip() for column in frame.columns]
    columns = list(frame.columns)
    folded = {column.casefold(): column for column in columns}
    renames: dict[str, str] = {}
    for target, aliases in _CALENDAR_COLUMN_ALIASES.items():
        if target in columns:
            continue
        for alias in aliases:
            source = folded.get(alias.casefold())
            if source is not None:
                renames[source] = target
                break
    return frame.rename(columns=renames) if renames else frame


def _normalize_exchange(value: object) -> str:
    try:
        if bool(pd.isna(value)):
            return ""
    except (TypeError, ValueError):
        pass
    text = str(value or "").strip().upper()
    return _EXCHANGE_ALIASES.get(text, text)


def _read_local_trade_calendar(
    path: Path,
    *,
    start_date: str,
    end_date: str,
    exchange: str = "",
) -> pd.DataFrame:
    if not path.is_file():
        raise DataSourceError(
            f"本地 trade_calendar.csv 不存在: {path}。{prepared_bundle_guidance()}"
        )
    try:
        frame = pd.read_csv(path, dtype=str)
    except Exception as exc:
        raise DataSourceError(f"本地 trade_calendar.csv 读取失败: {path}; {exc}") from exc
    if frame.empty:
        raise DataSourceError(f"本地 trade_calendar.csv 为空: {path}")
    frame = _normalize_calendar_columns(frame)
    if "cal_date" not in frame.columns:
        raise DataValidationError(f"本地 trade_calendar.csv 缺少 cal_date 列: {path}")
    requested_exchange = _normalize_exchange(exchange)
    if requested_exchange and "exchange" in frame.columns:
        frame_exchange = frame["exchange"].map(_normalize_exchange)
        # Some hand-built fixtures omit exchange metadata by leaving the
        # column blank. In that case the rows are still valid for the caller's
        # configured exchange; only filter when the file contains metadata.
        if bool(frame_exchange.ne("").any()):
            frame = frame.loc[frame_exchange.eq(requested_exchange)].copy()
    if "is_open" in frame.columns:
        is_open = frame["is_open"].astype(str).str.strip().str.casefold()
        frame = frame.loc[is_open.isin({"1", "1.0", "true", "yes", "y", "open"})].copy()

    frame["cal_date"] = _parse_calendar_dates(frame["cal_date"], path=path)
    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    if start_ts is None or end_ts is None:
        raise DataValidationError("start_date/end_date 不能为空")
    if start_ts > end_ts:
        raise DataValidationError(f"start_date 不能晚于 end_date: {start_date!r} > {end_date!r}")
    frame = frame.loc[frame["cal_date"].between(start_ts, end_ts)].copy()
    frame = frame.drop_duplicates(subset=["cal_date"], keep="last")
    return frame.sort_values("cal_date", kind="mergesort").reset_index(drop=True)


def get_trade_calendar(
    start_date: str,
    end_date: str,
    exchange: str = "",
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
    token: str | None = None,
) -> pd.DataFrame:
    """Read open trading days from the local distributed calendar sidecar."""
    del token
    exchange_val, path, _ = _resolve_calendar_runtime(
        cfg=cfg,
        exchange=exchange,
        config_loader=config_loader,
    )
    return _read_local_trade_calendar(
        path,
        start_date=start_date,
        end_date=end_date,
        exchange=exchange_val,
    )


def _load_trade_days(
    cal_start: str,
    cal_end: str,
    exchange: str,
    calendar_path: Path,
) -> tuple[pd.Timestamp, ...]:
    calendar = _read_local_trade_calendar(
        calendar_path,
        start_date=cal_start,
        end_date=cal_end,
        exchange=exchange,
    )
    if calendar.empty:
        raise DataSourceError(
            f"trade_cal 为空: exchange={exchange!r} start_date={cal_start!r} end_date={cal_end!r} "
            f"file={calendar_path}"
        )
    days = pd.to_datetime(calendar["cal_date"], errors="raise").dt.normalize()
    days = days.dropna().drop_duplicates().sort_values(kind="mergesort")
    if days.empty:
        raise DataSourceError(
            f"trade_cal 解析后为空: exchange={exchange!r} start_date={cal_start!r} end_date={cal_end!r}"
        )
    return tuple(days.tolist())


def _cached_trade_days(
    cal_start: str,
    cal_end: str,
    exchange: str,
    calendar_path: Path,
    *,
    cache: TradeCalendarCache | None = None,
) -> tuple[pd.Timestamp, ...]:
    cache_state = _TRADE_CALENDAR_CACHE_STATE if cache is None else cache
    return cache_state.get_trade_days(cal_start, cal_end, exchange, calendar_path)


def clear_trade_calendar_cache(*, cache: TradeCalendarCache | None = None) -> None:
    cache_state = _TRADE_CALENDAR_CACHE_STATE if cache is None else cache
    cache_state.clear()


def get_trade_calendar_cache_size(*, cache: TradeCalendarCache | None = None) -> int:
    cache_state = _TRADE_CALENDAR_CACHE_STATE if cache is None else cache
    return cache_state.size()


def compute_trade_date_offset(
    start_time: str,
    end_time: str,
    offset_days: int,
    *,
    exchange: str = "",
    cal_start: str | None = None,
    cal_end: str | None = None,
    allow_clamp: bool = False,
    stock_code: str | None = None,
    offset_clamp_log: bool | None = None,
    cfg,
    config_loader: ConfigLoader | None = None,
    calendar_cache: TradeCalendarCache | None = None,
) -> tuple[str, str]:
    """Compute a backtest read window using the local trading calendar."""
    start_ts = _parse_date_yyyymmdd_or_iso(start_time)
    end_ts = _parse_date_yyyymmdd_or_iso(end_time)
    if start_ts is None or end_ts is None:
        raise DataValidationError("start_time/end_time 不能为空")
    if start_ts > end_ts:
        raise DataValidationError(f"start_time 不能晚于 end_time: {start_time!r} > {end_time!r}")

    offset_days = int(offset_days or 0)
    if offset_days <= 0:
        return start_ts.strftime("%Y%m%d"), end_ts.strftime("%Y%m%d")

    buffer_days = max(30, offset_days * 2 + 30)
    auto_start = start_ts - pd.Timedelta(days=buffer_days)
    auto_end = end_ts + pd.Timedelta(days=buffer_days)
    exchange_val, calendar_path, resolved_cfg = _resolve_calendar_runtime(
        cfg=cfg,
        exchange=exchange,
        config_loader=config_loader,
    )

    tushare_cfg = getattr(resolved_cfg, "tushare", None)
    if tushare_cfg is not None:
        cal_start = cal_start or getattr(tushare_cfg, "trade_cal_start", None)
        cal_end = cal_end or getattr(tushare_cfg, "trade_cal_end", None)

    configured_start = _parse_date_yyyymmdd_or_iso(cal_start) if cal_start else None
    configured_end = _parse_date_yyyymmdd_or_iso(cal_end) if cal_end else None
    cal_start_ts = min(configured_start, auto_start) if configured_start is not None else auto_start
    cal_end_ts = max(configured_end, auto_end) if configured_end is not None else auto_end
    cal_start_str = cal_start_ts.strftime("%Y%m%d")
    cal_end_str = cal_end_ts.strftime("%Y%m%d")
    calendar_cache_state = _TRADE_CALENDAR_CACHE_STATE if calendar_cache is None else calendar_cache
    trade_days = _cached_trade_days(
        cal_start_str,
        cal_end_str,
        exchange_val,
        calendar_path,
        cache=calendar_cache_state,
    )

    start_idx = bisect_left(trade_days, start_ts)
    if start_idx >= len(trade_days):
        raise DataValidationError(
            f"start_time 超出交易日历范围: start_time={start_time!r} cal_end={cal_end_str!r}"
        )
    end_idx = bisect_right(trade_days, end_ts) - 1
    if end_idx < 0:
        raise DataValidationError(
            f"end_time 早于交易日历范围: end_time={end_time!r} cal_start={cal_start_str!r}"
        )

    start_offset_idx = start_idx - offset_days
    end_offset_idx = end_idx + offset_days
    if start_offset_idx < 0 or end_offset_idx >= len(trade_days):
        if not allow_clamp:
            raise DataValidationError(
                "offset_days 超出交易日历范围，请提供覆盖更完整的 trade_calendar.csv 或减少 offset_days。"
            )
        start_offset_idx = max(0, start_offset_idx)
        end_offset_idx = min(len(trade_days) - 1, end_offset_idx)
        if _should_log_offset_clamp(offset_clamp_log):
            if calendar_cache_state.mark_offset_clamp_warned():
                print(
                    _format_offset_clamp_warning(
                        stock_code=stock_code,
                        start_day=trade_days[start_offset_idx],
                        end_day=trade_days[end_offset_idx],
                    )
                )

    return (
        trade_days[start_offset_idx].strftime("%Y%m%d"),
        trade_days[end_offset_idx].strftime("%Y%m%d"),
    )


def get_trade_days_cached(
    start_date: str,
    end_date: str,
    *,
    exchange: str = "",
    cfg,
    config_loader: ConfigLoader | None = None,
    calendar_cache: TradeCalendarCache | None = None,
) -> list[pd.Timestamp]:
    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    if start_ts is None or end_ts is None:
        raise DataValidationError("start_date/end_date 不能为空")
    if start_ts > end_ts:
        raise DataValidationError(f"start_date 不能晚于 end_date: {start_date!r} > {end_date!r}")

    cal_start_str = start_ts.strftime("%Y%m%d")
    cal_end_str = end_ts.strftime("%Y%m%d")
    exchange_val, calendar_path, _ = _resolve_calendar_runtime(
        cfg=cfg,
        exchange=exchange,
        config_loader=config_loader,
    )
    trade_days = _cached_trade_days(
        cal_start_str,
        cal_end_str,
        exchange_val,
        calendar_path,
        cache=calendar_cache,
    )
    return [day for day in trade_days if start_ts <= day <= end_ts]


__all__ = [
    "_format_offset_clamp_warning",
    "TradeCalendarCache",
    "compute_trade_date_offset",
    "clear_trade_calendar_cache",
    "create_trade_calendar_cache",
    "get_trade_calendar_cache_size",
    "get_trade_calendar",
    "get_trade_days_cached",
    "_parse_date_yyyymmdd_or_iso",
]
