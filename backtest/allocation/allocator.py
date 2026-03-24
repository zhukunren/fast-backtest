"""
Rolling portfolio allocation from TopN daily signals.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

from core.constants import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
)
from core.global_store import MemoryStore, require_store
from core.invariants import assert_direction_values, assert_sorted_unique
from core.constants import DIRECTION_SELL, FLOAT_TOLERANCE, SIGNAL_COL_DIRECTION
from core.exceptions import DataValidationError
from core.exceptions import PriceDataError
from core.logging_utils import log_info, log_warn
from core.market_rules import infer_limit_pct
from core.pipeline_io import is_fast_pipeline, should_write_outputs
from core.price_cache import PriceDataCache
from core.schema import SIGNAL_NORMALIZED_ATTR, SIGNAL_SORTED_DATE_CODE_ATTR
from core.normalizers import normalize_direction_series

from ..context import BacktestContext
from ..trade_calendar import normalize_trade_days_index
from .candidates import load_candidate_signals
from .reentry_policy import EmptyReentryController


def clear_folder(folder_path: str) -> None:
    for filename in sorted(os.listdir(folder_path), key=str.casefold):
        file_path = os.path.join(folder_path, filename)
        if os.path.isfile(file_path):
            os.remove(file_path)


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


def build_trade_segments(
    *,
    store: MemoryStore,
    clear_outputs: bool = True,
    signal_df: Optional[pd.DataFrame] = None,
    trade_days: Optional[pd.DatetimeIndex | list[pd.Timestamp] | pd.DataFrame] = None,
    trade_func=None,
    execution_policy=None,
    ctx: BacktestContext | None = None,
    cfg=None,
    spec=None,
) -> Dict[str, pd.DataFrame]:
    execution_policy = execution_policy or getattr(ctx, "execution_policy", None)
    if execution_policy is None:
        raise DataValidationError(
            "execution_policy 不能为空：请显式传入 execution_policy（或提供包含 execution_policy 的 ctx）。"
        )
    cfg = cfg or getattr(ctx, "cfg", None)
    if cfg is None:
        raise DataValidationError("build_trade_segments 需要显式传入 cfg（或提供包含 cfg 的 ctx）。")
    fast_pipeline = is_fast_pipeline(cfg)
    write_outputs = should_write_outputs(cfg)
    allow_missing_stock_data = bool(cfg.run.allow_missing_stock_data)
    store = require_store(store, name="build_trade_segments")

    folders = [str(cfg.paths.return_date), str(cfg.paths.return_date_with_returns)]
    if clear_outputs:
        if fast_pipeline:
            store.portfolio.return_date_dict.clear()
            store.portfolio.return_date_with_returns_dict.clear()
        else:
            for folder in folders:
                if os.path.isdir(folder):
                    clear_folder(folder)

    log_info("生成滚动交易列表中...")

    if signal_df is None or signal_df.empty:
        raise DataValidationError("未提供 signal_df：请使用 run_signal_pipeline(return_data=True) 传入本次回测的 TopN。")
    if not {COL_TRADE_DATE, COL_STOCK_CODE}.issubset(signal_df.columns):
        raise DataValidationError("传入的 signal_df 缺少必要列（trade_date/stock_code），无法生成滚动交易列表。")
    signal_attrs = signal_df.attrs
    assume_normalized = bool(signal_attrs.get(SIGNAL_NORMALIZED_ATTR, False))
    assume_sorted_date_code = bool(signal_attrs.get(SIGNAL_SORTED_DATE_CODE_ATTR, False))
    stock_df = signal_df
    if not pd.api.types.is_datetime64_any_dtype(stock_df[COL_TRADE_DATE]):
        stock_df = stock_df.copy()
        stock_df[COL_TRADE_DATE] = pd.to_datetime(stock_df[COL_TRADE_DATE], errors="raise").dt.normalize()
        assume_normalized = False
        assume_sorted_date_code = False
    if SIGNAL_COL_DIRECTION in stock_df.columns and not assume_normalized:
        if stock_df is signal_df:
            stock_df = stock_df.copy()
        stock_df[SIGNAL_COL_DIRECTION] = normalize_direction_series(stock_df[SIGNAL_COL_DIRECTION])
        assert_direction_values(stock_df, col=SIGNAL_COL_DIRECTION)
    if stock_df[COL_TRADE_DATE].isna().any():
        raise DataValidationError("TopN 信号存在无法解析的 trade_date（请检查 merged_signals.csv / signal_df）。")

    if not assume_normalized:
        if stock_df is signal_df:
            stock_df = stock_df.copy()
        stock_df[COL_STOCK_CODE] = stock_df[COL_STOCK_CODE].astype(str).str.strip()
        if (stock_df[COL_STOCK_CODE] == "").any():
            raise DataValidationError("TopN 信号存在空 stock_code（请检查 merged_signals.csv / signal_df）。")
    elif not isinstance(stock_df.index, pd.RangeIndex):
        stock_df = stock_df.reset_index(drop=True)

    if stock_df.empty:
        raise DataValidationError("TopN 信号为空，无法生成滚动交易列表。")

    spec = spec or getattr(ctx, "spec", None)
    if spec is None:
        raise DataValidationError("build_trade_segments 需要显式传入 spec（或提供包含 spec 的 ctx）。")
    sort_spec_cols = [col for col, _asc in spec.sort_spec if col and str(col).lower() != COL_TRADE_DATE]
    if not sort_spec_cols:
        raise DataValidationError("TopN 排序列为空：请在策略中提供 rank/score 等排序字段。")

    sort_cols = []
    sort_asc = []
    for col, asc in spec.sort_spec:
        if not col:
            continue
        if str(col).lower() == COL_TRADE_DATE:
            continue
        sort_cols.append(col)
        sort_asc.append(bool(asc))

    missing = [c for c in sort_cols if c not in stock_df.columns]
    if missing:
        raise DataValidationError(
            f"TopN 信号缺少排序列 {missing}，无法稳定分配滚动持仓。"
            "请在 merged_signals.csv / signal_df 保留排序字段。"
        )

    sort_cols_full = [COL_TRADE_DATE] + sort_cols
    sort_asc_full = [True] + sort_asc
    if COL_STOCK_CODE not in sort_cols_full:
        sort_cols_full.append(COL_STOCK_CODE)
        sort_asc_full.append(True)
    if not (assume_normalized and assume_sorted_date_code):
        stock_df = stock_df.sort_values(sort_cols_full, ascending=sort_asc_full, kind="mergesort").reset_index(drop=True)
        if not stock_df[COL_TRADE_DATE].is_monotonic_increasing:
            raise AssertionError("signal_df trade_date 未按升序排列")
        if stock_df.duplicated([COL_TRADE_DATE, COL_STOCK_CODE]).any():
            dup = (
                stock_df.loc[stock_df.duplicated([COL_TRADE_DATE, COL_STOCK_CODE]), [COL_TRADE_DATE, COL_STOCK_CODE]]
                .head(5)
                .to_dict(orient="records")
            )
            raise DataValidationError(f"signal_df trade_date+stock_code 存在重复: {dup}")

    trade_days_idx = normalize_trade_days_index(trade_days, name="trade_days")
    if trade_days_idx.empty:
        raise DataValidationError("trade_days 过滤后为空：请检查传入的 trade_days 是否覆盖信号日期范围。")
    signal_days_idx = pd.DatetimeIndex(stock_df[COL_TRADE_DATE]).normalize()
    missing_signal_days = signal_days_idx.difference(trade_days_idx)
    if len(missing_signal_days) > 0:
        sample = [pd.Timestamp(d).strftime("%Y-%m-%d") for d in missing_signal_days[:5]]
        raise DataValidationError(f"signal_df 存在不在 trade_days 中的日期：{sample}")
    trade_days = trade_days_idx.to_list()
    full_window_end_ts = pd.Timestamp(trade_days_idx[-1]).normalize()

    buy_timing = str(getattr(execution_policy, "buy_timing", "")).strip().lower() or "next_open"
    end_day_filtered_topn = 0
    end_day_filtered_candidate = 0
    if buy_timing == "next_open":
        last_trade_day = trade_days[-1]
        last_mask = stock_df[COL_TRADE_DATE].eq(last_trade_day)
        end_day_filtered_topn = int(last_mask.sum())
        if end_day_filtered_topn:
            stock_df = stock_df.loc[~last_mask].reset_index(drop=True)
            log_warn(
                "窗口末日信号无法 next_open 执行："
                f"已过滤 {end_day_filtered_topn} 条 trade_date={last_trade_day.strftime('%Y-%m-%d')}。"
            )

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

    if use_group_cap:
        signals_by_date: Dict[pd.Timestamp, tuple[tuple[str, str], ...]] = _build_candidate_records_by_date(
            stock_df,
            group_by=diversify_group_by,
        )
    else:
        signals_by_date = _build_signal_records_by_date(stock_df)

    # 候补信号（TopN 候选）用于递补：topn_candidate_factor>1 时尝试加载
    candidate_by_date: Dict[pd.Timestamp, tuple[tuple[str, str], ...]] = {}
    cand_df = load_candidate_signals(
        sort_cols=sort_cols_full,
        sort_asc=sort_asc_full,
        store=store,
        cfg=cfg,
        fast_pipeline=fast_pipeline,
        signal_dir=cfg.paths.signal_data,
    )
    if cand_df is not None:
        if buy_timing == "next_open":
            last_trade_day = trade_days[-1]
            last_mask = cand_df[COL_TRADE_DATE].eq(last_trade_day)
            end_day_filtered_candidate = int(last_mask.sum())
            if end_day_filtered_candidate:
                cand_df = cand_df.loc[~last_mask].reset_index(drop=True)
        if use_group_cap:
            candidate_by_date = _build_candidate_records_by_date(
                cand_df,
                group_by=diversify_group_by,
            )
        else:
            candidate_by_date = _build_signal_records_by_date(cand_df)
    if end_day_filtered_candidate:
        log_warn(
            "窗口末日候补信号无法 next_open 执行："
            f"已过滤 {end_day_filtered_candidate} 条 trade_date={trade_days[-1].strftime('%Y-%m-%d')}。"
        )

    if candidate_by_date:
        merged_signals_by_date: Dict[pd.Timestamp, tuple[tuple[str, str], ...]] = {}
        for date, base_records in signals_by_date.items():
            extra_records = candidate_by_date.get(date)
            if not extra_records:
                merged_signals_by_date[date] = base_records
                continue
            seen_codes = {code for code, _group_key in base_records}
            merged_records = list(base_records)
            for code, group_key in extra_records:
                if code and code not in seen_codes:
                    seen_codes.add(code)
                    merged_records.append((code, group_key))
            merged_signals_by_date[date] = tuple(merged_records)
        for date, extra_records in candidate_by_date.items():
            if date in merged_signals_by_date:
                continue
            merged_signals_by_date[date] = tuple(
                (code, group_key) for code, group_key in extra_records if code
            )
    else:
        merged_signals_by_date = signals_by_date

    next_date_map = {trade_days[i]: trade_days[i + 1] for i in range(len(trade_days) - 1)}

    # Pre-convert trade_days to numpy datetime64 for fast comparison in main loop
    trade_days_np = np.array(trade_days, dtype="datetime64[ns]")
    trade_day_index = {trade_days_np[i]: i for i in range(len(trade_days_np))}
    full_window_end_np = np.datetime64(full_window_end_ts, "ns")

    num_j = int(spec.portfolio_num_j)
    num_i = int(spec.portfolio_num_i)
    empty_reentry_mode = str(getattr(cfg.portfolio, "empty_reentry_mode", "fill_all")).strip().lower() or "fill_all"
    slot_assignment_mode = str(getattr(cfg.portfolio, "slot_assignment_mode", "fixed")).strip().lower() or "fixed"
    if slot_assignment_mode not in {"fixed", "round_robin"}:
        raise DataValidationError(
            "portfolio.slot_assignment_mode 仅支持 fixed/round_robin，"
            f"当前为 {slot_assignment_mode!r}。"
        )
    out_cols = [COL_TRADE_DATE, COL_STOCK_CODE, "open", "close", "high", "low", SIGNAL_COL_DIRECTION, "volume"]
    dfs_rows: Dict[str, list[dict]] = {}
    keys: list[str] = []

    fill_all_init = empty_reentry_mode == "fill_all"
    for j in range(1, num_j + 1):
        if fill_all_init:
            init_dates = trade_days[:1]
        else:
            init_dates = trade_days[:j] if len(trade_days) >= j else trade_days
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

    rows_list = [dfs_rows[key] for key in keys]
    reentry_controller = EmptyReentryController(mode=empty_reentry_mode, num_j=num_j, num_i=num_i)

    price_cache = PriceDataCache(
        cfg=cfg,
        store=store,
        use_store=fast_pipeline,
        allow_missing=allow_missing_stock_data,
    )

    def _load_price_df(code: str) -> pd.DataFrame | None:
        return price_cache.get(code, allow_missing=allow_missing_stock_data)

    cons = cfg.trade_constraints
    cons_enable_no_trade = bool(cons.enable_no_trade_day)
    cons_enable_limit = bool(cons.enable_limit)
    cons_require_next_bar = bool(cons.require_next_bar)
    buy_is_signal_close = buy_timing == "signal_close"
    price_meta_cache: Dict[str, Dict[str, Any]] = {}

    def _get_price_meta(code: str, price_df: pd.DataFrame) -> Dict[str, Any]:
        meta = price_meta_cache.get(code)
        if meta is not None:
            return meta
        dates = price_df[COL_TRADE_DATE].to_numpy(copy=False)
        if not np.issubdtype(dates.dtype, np.datetime64):
            dates = pd.to_datetime(dates, errors="raise").to_numpy()
        dirs = price_df[SIGNAL_COL_DIRECTION].to_numpy(copy=False)
        meta = {
            "dates": dates,
            "stock_codes": price_df[COL_STOCK_CODE].to_numpy(copy=False),
            "open": price_df["open"].to_numpy(copy=False),
            "close": price_df["close"].to_numpy(copy=False),
            "high": price_df["high"].to_numpy(copy=False),
            "low": price_df["low"].to_numpy(copy=False),
            "dir": dirs,
            "volume": (price_df["volume"].to_numpy(copy=False) if "volume" in price_df.columns else None),
            "sell_pos": np.flatnonzero(dirs == DIRECTION_SELL),
            "last_idx": int(len(price_df) - 1),
            "window_last_idx": int(np.searchsorted(dates, full_window_end_np, side="right")) - 1,
            "stock_name": (str(price_df["stock_name"].iloc[0]).strip() if "stock_name" in price_df.columns and len(price_df) > 0 else None),
        }
        up_pct, down_pct = infer_limit_pct(
            code,
            base_up_pct=float(cons.limit_up_pct),
            base_down_pct=float(cons.limit_down_pct),
            stock_name=meta["stock_name"],
        )
        meta["limit_up_pct"] = float(up_pct)
        meta["limit_down_pct"] = float(down_pct)
        price_meta_cache[code] = meta
        return meta

    def _check_tradable_fast(meta: Dict[str, Any], idx: int) -> tuple[bool, str]:
        exec_idx = idx if buy_is_signal_close else idx + 1
        prev_idx = idx - 1 if buy_is_signal_close else idx
        if exec_idx > meta["last_idx"]:
            return False, "missing_price"
        prev_close = meta["close"][prev_idx] if 0 <= prev_idx <= meta["last_idx"] else np.nan
        open_price = meta["open"][exec_idx]
        high_price = meta["high"][exec_idx]
        low_price = meta["low"][exec_idx]
        close_price = meta["close"][exec_idx]
        volume_arr = meta["volume"]
        volume = volume_arr[exec_idx] if volume_arr is not None else None

        prev_close_ok = buy_is_signal_close or np.isfinite(prev_close)
        if not (
            prev_close_ok
            and np.isfinite(open_price)
            and np.isfinite(high_price)
            and np.isfinite(low_price)
            and np.isfinite(close_price)
        ):
            if cons_require_next_bar:
                return False, "missing_price"
            return True, "missing_price"

        if cons_enable_no_trade:
            no_trade = (
                abs(open_price) <= FLOAT_TOLERANCE
                or abs(high_price) <= FLOAT_TOLERANCE
                or abs(low_price) <= FLOAT_TOLERANCE
                or abs(close_price) <= FLOAT_TOLERANCE
            )
            if not no_trade:
                if volume is None:
                    no_trade = True
                else:
                    vol_f = float(volume)
                    if (not np.isfinite(vol_f)) or vol_f <= FLOAT_TOLERANCE:
                        no_trade = True
            if no_trade:
                return False, "no_trade_day"

        if cons_enable_limit:
            is_flat = (
                abs(open_price - high_price) <= FLOAT_TOLERANCE
                and abs(high_price - low_price) <= FLOAT_TOLERANCE
                and abs(low_price - close_price) <= FLOAT_TOLERANCE
            )
            if is_flat and np.isfinite(prev_close) and prev_close > FLOAT_TOLERANCE:
                limit_up = prev_close * (1.0 + meta["limit_up_pct"])
                if close_price >= limit_up - FLOAT_TOLERANCE:
                    return False, "limit_locked"

        return True, "ok"

    def _append_segment_rows(
        rows: list[dict],
        meta: Dict[str, Any],
        start: int,
        end: int,
        *,
        force_sell_at_end: bool = False,
    ) -> None:
        """Append rows for positions [start, end] from meta arrays."""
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

    avail_by_day_idx: list[list[int]] = [[] for _ in range(len(trade_days_np))]

    def _schedule_slot(slot_idx: int) -> None:
        last_date_val = rows_list[slot_idx][-1][COL_TRADE_DATE]
        day_idx = trade_day_index.get(np.datetime64(last_date_val, "ns"))
        if day_idx is not None:
            avail_by_day_idx[day_idx].append(slot_idx)

    for slot_idx in range(len(rows_list)):
        _schedule_slot(slot_idx)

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
    load_price_df = _load_price_df
    get_price_meta = _get_price_meta
    check_tradable_fast = _check_tradable_fast
    append_segment_rows = _append_segment_rows
    schedule_slot = _schedule_slot
    with _make_progress_bar(cfg=cfg, total=total, desc="处理中") as pbar:
        slot_count = len(keys)
        for day_idx in range(len(trade_days)):
            date = trade_days[day_idx]
            date_np = trade_days_np[day_idx]
            signals = merged_signals_by_date.get(date, ())
            sig_idx = 0
            deferred_signals: list[tuple[str, str]] = []
            deferred_idx = 0
            group_assign_count: dict[str, int] = {}

            slots_to_process = avail_by_day_idx[day_idx]
            if not slots_to_process:
                pbar.update(slot_count)
                continue
            avail_by_day_idx[day_idx] = []

            next_date = next_date_map.get(date)
            if next_date is None and buy_timing != "signal_close":
                pbar.update(slot_count)
                continue

            slots_to_process = _order_slots_for_assignment(
                slots_to_process,
                slot_assignment_mode=slot_assignment_mode,
                round_robin_cursor=round_robin_cursor,
            )
            eligible_open_slots = None
            if not use_fill_all_reentry:
                eligible_open_slots = reentry_controller.eligible_open_slots(
                    day_idx=day_idx,
                    signals_present=bool(signals),
                    slots_to_process=slots_to_process,
                    rows_list=rows_list,
                )
            for slot_idx in slots_to_process:
                rows = rows_list[slot_idx]

                last_row = rows[-1]
                stock_code_val = last_row[COL_STOCK_CODE]
                row_is_empty = stock_code_val is None or stock_code_val == ""
                allow_reentry = (not row_is_empty) and last_row[SIGNAL_COL_DIRECTION] == DIRECTION_SELL
                can_open_today = use_fill_all_reentry or (slot_idx in eligible_open_slots)

                assigned = False
                if can_open_today and (row_is_empty or allow_reentry):
                    while True:
                        relax_phase = False
                        if sig_idx < len(signals):
                            code, group_key = signals[sig_idx]
                            sig_idx += 1
                            if (
                                use_group_cap
                                and group_assign_count.get(group_key, 0) >= max_per_group_per_day
                            ):
                                group_cap_deferred += 1
                                if group_cap_fallback == "relax":
                                    deferred_signals.append((code, group_key))
                                else:
                                    group_cap_strict_reject += 1
                                continue
                        elif use_group_cap and group_cap_fallback == "relax" and deferred_idx < len(deferred_signals):
                            code, group_key = deferred_signals[deferred_idx]
                            deferred_idx += 1
                            relax_phase = True
                        else:
                            break

                        try:
                            price_df = load_price_df(code)
                        except PriceDataError:
                            if not allow_missing_stock_data:
                                raise
                            skip_missing_price += 1
                            continue
                        if price_df is None:
                            if not allow_missing_stock_data:
                                raise PriceDataError(f"{code}: stock_data 缺失")
                            skip_missing_price += 1
                            continue

                        meta = get_price_meta(code, price_df)
                        dates_arr = meta["dates"]
                        last_allowed_idx = meta["window_last_idx"]
                        if last_allowed_idx < 0:
                            skip_missing_price += 1
                            continue

                        idx = int(np.searchsorted(dates_arr, date_np, side="left"))
                        if idx >= len(dates_arr) or dates_arr[idx] != date_np:
                            skip_missing_price += 1
                            continue
                        if buy_timing == "next_open":
                            if idx >= meta["last_idx"] or idx + 1 > last_allowed_idx:
                                skip_no_next_bar += 1
                                continue
                        elif idx > last_allowed_idx:
                            skip_missing_price += 1
                            continue

                        ok, reason = check_tradable_fast(meta, idx)
                        if not ok:
                            if reason == "no_trade_day":
                                skip_no_trade += 1
                            elif reason == "limit_locked":
                                skip_limit += 1
                            else:
                                skip_missing_price += 1
                            continue
                        if reason == "missing_price":
                            warn_missing_price += 1

                        sell_pos_arr = meta["sell_pos"]
                        next_sell_ptr = int(np.searchsorted(sell_pos_arr, idx + 1, side="left"))
                        force_sell_end = False
                        if next_sell_ptr >= len(sell_pos_arr):
                            seg_end = last_allowed_idx
                            force_sell_end = seg_end >= meta["last_idx"]
                        else:
                            natural_sell_idx = int(sell_pos_arr[next_sell_ptr])
                            seg_end = min(natural_sell_idx, last_allowed_idx)
                        if seg_end < idx:
                            skip_missing_price += 1
                            continue

                        if row_is_empty:
                            last_row[COL_STOCK_CODE] = meta["stock_codes"][idx]
                            last_row["open"] = meta["open"][idx]
                            last_row["close"] = meta["close"][idx]
                            last_row["high"] = meta["high"][idx]
                            last_row["low"] = meta["low"][idx]
                            last_row[SIGNAL_COL_DIRECTION] = meta["dir"][idx]
                            volume_arr = meta["volume"]
                            last_row["volume"] = volume_arr[idx] if volume_arr is not None else np.nan
                            if seg_end > idx:
                                append_segment_rows(
                                    rows, meta, idx + 1, seg_end,
                                    force_sell_at_end=force_sell_end,
                                )
                        else:
                            append_segment_rows(
                                rows, meta, idx, seg_end,
                                force_sell_at_end=force_sell_end,
                            )

                        if use_group_cap:
                            group_assign_count[group_key] = group_assign_count.get(group_key, 0) + 1
                            if relax_phase:
                                group_cap_relax_assign += 1
                        assigned = True
                        break

                if not assigned and next_date is not None:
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

                if next_date is not None:
                    schedule_slot(slot_idx)

            if slot_assignment_mode == "round_robin" and signals and len(slots_to_process) > 1:
                round_robin_cursor = (round_robin_cursor + 1) % slot_count
            pbar.update(slot_count)

    out = {name: pd.DataFrame(rows, columns=out_cols) for name, rows in dfs_rows.items()}

    if fast_pipeline:
        store.portfolio.return_date_dict.clear()
        store.portfolio.return_date_dict.update(out)
    elif write_outputs:
        os.makedirs(cfg.paths.return_date, exist_ok=True)
        for name, df_out in out.items():
            df_out.to_csv(os.path.join(str(cfg.paths.return_date), f"{name}.csv"), index=False)
        log_info("滚动交易列表已保存")

    skipped_total = skip_missing_price + skip_no_next_bar + skip_no_trade + skip_limit
    if skipped_total > 0 or warn_missing_price > 0:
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
    if use_group_cap:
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

    return out


__all__ = [
    "build_trade_segments",
    "clear_folder",
]
