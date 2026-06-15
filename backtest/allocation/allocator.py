"""
Rolling portfolio allocation from TopN daily signals.
"""
from __future__ import annotations

import sys
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

from core.constants import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
)
from core.constants import DIRECTION_BUY, DIRECTION_SELL, FLOAT_TOLERANCE, SIGNAL_COL_DIRECTION, SIGNAL_COL_SELL
from core.exceptions import DataValidationError
from core.exceptions import PriceDataError
from core.logging import log_info, log_warn
from trading.market_rules import infer_limit_pct
from core.output_utils import is_fast_pipeline
from core.caching.price_data_cache import PriceDataCache
from ..constraints import HardRuleConstraint, DiversifyConstraint

from ..context import BacktestContext
from ..portfolio_signals import prepare_portfolio_signals
from ..results import AllocationBuildResult
from .reentry_policy import EmptyReentryController


class _NullProgressBar:
    def __enter__(self) -> _NullProgressBar:
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False

    def update(self, _n: int = 1) -> None:
        return None


def _should_show_progress(*, cfg, total: int) -> bool:
    if bool(cfg.run.quiet):
        return False
    if total <= 256:
        return False
    return bool(sys.stdout.isatty())


def _make_progress_bar(*, cfg, total: int, desc: str):
    if not _should_show_progress(cfg=cfg, total=total):
        return _NullProgressBar()
    from tqdm import tqdm

    return tqdm(total=total, desc=desc, disable=False)


def _order_slots_for_assignment(
    slots_to_process: list[int],
    *,
    slot_assignment_mode: str,
    round_robin_cursor: int,
) -> list[int]:
    ordered_slots = sorted(slots_to_process)
    if slot_assignment_mode != "round_robin" or len(ordered_slots) <= 1:
        return ordered_slots
    rotate_by = round_robin_cursor % len(ordered_slots)
    if rotate_by == 0:
        return ordered_slots
    return ordered_slots[rotate_by:] + ordered_slots[:rotate_by]


def _normalize_diversify_group_by(value: object) -> str:
    raw = str(value or "").strip()
    return raw or "none"


def _resolve_group_cap_settings(
    cfg,
) -> tuple[str, bool, int, str, bool]:
    diversify_group_by = _normalize_diversify_group_by(
        getattr(cfg.portfolio, "diversify_group_by", "none")
    )
    enable_group_diversify = bool(getattr(cfg.portfolio, "enable_group_diversify", False))
    max_per_group_per_day = int(getattr(cfg.portfolio, "max_per_group_per_day", 0) or 0)
    group_cap_fallback = (
        str(getattr(cfg.portfolio, "group_cap_fallback", "relax") or "").strip().lower() or "relax"
    )
    use_group_cap = (
        enable_group_diversify
        and max_per_group_per_day > 0
        and diversify_group_by.lower() != "none"
    )
    return (
        diversify_group_by,
        enable_group_diversify,
        max_per_group_per_day,
        group_cap_fallback,
        use_group_cap,
    )


def _build_signal_records_by_date(
    df: pd.DataFrame,
) -> Dict[pd.Timestamp, tuple[tuple[str, str], ...]]:
    if df is None or df.empty:
        return {}

    work_df = df.loc[:, [COL_TRADE_DATE, COL_STOCK_CODE]].copy()
    return {
        d: tuple((str(code).strip(), "") for code in g[COL_STOCK_CODE].tolist())
        for d, g in work_df.groupby(COL_TRADE_DATE, sort=False)
    }


def _build_candidate_records_by_date(
    df: pd.DataFrame,
    *,
    group_by: str,
) -> Dict[pd.Timestamp, tuple[tuple[str, str], ...]]:
    if df is None or df.empty:
        return {}

    group_by_norm = _normalize_diversify_group_by(group_by)
    lower_group_by = group_by_norm.lower()
    if lower_group_by in {"none", ""}:
        raise DataValidationError("enable_group_diversify=1 时，portfolio.diversify_group_by 必须指定 signal_df 中的自定义列名。")
    if lower_group_by in {"code_prefix", "market"}:
        raise DataValidationError(
            "portfolio.diversify_group_by 不再支持内置分组 "
            f"{group_by_norm!r}；请改用 signal_df 中的自定义列名，例如 cluster_id。"
        )
    if group_by_norm not in df.columns:
        raise DataValidationError(
            f"portfolio.diversify_group_by={group_by_norm!r} 不在 signal_df 中。"
        )

    raw_group = pd.Series(df[group_by_norm], index=df.index)
    group_key_series = raw_group.where(raw_group.notna(), "").astype(str).str.strip()
    missing_mask = group_key_series.eq("")
    if bool(missing_mask.any()):
        sample = (
            df.loc[missing_mask, [COL_TRADE_DATE, COL_STOCK_CODE]]
            .head(5)
            .to_dict(orient="records")
        )
        raise DataValidationError(
            f"portfolio.diversify_group_by={group_by_norm!r} 存在空分组值，示例：{sample}"
        )
    group_key_series = group_key_series.astype(object)

    work_df = df.loc[:, [COL_TRADE_DATE, COL_STOCK_CODE]].copy()
    work_df["_group_key"] = group_key_series.to_numpy(copy=False)
    return {
        d: tuple(
            (str(code).strip(), str(group_key).strip())
            for code, group_key in g[[COL_STOCK_CODE, "_group_key"]].itertuples(index=False, name=None)
        )
        for d, g in work_df.groupby(COL_TRADE_DATE, sort=False)
    }


def _select_next_candidate_signal(
    *,
    signals: tuple[tuple[str, str], ...],
    sig_idx: int,
    deferred_signals: list[tuple[str, str]],
    deferred_idx: int,
    use_group_cap: bool,
    group_cap_fallback: str,
    check_group,
    group_assign_count: dict[str, int],
) -> tuple[tuple[str, str] | None, bool, int, int, int, int]:
    deferred_inc = 0
    strict_reject_inc = 0
    while True:
        if sig_idx < len(signals):
            code, group_key = signals[sig_idx]
            sig_idx += 1
            if check_group is not None:
                ok, _ = check_group(
                    group_key=group_key,
                    group_assign_count=group_assign_count,
                )
                if not ok:
                    deferred_inc += 1
                    if group_cap_fallback == "relax":
                        deferred_signals.append((code, group_key))
                    else:
                        strict_reject_inc += 1
                    continue
            return (code, group_key), False, sig_idx, deferred_idx, deferred_inc, strict_reject_inc

        if use_group_cap and group_cap_fallback == "relax" and deferred_idx < len(deferred_signals):
            candidate = deferred_signals[deferred_idx]
            deferred_idx += 1
            return candidate, True, sig_idx, deferred_idx, deferred_inc, strict_reject_inc

        return None, False, sig_idx, deferred_idx, deferred_inc, strict_reject_inc


def _append_empty_slot_row(rows: list[dict], *, next_date: pd.Timestamp) -> None:
    rows.append(
        {
            COL_TRADE_DATE: next_date,
            COL_STOCK_CODE: None,
            "open": np.nan,
            "close": np.nan,
            "high": np.nan,
            "low": np.nan,
            SIGNAL_COL_DIRECTION: None,
            "volume": np.nan,
        }
    )


def _resolve_segment_end(
    meta: Dict[str, Any],
    *,
    idx: int,
    last_allowed_idx: int,
    sell_timing: str,
    buy_timing: str = "next_open",
    shift_t1_sell: bool = False,
    allow_intraday: bool = False,
) -> tuple[int, bool]:
    sell_pos_arr = meta["sell_pos"]
    next_sell_ptr = int(np.searchsorted(sell_pos_arr, idx + 1, side="left"))
    if next_sell_ptr >= len(sell_pos_arr):
        return last_allowed_idx, True
    natural_sell_idx = int(sell_pos_arr[next_sell_ptr])
    if natural_sell_idx > last_allowed_idx:
        return last_allowed_idx, True
    sell_timing_norm = str(sell_timing).strip().lower()
    if sell_timing_norm == "next_open":
        if natural_sell_idx < last_allowed_idx:
            natural_sell_idx += 1
        else:
            return last_allowed_idx, True
    elif sell_timing_norm == "signal_close":
        entry_idx = idx if str(buy_timing).strip().lower() == "signal_close" else idx + 1
        if natural_sell_idx == entry_idx and (bool(shift_t1_sell) or (not bool(allow_intraday))):
            shifted_idx = natural_sell_idx + 1
            if shifted_idx <= last_allowed_idx:
                return shifted_idx, True
    return min(natural_sell_idx, last_allowed_idx), False


def _write_assigned_segment(
    *,
    rows: list[dict],
    last_row: dict,
    meta: Dict[str, Any],
    idx: int,
    seg_end: int,
    force_sell_at_end: bool,
    row_is_empty: bool,
    append_segment_rows,
) -> None:
    if row_is_empty:
        last_row[COL_STOCK_CODE] = meta["stock_codes"][idx]
        last_row["open"] = meta["open"][idx]
        last_row["close"] = meta["close"][idx]
        last_row["high"] = meta["high"][idx]
        last_row["low"] = meta["low"][idx]
        last_row[SIGNAL_COL_DIRECTION] = DIRECTION_BUY
        volume_arr = meta["volume"]
        last_row["volume"] = volume_arr[idx] if volume_arr is not None else np.nan
        if seg_end > idx:
            append_segment_rows(
                rows,
                meta,
                idx + 1,
                seg_end,
                force_sell_at_end=force_sell_at_end,
            )
        return
    append_segment_rows(
        rows,
        meta,
        idx,
        seg_end,
        force_sell_at_end=force_sell_at_end,
        force_buy_at_start=True,
    )


def _apply_assigned_candidate(
    *,
    rows: list[dict],
    last_row: dict,
    meta: Dict[str, Any],
    idx: int,
    seg_end: int,
    force_sell_end: bool,
    row_is_empty: bool,
    group_key: str,
    relax_phase: bool,
    check_group,
    group_assign_count: dict[str, int],
    append_segment_rows,
    write_assigned_segment,
) -> int:
    write_assigned_segment(
        rows=rows,
        last_row=last_row,
        meta=meta,
        idx=idx,
        seg_end=seg_end,
        force_sell_at_end=force_sell_end,
        row_is_empty=row_is_empty,
        append_segment_rows=append_segment_rows,
    )
    if check_group is None:
        return 0
    group_assign_count[group_key] = group_assign_count.get(group_key, 0) + 1
    return int(relax_phase)


def _append_segment_rows(
    rows: list[dict],
    meta: Dict[str, Any],
    start: int,
    end: int,
    *,
    force_sell_at_end: bool = False,
    force_buy_at_start: bool = False,
) -> None:
    """Append rows for positions [start, end] from cached price-meta arrays."""
    dates = meta["dates"]
    codes = meta["stock_codes"]
    opens = meta["open"]
    closes = meta["close"]
    highs = meta["high"]
    lows = meta["low"]
    dirs = meta["dir"]
    volume_arr = meta["volume"]
    append_row = rows.append
    if volume_arr is None:
        for pos in range(start, end + 1):
            dir_val = DIRECTION_SELL if (force_sell_at_end and pos == end) else dirs[pos]
            if force_buy_at_start and pos == start:
                dir_val = DIRECTION_BUY
            if force_sell_at_end and pos != end and dir_val == DIRECTION_SELL:
                dir_val = None
            append_row(
                {
                    COL_TRADE_DATE: dates[pos],
                    COL_STOCK_CODE: codes[pos],
                    "open": opens[pos],
                    "close": closes[pos],
                    "high": highs[pos],
                    "low": lows[pos],
                    SIGNAL_COL_DIRECTION: dir_val,
                    "volume": np.nan,
                }
            )
        return
    for pos in range(start, end + 1):
        dir_val = DIRECTION_SELL if (force_sell_at_end and pos == end) else dirs[pos]
        if force_buy_at_start and pos == start:
            dir_val = DIRECTION_BUY
        if force_sell_at_end and pos != end and dir_val == DIRECTION_SELL:
            dir_val = None
        append_row(
            {
                COL_TRADE_DATE: dates[pos],
                COL_STOCK_CODE: codes[pos],
                "open": opens[pos],
                "close": closes[pos],
                "high": highs[pos],
                "low": lows[pos],
                SIGNAL_COL_DIRECTION: dir_val,
                "volume": volume_arr[pos],
            }
        )


def _log_constraint_summary(
    *,
    skip_missing_price: int,
    skip_no_next_bar: int,
    skip_no_trade: int,
    skip_limit: int,
    warn_missing_price: int,
) -> None:
    skipped_total = skip_missing_price + skip_no_next_bar + skip_no_trade + skip_limit
    if skipped_total <= 0 and warn_missing_price <= 0:
        return
    parts = []
    if skip_missing_price:
        parts.append(f"缺行情/异常过滤 {skip_missing_price}")
    if skip_no_next_bar:
        parts.append(f"无next_bar {skip_no_next_bar}")
    if skip_no_trade:
        parts.append(f"停牌/无量 {skip_no_trade}")
    if skip_limit:
        parts.append(f"涨跌停 {skip_limit}")
    if warn_missing_price:
        parts.append(f"缺行情/异常放行 {warn_missing_price}")
    log_info("滚动分配约束结果：" + "，".join(parts) + "。")


def _resolve_assignable_price_meta(
    code: str,
    *,
    date_np: np.datetime64,
    buy_timing: str,
    allow_missing_stock_data: bool,
    load_price_df,
    get_price_meta,
) -> tuple[Dict[str, Any] | None, int | None, int | None, str | None]:
    # 整只股票无行情/无可用日期时无法构造交易段，只能硬跳过；
    # 单根执行 bar 的价格异常由 HardRuleConstraint.check_meta 决定是否软放行。
    try:
        price_df = load_price_df(code)
    except PriceDataError:
        if not allow_missing_stock_data:
            raise
        return None, None, None, "missing_price"

    if price_df is None:
        if not allow_missing_stock_data:
            raise PriceDataError(f"{code}: stock_data 缺失")
        return None, None, None, "missing_price"

    meta = get_price_meta(code, price_df)
    last_allowed_idx = meta["window_last_idx"]
    if last_allowed_idx < 0:
        return None, None, None, "missing_price"

    dates_arr = meta["dates"]
    idx = int(np.searchsorted(dates_arr, date_np, side="left"))
    if idx >= len(dates_arr) or dates_arr[idx] != date_np:
        return None, None, None, "missing_price"

    if buy_timing == "next_open":
        if idx >= meta["last_idx"] or idx + 1 > last_allowed_idx:
            return None, None, None, "no_next_bar"
    elif idx > last_allowed_idx:
        return None, None, None, "missing_price"

    return meta, idx, last_allowed_idx, None


def _resolve_assignable_segment(
    code: str,
    *,
    date_np: np.datetime64,
    buy_timing: str,
    sell_timing: str,
    allow_missing_stock_data: bool,
    cons_cfg,
    load_price_df,
    get_price_meta,
    check_meta,
    resolve_segment_end,
) -> tuple[Dict[str, Any] | None, int | None, int | None, bool, str | None, str | None]:
    meta, idx, last_allowed_idx, skip_reason = _resolve_assignable_price_meta(
        code,
        date_np=date_np,
        buy_timing=buy_timing,
        allow_missing_stock_data=allow_missing_stock_data,
        load_price_df=load_price_df,
        get_price_meta=get_price_meta,
    )
    if skip_reason is not None:
        return None, None, None, False, skip_reason, None
    if meta is None or idx is None or last_allowed_idx is None:
        return None, None, None, False, "missing_price", None

    ok, reason = check_meta(meta=meta, idx=idx, cons_cfg=cons_cfg)
    if not ok:
        return None, None, None, False, reason, None

    seg_end, force_sell_end = resolve_segment_end(
        meta,
        idx=idx,
        last_allowed_idx=last_allowed_idx,
        sell_timing=sell_timing,
    )
    if seg_end < idx:
        return None, None, None, False, "missing_price", None
    return meta, idx, seg_end, force_sell_end, None, reason


def _build_trade_day_runtime(
    *,
    trade_days: list[pd.Timestamp],
    full_window_end_ts: pd.Timestamp,
) -> tuple[
    dict[pd.Timestamp, pd.Timestamp],
    np.ndarray,
    dict[np.datetime64, int],
    np.datetime64,
    list[list[int]],
]:
    next_date_map = {trade_days[i]: trade_days[i + 1] for i in range(len(trade_days) - 1)}
    trade_days_np = np.array(trade_days, dtype="datetime64[ns]")
    trade_day_index = {trade_days_np[i]: i for i in range(len(trade_days_np))}
    full_window_end_np = np.datetime64(pd.Timestamp(full_window_end_ts).normalize(), "ns")
    avail_by_day_idx: list[list[int]] = [[] for _ in range(len(trade_days_np))]
    return next_date_map, trade_days_np, trade_day_index, full_window_end_np, avail_by_day_idx


def _prepare_allocator_signal_runtime(
    signal_df: pd.DataFrame,
    trade_days,
    *,
    spec,
    cfg,
    candidate_df: Optional[pd.DataFrame],
    fast_pipeline: bool,
    buy_timing: str,
) -> tuple[pd.DataFrame, list[pd.Timestamp], pd.Timestamp]:
    prepared_signals = prepare_portfolio_signals(
        signal_df,
        trade_days,
        spec=spec,
        cfg=cfg,
        candidate_df=candidate_df,
        fast_pipeline=fast_pipeline,
        buy_timing=buy_timing,
    )
    stock_df = prepared_signals.signal_df
    trade_days_list = prepared_signals.trade_days_idx.to_list()
    full_window_end_ts = pd.Timestamp(prepared_signals.trade_days_idx[-1]).normalize()
    end_day_label = trade_days_list[-1].strftime("%Y-%m-%d")
    if prepared_signals.end_day_filtered_topn:
        log_warn(
            "窗口末日信号无法 next_open 执行："
            f"已过滤 {prepared_signals.end_day_filtered_topn} 条 trade_date={end_day_label}。"
        )
    if prepared_signals.end_day_filtered_candidate:
        log_warn(
            "窗口末日候补信号无法 next_open 执行："
            f"已过滤 {prepared_signals.end_day_filtered_candidate} 条 trade_date={end_day_label}。"
        )
    return stock_df, trade_days_list, full_window_end_ts


def _log_group_cap_summary(
    *,
    diversify_group_by: str,
    max_per_group_per_day: int,
    group_cap_fallback: str,
    group_cap_deferred: int,
    group_cap_strict_reject: int,
    group_cap_relax_assign: int,
) -> None:
    parts = [
        f"group_by={diversify_group_by}",
        f"max_per_group_per_day={max_per_group_per_day}",
        f"fallback={group_cap_fallback}",
    ]
    if group_cap_deferred:
        parts.append(f"分组限额递延 {group_cap_deferred}")
    if group_cap_strict_reject:
        parts.append(f"严格拒绝 {group_cap_strict_reject}")
    if group_cap_relax_assign:
        parts.append(f"放宽回补 {group_cap_relax_assign}")
    log_info("滚动分散约束结果：" + "，".join(parts) + "。")


def _build_price_meta(
    code: str,
    price_df: pd.DataFrame,
    *,
    full_window_end_np: np.datetime64,
    cons_cfg,
) -> Dict[str, Any]:
    dates = price_df[COL_TRADE_DATE].to_numpy(copy=False)
    if not np.issubdtype(dates.dtype, np.datetime64):
        dates = pd.to_datetime(dates, errors="raise").to_numpy()
    if np.isnat(dates).any():
        raise DataValidationError(f"{code}: price_df.trade_date 存在 NaT，无法使用 searchsorted 构造价格索引。")
    if len(dates) > 1 and not bool(np.all(dates[:-1] < dates[1:])):
        raise DataValidationError(
            f"{code}: price_df.trade_date 必须严格升序且唯一，无法使用 searchsorted 构造价格索引。"
        )
    dirs = price_df[SIGNAL_COL_DIRECTION].to_numpy(copy=False)
    if SIGNAL_COL_SELL in price_df.columns:
        sell_mask = price_df[SIGNAL_COL_SELL].fillna(False).to_numpy(dtype=bool, copy=False)
        sell_pos = np.flatnonzero(sell_mask)
        if sell_pos.size and not bool(np.all(dirs[sell_pos] == DIRECTION_SELL)):
            dirs = np.asarray(dirs, dtype=object).copy()
            dirs[sell_mask] = DIRECTION_SELL
    else:
        sell_pos = np.flatnonzero(dirs == DIRECTION_SELL)
    meta = {
        "dates": dates,
        "stock_codes": price_df[COL_STOCK_CODE].to_numpy(copy=False),
        "open": price_df["open"].to_numpy(copy=False),
        "close": price_df["close"].to_numpy(copy=False),
        "high": price_df["high"].to_numpy(copy=False),
        "low": price_df["low"].to_numpy(copy=False),
        "dir": dirs,
        "volume": (price_df["volume"].to_numpy(copy=False) if "volume" in price_df.columns else None),
        "sell_pos": sell_pos,
        "last_idx": int(len(price_df) - 1),
        "window_last_idx": int(np.searchsorted(dates, full_window_end_np, side="right")) - 1,
        "stock_name": (
            str(price_df["stock_name"].iloc[0]).strip()
            if "stock_name" in price_df.columns and len(price_df) > 0
            else None
        ),
    }
    up_pct, down_pct = infer_limit_pct(
        code,
        base_up_pct=float(cons_cfg.limit_up_pct),
        base_down_pct=float(cons_cfg.limit_down_pct),
        stock_name=meta["stock_name"],
    )
    meta["limit_up_pct"] = float(up_pct)
    meta["limit_down_pct"] = float(down_pct)
    return meta


def _build_allocation_slots(
    *,
    trade_days: list[pd.Timestamp],
    num_j: int,
    num_i: int,
    fill_all_init: bool,
) -> tuple[Dict[str, list[dict]], list[str], list[list[dict]]]:
    dfs_rows: Dict[str, list[dict]] = {}
    keys: list[str] = []

    for j in range(1, num_j + 1):
        init_dates = trade_days[:1] if fill_all_init else (trade_days[:j] if len(trade_days) >= j else trade_days)
        for i in range(1, num_i + 1):
            key = f"df_{j}_{i}"
            keys.append(key)
            dfs_rows[key] = [
                {
                    COL_TRADE_DATE: d,
                    COL_STOCK_CODE: None,
                    "open": np.nan,
                    "close": np.nan,
                    "high": np.nan,
                    "low": np.nan,
                    SIGNAL_COL_DIRECTION: None,
                }
                for d in init_dates
            ]

    return dfs_rows, keys, [dfs_rows[key] for key in keys]


def _schedule_slot_for_revisit(
    *,
    slot_idx: int,
    rows_list: list[list[dict]],
    trade_day_index: dict[np.datetime64, int],
    avail_by_day_idx: list[list[int]],
) -> None:
    last_date_val = rows_list[slot_idx][-1][COL_TRADE_DATE]
    day_idx = trade_day_index.get(np.datetime64(last_date_val, "ns"))
    if day_idx is not None:
        avail_by_day_idx[day_idx].append(slot_idx)


def _prime_slot_schedule(
    *,
    rows_list: list[list[dict]],
    trade_day_index: dict[np.datetime64, int],
    avail_by_day_idx: list[list[int]],
) -> None:
    for slot_idx in range(len(rows_list)):
        _schedule_slot_for_revisit(
            slot_idx=slot_idx,
            rows_list=rows_list,
            trade_day_index=trade_day_index,
            avail_by_day_idx=avail_by_day_idx,
        )


def _prepare_day_slots_for_assignment(
    *,
    day_idx: int,
    date: pd.Timestamp,
    avail_by_day_idx: list[list[int]],
    next_date_map: dict[pd.Timestamp, pd.Timestamp],
    buy_timing: str,
    slot_assignment_mode: str,
    round_robin_cursor: int,
    use_fill_all_reentry: bool,
    reentry_controller: EmptyReentryController,
    signals_present: bool,
    rows_list: list[list[dict]],
) -> tuple[list[int], pd.Timestamp | None, set[int] | None]:
    slots_to_process = avail_by_day_idx[day_idx]
    if not slots_to_process:
        return [], None, None

    avail_by_day_idx[day_idx] = []
    next_date = next_date_map.get(date)
    if next_date is None and buy_timing != "signal_close":
        return [], next_date, None

    ordered_slots = _order_slots_for_assignment(
        slots_to_process,
        slot_assignment_mode=slot_assignment_mode,
        round_robin_cursor=round_robin_cursor,
    )
    if use_fill_all_reentry:
        return ordered_slots, next_date, None

    eligible_open_slots = reentry_controller.eligible_open_slots(
        day_idx=day_idx,
        signals_present=signals_present,
        slots_to_process=ordered_slots,
        rows_list=rows_list,
    )
    return ordered_slots, next_date, eligible_open_slots


def _finalize_slot_for_day(
    *,
    assigned: bool,
    next_date: pd.Timestamp | None,
    rows: list[dict],
    slot_idx: int,
    append_empty_slot_row,
    rows_list: list[list[dict]],
    trade_day_index: dict[np.datetime64, int],
    avail_by_day_idx: list[list[int]],
) -> None:
    if not assigned and next_date is not None:
        append_empty_slot_row(rows, next_date=next_date)

    if next_date is not None:
        _schedule_slot_for_revisit(
            slot_idx=slot_idx,
            rows_list=rows_list,
            trade_day_index=trade_day_index,
            avail_by_day_idx=avail_by_day_idx,
        )


def build_trade_segments(
    *,
    signal_df: Optional[pd.DataFrame] = None,
    candidate_df: Optional[pd.DataFrame] = None,
    price_frames: dict[str, pd.DataFrame] | None = None,
    trade_days: Optional[pd.DatetimeIndex | list[pd.Timestamp] | pd.DataFrame] = None,
    trade_func=None,
    execution_policy=None,
    ctx: BacktestContext | None = None,
    cfg=None,
    spec=None,
) -> AllocationBuildResult:
    execution_policy = execution_policy or getattr(ctx, "execution_policy", None)
    if execution_policy is None:
        raise DataValidationError(
            "execution_policy 不能为空：请显式传入 execution_policy（或提供包含 execution_policy 的 ctx）。"
        )
    cfg = cfg or getattr(ctx, "cfg", None)
    if cfg is None:
        raise DataValidationError("build_trade_segments 需要显式传入 cfg（或提供包含 cfg 的 ctx）。")
    fast_pipeline = is_fast_pipeline(cfg)
    allow_missing_stock_data = bool(cfg.run.allow_missing_stock_data)

    log_info("生成滚动交易列表中...")

    if signal_df is None or signal_df.empty:
        raise DataValidationError("未提供 signal_df：请使用 run_signal_pipeline(return_data=True) 传入本次回测的 TopN。")

    spec = spec or getattr(ctx, "spec", None)
    if spec is None:
        raise DataValidationError("build_trade_segments 需要显式传入 spec（或提供包含 spec 的 ctx）。")
    buy_timing = str(getattr(execution_policy, "buy_timing", "")).strip().lower() or "next_open"
    sell_timing = str(getattr(execution_policy, "sell_timing", "")).strip().lower() or "signal_close"
    stock_df, trade_days, full_window_end_ts = _prepare_allocator_signal_runtime(
        signal_df,
        trade_days,
        spec=spec,
        cfg=cfg,
        candidate_df=candidate_df,
        fast_pipeline=fast_pipeline,
        buy_timing=buy_timing,
    )

    (
        diversify_group_by,
        _enable_group_diversify,
        max_per_group_per_day,
        group_cap_fallback,
        use_group_cap,
    ) = _resolve_group_cap_settings(cfg)

    if use_group_cap:
        signals_by_date: Dict[pd.Timestamp, tuple[tuple[str, str], ...]] = _build_candidate_records_by_date(
            stock_df,
            group_by=diversify_group_by,
        )
    else:
        signals_by_date = _build_signal_records_by_date(stock_df)

    (
        next_date_map,
        trade_days_np,
        trade_day_index,
        full_window_end_np,
        avail_by_day_idx,
    ) = _build_trade_day_runtime(
        trade_days=trade_days,
        full_window_end_ts=full_window_end_ts,
    )

    num_j = int(spec.portfolio_num_j)
    num_i = int(spec.portfolio_num_i)
    empty_reentry_mode = str(getattr(cfg.portfolio, "empty_reentry_mode", "fill_all")).strip().lower() or "fill_all"
    slot_assignment_mode = str(getattr(cfg.portfolio, "slot_assignment_mode", "fixed")).strip().lower() or "fixed"
    if slot_assignment_mode not in {"fixed", "round_robin"}:
        raise DataValidationError(
            "portfolio.slot_assignment_mode 仅支持 fixed/round_robin，"
            f"当前为 {slot_assignment_mode!r}。"
        )
    fill_all_init = empty_reentry_mode == "fill_all"
    out_cols = [COL_TRADE_DATE, COL_STOCK_CODE, "open", "close", "high", "low", SIGNAL_COL_DIRECTION, "volume"]
    dfs_rows, keys, rows_list = _build_allocation_slots(
        trade_days=trade_days,
        num_j=num_j,
        num_i=num_i,
        fill_all_init=fill_all_init,
    )
    reentry_controller = EmptyReentryController(mode=empty_reentry_mode, num_j=num_j, num_i=num_i)

    price_cache = PriceDataCache(
        cfg=cfg,
        runtime_cache=getattr(ctx, "runtime_cache", None),
        frames=price_frames,
        use_runtime_cache=True,
        allow_missing=allow_missing_stock_data,
    )

    def _load_price_df(code: str) -> pd.DataFrame | None:
        return price_cache.get(code, allow_missing=allow_missing_stock_data)

    cons = cfg.trade_constraints
    price_meta_cache: Dict[str, Dict[str, Any]] = {}

    def _get_price_meta(code: str, price_df: pd.DataFrame) -> Dict[str, Any]:
        meta = price_meta_cache.get(code)
        if meta is not None:
            return meta
        meta = _build_price_meta(
            code,
            price_df,
            full_window_end_np=full_window_end_np,
            cons_cfg=cons,
        )
        price_meta_cache[code] = meta
        return meta

    _prime_slot_schedule(
        rows_list=rows_list,
        trade_day_index=trade_day_index,
        avail_by_day_idx=avail_by_day_idx,
    )

    total = len(trade_days) * len(keys)
    warn_missing_price = 0
    skip_missing_price = 0
    skip_no_next_bar = 0
    skip_no_trade = 0
    skip_limit = 0
    use_fill_all_reentry = empty_reentry_mode == "fill_all"
    round_robin_cursor = 0
    group_cap_deferred = 0
    group_cap_relax_assign = 0
    group_cap_strict_reject = 0
    hard_cons = HardRuleConstraint(buy_timing=buy_timing)
    div_cons = DiversifyConstraint(max_per_group=max_per_group_per_day) if use_group_cap else None
    check_meta = hard_cons.check_meta
    check_group = div_cons.check_group if div_cons is not None else None
    load_price_df = _load_price_df
    get_price_meta = _get_price_meta
    resolve_assignable_segment = _resolve_assignable_segment
    append_segment_rows = _append_segment_rows
    append_empty_slot_row = _append_empty_slot_row
    finalize_slot_for_day = _finalize_slot_for_day
    prepare_day_slots_for_assignment = _prepare_day_slots_for_assignment
    shift_t1_sell = bool(getattr(execution_policy, "shift_t1_sell", False))
    allow_intraday = bool(getattr(execution_policy, "allow_intraday", False))

    def resolve_segment_end(meta, *, idx, last_allowed_idx, sell_timing):
        return _resolve_segment_end(
            meta,
            idx=idx,
            last_allowed_idx=last_allowed_idx,
            sell_timing=sell_timing,
            buy_timing=buy_timing,
            shift_t1_sell=shift_t1_sell,
            allow_intraday=allow_intraday,
        )

    select_next_candidate_signal = _select_next_candidate_signal
    apply_assigned_candidate = _apply_assigned_candidate
    write_assigned_segment = _write_assigned_segment

    def _record_constraint_skip(reason: str) -> None:
        nonlocal skip_missing_price, skip_no_trade, skip_limit
        if reason == "no_trade_day":
            skip_no_trade += 1
        elif reason == "limit_locked":
            skip_limit += 1
        else:
            skip_missing_price += 1

    def _try_assign_slot_from_signals(
        *,
        rows: list[dict],
        last_row: dict,
        row_is_empty: bool,
        date_np: np.datetime64,
        signals: tuple[tuple[str, str], ...],
        sig_idx: int,
        deferred_signals: list[tuple[str, str]],
        deferred_idx: int,
        group_assign_count: dict[str, int],
    ) -> tuple[bool, int, int]:
        nonlocal group_cap_deferred
        nonlocal group_cap_relax_assign
        nonlocal group_cap_strict_reject
        nonlocal skip_missing_price
        nonlocal skip_no_next_bar
        nonlocal warn_missing_price

        while True:
            candidate, relax_phase, sig_idx, deferred_idx, deferred_inc, strict_reject_inc = (
                select_next_candidate_signal(
                    signals=signals,
                    sig_idx=sig_idx,
                    deferred_signals=deferred_signals,
                    deferred_idx=deferred_idx,
                    use_group_cap=use_group_cap,
                    group_cap_fallback=group_cap_fallback,
                    check_group=check_group,
                    group_assign_count=group_assign_count,
                )
            )
            group_cap_deferred += deferred_inc
            group_cap_strict_reject += strict_reject_inc
            if candidate is None:
                return False, sig_idx, deferred_idx

            code, group_key = candidate
            meta, idx, seg_end, force_sell_end, skip_reason, warn_reason = resolve_assignable_segment(
                code,
                date_np=date_np,
                buy_timing=buy_timing,
                sell_timing=sell_timing,
                allow_missing_stock_data=allow_missing_stock_data,
                cons_cfg=cons,
                load_price_df=load_price_df,
                get_price_meta=get_price_meta,
                check_meta=check_meta,
                resolve_segment_end=resolve_segment_end,
            )
            if skip_reason == "missing_price":
                skip_missing_price += 1
                continue
            if skip_reason == "no_next_bar":
                skip_no_next_bar += 1
                continue
            if skip_reason is not None:
                _record_constraint_skip(skip_reason)
                continue
            if meta is None or idx is None or seg_end is None:
                skip_missing_price += 1
                continue
            if warn_reason == "missing_price":
                # require_next_bar=0 时，仅对已定位到行情段但执行价异常的候选做软告警；
                # 缺整只股票/缺交易日仍会在上面的 missing_price 分支硬跳过。
                warn_missing_price += 1

            group_cap_relax_assign += apply_assigned_candidate(
                rows=rows,
                last_row=last_row,
                meta=meta,
                idx=idx,
                seg_end=seg_end,
                force_sell_end=force_sell_end,
                row_is_empty=row_is_empty,
                group_key=group_key,
                relax_phase=relax_phase,
                check_group=check_group,
                group_assign_count=group_assign_count,
                append_segment_rows=append_segment_rows,
                write_assigned_segment=write_assigned_segment,
            )
            return True, sig_idx, deferred_idx

    with _make_progress_bar(cfg=cfg, total=total, desc="处理中") as pbar:
        slot_count = len(keys)
        for day_idx in range(len(trade_days)):
            date = trade_days[day_idx]
            date_np = trade_days_np[day_idx]
            signals = signals_by_date.get(date, ())
            sig_idx = 0
            deferred_signals: list[tuple[str, str]] = []
            deferred_idx = 0
            group_assign_count: dict[str, int] = {}

            slots_to_process, next_date, eligible_open_slots = prepare_day_slots_for_assignment(
                day_idx=day_idx,
                date=date,
                avail_by_day_idx=avail_by_day_idx,
                next_date_map=next_date_map,
                buy_timing=buy_timing,
                slot_assignment_mode=slot_assignment_mode,
                round_robin_cursor=round_robin_cursor,
                use_fill_all_reentry=use_fill_all_reentry,
                reentry_controller=reentry_controller,
                signals_present=bool(signals),
                rows_list=rows_list,
            )
            if not slots_to_process:
                pbar.update(slot_count)
                continue
            for slot_idx in slots_to_process:
                rows = rows_list[slot_idx]

                last_row = rows[-1]
                stock_code_val = last_row[COL_STOCK_CODE]
                row_is_empty = stock_code_val is None or stock_code_val == ""
                allow_reentry = (not row_is_empty) and last_row[SIGNAL_COL_DIRECTION] == DIRECTION_SELL
                can_open_today = use_fill_all_reentry or (
                    eligible_open_slots is not None and slot_idx in eligible_open_slots
                )
                should_try_assign = can_open_today and (row_is_empty or allow_reentry)

                assigned = False
                if should_try_assign:
                    assigned, sig_idx, deferred_idx = _try_assign_slot_from_signals(
                        rows=rows,
                        last_row=last_row,
                        row_is_empty=row_is_empty,
                        date_np=date_np,
                        signals=signals,
                        sig_idx=sig_idx,
                        deferred_signals=deferred_signals,
                        deferred_idx=deferred_idx,
                        group_assign_count=group_assign_count,
                    )

                finalize_slot_for_day(
                    assigned=assigned,
                    next_date=next_date,
                    rows=rows,
                    slot_idx=slot_idx,
                    append_empty_slot_row=append_empty_slot_row,
                    rows_list=rows_list,
                    trade_day_index=trade_day_index,
                    avail_by_day_idx=avail_by_day_idx,
                )

            # round_robin 按“存在信号且有多个可竞争槽位”的分配日推进；
            # 无信号日不消耗轮转游标，避免空转影响下一次真实分配顺序。
            if slot_assignment_mode == "round_robin" and signals and len(slots_to_process) > 1:
                round_robin_cursor = (round_robin_cursor + 1) % slot_count
            pbar.update(slot_count)

    diagnostics: dict[str, object] = {
        "input_signal_rows": int(len(signal_df) if isinstance(signal_df, pd.DataFrame) else 0),
        "prepared_signal_rows": int(len(stock_df) if isinstance(stock_df, pd.DataFrame) else 0),
        "trade_day_count": int(len(trade_days)),
        "slot_count": int(len(keys)),
        "buy_timing": buy_timing,
        "sell_timing": sell_timing,
        "skip_missing_price": int(skip_missing_price),
        "skip_no_next_bar": int(skip_no_next_bar),
        "skip_no_trade": int(skip_no_trade),
        "skip_limit": int(skip_limit),
        "warn_missing_price": int(warn_missing_price),
        "group_cap_deferred": int(group_cap_deferred),
        "group_cap_strict_reject": int(group_cap_strict_reject),
        "group_cap_relax_assign": int(group_cap_relax_assign),
    }
    out = {name: pd.DataFrame(rows, columns=out_cols) for name, rows in dfs_rows.items()}
    for frame in out.values():
        frame.attrs["allocation_diagnostics"] = dict(diagnostics)

    _log_constraint_summary(
        skip_missing_price=skip_missing_price,
        skip_no_next_bar=skip_no_next_bar,
        skip_no_trade=skip_no_trade,
        skip_limit=skip_limit,
        warn_missing_price=warn_missing_price,
    )
    if use_group_cap:
        _log_group_cap_summary(
            diversify_group_by=diversify_group_by,
            max_per_group_per_day=max_per_group_per_day,
            group_cap_fallback=group_cap_fallback,
            group_cap_deferred=group_cap_deferred,
            group_cap_strict_reject=group_cap_strict_reject,
            group_cap_relax_assign=group_cap_relax_assign,
        )

    return AllocationBuildResult(trading_dfs=out, diagnostics=diagnostics)


__all__ = [
    "build_trade_segments",
]
