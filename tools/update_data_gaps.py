"""Gap detection and incremental-range policy for the data update runner."""
from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import pandas as pd


DateReader = Callable[..., list[dt.date]]
SuspensionReader = Callable[[str, str, str], set[dt.date]]
Logger = Callable[[Any], None]


@dataclass(frozen=True, slots=True)
class GapRuntime:
    """Explicit dependencies used by gap detection and backfill checks."""

    check_missing_gaps: bool
    missing_scan_max_days: int
    trade_cal_exchange: str
    read_existing_trade_dates: DateReader
    get_open_trade_dates: DateReader
    read_empty_daily_dates: DateReader
    get_suspended_trade_dates: SuspensionReader
    db_pools: Any
    get_effective_start_date: Callable[..., tuple[str, dt.date | None]]
    log_gap_info: Callable[[str, dict[str, Any]], None]
    format_date_list: Callable[[list[dt.date]], str]
    log: Logger
    dry_run: bool


def inspect_missing_trade_dates(
    conn: Any,
    db_name: str,
    table: str,
    ts_code: str,
    symbol_type: str,
    user_start: str,
    end_date: str,
    latest_dt: dt.date | None,
    *,
    runtime: GapRuntime,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "scan_start": None,
        "scan_end": None,
        "expected_count": 0,
        "existing_count": 0,
        "missing_dates": [],
        "empty_daily_dates": [],
        "suspended_dates": [],
    }
    if latest_dt is None or not runtime.check_missing_gaps:
        return result

    user_start_dt = datetime.strptime(user_start, "%Y%m%d").date()
    scan_end_dt = min(datetime.strptime(end_date, "%Y%m%d").date(), latest_dt)
    if user_start_dt > scan_end_dt:
        return result

    if runtime.missing_scan_max_days > 0:
        lookback_start = scan_end_dt - timedelta(days=max(0, runtime.missing_scan_max_days - 1))
        user_start_dt = max(user_start_dt, lookback_start)

    existing_dates = runtime.read_existing_trade_dates(
        conn,
        db_name,
        table,
        ts_code,
        user_start_dt.strftime("%Y%m%d"),
        scan_end_dt.strftime("%Y%m%d"),
    )
    if not existing_dates:
        return result

    scan_start_dt = max(user_start_dt, existing_dates[0])
    existing_dates = [date for date in existing_dates if date >= scan_start_dt]
    existing_set = set(existing_dates)

    open_dates_all = runtime.get_open_trade_dates(
        user_start,
        end_date,
        exchange=runtime.trade_cal_exchange,
    )
    open_dates = [date for date in open_dates_all if scan_start_dt <= date <= scan_end_dt]
    if not open_dates:
        return result

    open_dates_set = set(open_dates)
    missing_dates = [date for date in open_dates if date not in existing_set]
    empty_daily_dates = [
        date
        for date in runtime.read_empty_daily_dates(
            conn,
            db_name,
            table,
            ts_code,
            scan_start_dt.strftime("%Y%m%d"),
            scan_end_dt.strftime("%Y%m%d"),
        )
        if date in existing_set and date in open_dates_set
    ]
    suspended_dates: list[dt.date] = []
    if missing_dates and symbol_type == "stock":
        suspended_set = runtime.get_suspended_trade_dates(
            ts_code,
            missing_dates[0].strftime("%Y%m%d"),
            missing_dates[-1].strftime("%Y%m%d"),
        )
        if suspended_set:
            suspended_dates = [date for date in missing_dates if date in suspended_set]
            if suspended_dates:
                suspended_lookup = set(suspended_dates)
                missing_dates = [date for date in missing_dates if date not in suspended_lookup]

    result.update({
        "scan_start": scan_start_dt,
        "scan_end": scan_end_dt,
        "expected_count": len(open_dates),
        "existing_count": len(existing_dates),
        "missing_dates": sorted({*missing_dates, *empty_daily_dates}),
        "empty_daily_dates": empty_daily_dates,
        "suspended_dates": suspended_dates,
    })
    return result


def prepare_update_context(ctx: Any, *, runtime: GapRuntime) -> Any | None:
    if runtime.dry_run:
        return ctx

    conn = None
    try:
        if ctx.db_name not in runtime.db_pools.pools:
            runtime.db_pools.init_pool(ctx.db_name)
        conn = runtime.db_pools.get(ctx.db_name)

        effective_start, latest_dt = runtime.get_effective_start_date(
            conn,
            ctx.db_name,
            ctx.table,
            ctx.symbol_code,
            ctx.start_date,
            week_freq=ctx.week_freq,
        )
        gap_info = inspect_missing_trade_dates(
            conn,
            ctx.db_name,
            ctx.table,
            ctx.symbol_code,
            ctx.symbol_type,
            ctx.start_date,
            ctx.end_date,
            latest_dt,
            runtime=runtime,
        )
        ctx.gap_info = gap_info
        gap_dates = gap_info.get("missing_dates") or []
        runtime.log_gap_info(ctx.symbol_code, gap_info)

        if latest_dt is not None:
            latest_ts = pd.to_datetime(latest_dt).normalize()
            if latest_ts >= ctx.end_ts and not gap_dates:
                runtime.log(
                    f"[{ctx.symbol_code}] 最新 trade_date={latest_ts:%Y-%m-%d} >= "
                    f"目标 end_date={ctx.end_ts:%Y-%m-%d}，且未发现缺口，跳过"
                )
                return None

        effective_start_dt = datetime.strptime(effective_start, "%Y%m%d").date()
        if gap_dates:
            effective_start_dt = min(effective_start_dt, gap_dates[0])
            runtime.log(
                f"[{ctx.symbol_code}] 本次更新起点调整为 {effective_start_dt:%Y-%m-%d}"
                f"（增量起点 {effective_start}，最早缺口 {gap_dates[0]:%Y-%m-%d}）"
            )
        ctx.start_date = effective_start_dt.strftime("%Y%m%d")
        return ctx
    finally:
        if conn is not None:
            runtime.db_pools.put(ctx.db_name, conn)


def verify_gap_backfill(ctx: Any, *, runtime: GapRuntime) -> None:
    gap_dates = (ctx.gap_info or {}).get("missing_dates") or []
    if runtime.dry_run or not gap_dates:
        return

    conn = None
    try:
        if ctx.db_name not in runtime.db_pools.pools:
            runtime.db_pools.init_pool(ctx.db_name)
        conn = runtime.db_pools.get(ctx.db_name)
        persisted_dates = set(
            runtime.read_existing_trade_dates(
                conn,
                ctx.db_name,
                ctx.table,
                ctx.symbol_code,
                gap_dates[0].strftime("%Y%m%d"),
                gap_dates[-1].strftime("%Y%m%d"),
            )
        )
        remaining = [date for date in gap_dates if date not in persisted_dates]
        if remaining:
            runtime.log(
                f"[{ctx.symbol_code}] 缺口回补后仍缺 {len(remaining)} 个交易日："
                f"{runtime.format_date_list(remaining)}；可能是停牌或 TuShare 无主行情返回"
            )
        else:
            runtime.log(f"[{ctx.symbol_code}] 检测到的 {len(gap_dates)} 个缺失交易日已补齐")
    finally:
        if conn is not None:
            runtime.db_pools.put(ctx.db_name, conn)


__all__ = [
    "GapRuntime",
    "inspect_missing_trade_dates",
    "prepare_update_context",
    "verify_gap_backfill",
]
