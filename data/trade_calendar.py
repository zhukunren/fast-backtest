"""
Trade calendar helpers.
"""
from __future__ import annotations

import datetime as dt
import os
import re
from bisect import bisect_left, bisect_right
from functools import lru_cache
from pathlib import Path

import pandas as pd

from config import get_config
from core.exceptions import DataSourceError, DataValidationError

_OFFSET_CLAMP_WARNED = False


def _get_local_data_dir() -> Path | None:
    """
    Resolve local sample/data directory from environment.

    This tiny helper is intentionally duplicated instead of importing from
    `data.local_source`; keeping trade-calendar reads self-contained avoids
    coupling two data helpers through an extra shared runtime layer.
    """
    env_val = os.environ.get("LOCAL_DATA_DIR") or os.environ.get("SAMPLE_DATA_DIR")
    if env_val:
        return Path(env_val).resolve()
    return None


def _should_log_offset_clamp(enabled: bool | None) -> bool:
    if enabled is None:
        return True
    return bool(enabled)


def _normalize_local_trade_calendar_frame(df: pd.DataFrame, *, path: Path) -> pd.DataFrame:
    df = df.copy()
    df.columns = df.columns.astype(str)
    if "cal_date" not in df.columns:
        if "trade_date" in df.columns:
            df.rename(columns={"trade_date": "cal_date"}, inplace=True)
        elif "date" in df.columns:
            df.rename(columns={"date": "cal_date"}, inplace=True)
    if "cal_date" not in df.columns:
        raise DataValidationError(f"本地 trade_calendar.csv 缺少 cal_date 列: {path}")
    df["cal_date"] = pd.to_datetime(df["cal_date"], format="%Y%m%d", errors="raise")
    return df.sort_values("cal_date", kind="mergesort").reset_index(drop=True)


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

    s = str(value).strip()
    if s == "":
        return None
    if re.fullmatch(r"\d{8}", s):
        ts_val = pd.to_datetime(s, format="%Y%m%d", errors="raise")
    else:
        ts_val = pd.to_datetime(s, errors="raise")
    if pd.isna(ts_val):
        raise DataValidationError(f"无法解析日期: {value!r}")
    return pd.Timestamp(ts_val).normalize()


def _resolve_tushare_runtime(*, cfg=None, exchange: str = "") -> tuple[str, str]:
    cfg = cfg or get_config()
    return (exchange or cfg.tushare.exchange, cfg.tushare.token)


def get_trade_calendar(
    start_date: str,
    end_date: str,
    exchange: str = "",
    *,
    cfg=None,
    token: str | None = None,
) -> pd.DataFrame:
    """
    获取交易日历。

    When `LOCAL_DATA_DIR` / `SAMPLE_DATA_DIR` is set, this first tries
    `trade_calendar.csv` from the local directory and accepts `cal_date`,
    `trade_date`, or `date` as the source date column before falling back to
    Tushare.
    """
    local_dir = _get_local_data_dir()
    if local_dir is not None:
        path = local_dir / "trade_calendar.csv"
        if path.exists():
            return _normalize_local_trade_calendar_frame(pd.read_csv(path), path=path)

    exchange_val, cfg_token = _resolve_tushare_runtime(cfg=cfg, exchange=exchange)
    token = cfg_token if token is None else token
    try:
        import tushare as ts
    except Exception as e:
        raise DataSourceError(f"Tushare 未安装，无法获取交易日历: {e}") from e
    pro = ts.pro_api(token) if token else ts.pro_api()

    try:
        df = pro.trade_cal(
            exchange=exchange_val,
            start_date=start_date,
            end_date=end_date,
            is_open="1",
        )
    except Exception as e:
        raise DataSourceError(f"Tushare trade_cal 获取失败: err={e}") from e

    df["cal_date"] = pd.to_datetime(df["cal_date"], format="%Y%m%d")
    df = df.sort_values("cal_date", kind="mergesort").reset_index(drop=True)
    return df


@lru_cache(maxsize=32)
def _cached_trade_days(
    cal_start: str,
    cal_end: str,
    exchange: str,
    token: str,
    local_dir_key: str = "",
) -> tuple[pd.Timestamp, ...]:
    cal = get_trade_calendar(cal_start, cal_end, exchange=exchange or "", token=token or "")
    if cal is None or cal.empty:
        raise DataSourceError(
            f"trade_cal 为空: exchange={exchange!r} start_date={cal_start!r} end_date={cal_end!r}"
        )
    days = pd.to_datetime(cal["cal_date"], errors="raise").dt.normalize()
    if days.isna().any():
        bad = cal.loc[days.isna()].head(5).to_dict(orient="records")
        raise DataValidationError(f"trade_cal cal_date 存在无法解析的日期（示例：{bad}）")
    days = days.dropna().drop_duplicates().sort_values(kind="mergesort")
    if days.empty:
        raise DataSourceError(
            f"trade_cal 解析后为空: exchange={exchange!r} start_date={cal_start!r} end_date={cal_end!r}"
        )
    return tuple(days.tolist())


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
    cfg=None,
) -> tuple[str, str]:
    """
    按交易日计算回测区间偏移（预热/缓冲）。
    """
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

    if cfg is not None:
        cal_start = cal_start or getattr(cfg.tushare, "trade_cal_start", None)
        cal_end = cal_end or getattr(cfg.tushare, "trade_cal_end", None)

    if cal_start:
        cal_start_ts = _parse_date_yyyymmdd_or_iso(cal_start)
        if cal_start_ts is None:
            cal_start_ts = auto_start
        else:
            cal_start_ts = min(cal_start_ts, auto_start)
    else:
        cal_start_ts = auto_start

    if cal_end:
        cal_end_ts = _parse_date_yyyymmdd_or_iso(cal_end)
        if cal_end_ts is None:
            cal_end_ts = auto_end
        else:
            cal_end_ts = max(cal_end_ts, auto_end)
    else:
        cal_end_ts = auto_end

    cal_start_str = cal_start_ts.strftime("%Y%m%d")
    cal_end_str = cal_end_ts.strftime("%Y%m%d")
    exchange_val, token = _resolve_tushare_runtime(cfg=cfg, exchange=exchange)
    local_dir_key = str(_get_local_data_dir() or "")
    trade_days = _cached_trade_days(cal_start_str, cal_end_str, exchange_val or "", token or "", local_dir_key)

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
                "offset_days 超出交易日历范围，请扩大 tushare.trade_cal_start/end 或减少 offset_days。"
            )
        start_offset_idx = max(0, start_offset_idx)
        end_offset_idx = min(len(trade_days) - 1, end_offset_idx)
        if _should_log_offset_clamp(offset_clamp_log):
            global _OFFSET_CLAMP_WARNED
            if not _OFFSET_CLAMP_WARNED:
                _OFFSET_CLAMP_WARNED = True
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
    cfg=None,
) -> list[pd.Timestamp]:
    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    if start_ts is None or end_ts is None:
        raise DataValidationError("start_date/end_date 不能为空")
    if start_ts > end_ts:
        raise DataValidationError(f"start_date 不能晚于 end_date: {start_date!r} > {end_date!r}")

    cal_start_str = start_ts.strftime("%Y%m%d")
    cal_end_str = end_ts.strftime("%Y%m%d")
    exchange_val, token = _resolve_tushare_runtime(cfg=cfg, exchange=exchange)
    local_dir_key = str(_get_local_data_dir() or "")
    trade_days = _cached_trade_days(cal_start_str, cal_end_str, exchange_val or "", token or "", local_dir_key)
    return [d for d in trade_days if start_ts <= d <= end_ts]


__all__ = [
    "_format_offset_clamp_warning",
    "_normalize_local_trade_calendar_frame",
    "compute_trade_date_offset",
    "get_trade_calendar",
    "get_trade_days_cached",
    "_parse_date_yyyymmdd_or_iso",
]
