"""
交易处理模块 - 滚动持仓分配
"""
from __future__ import annotations

import os
from typing import Dict, List, Optional, Any

import numpy as np
import pandas as pd
from tqdm import tqdm

from config import get_config
from core import (
    get_strategy_spec,
    resolve_trade_function,
    MemoryStore,
    ExecutionContext,
    ensure_trade_date_normalized,
    assert_sorted_unique,
    assert_direction_values,
    COL_TRADE_DATE,
    COL_STOCK_CODE,
)
from core.global_store import require_store
from core.pipeline_io import is_fast_pipeline, should_write_outputs
from core.logging_utils import log_info
from core.constants import DIRECTION_BUY, DIRECTION_SELL, SIGNAL_COL_DIRECTION
from core.validators import is_empty_value, normalize_direction, normalize_direction_series, is_sell_signal
from core.price_cache import PriceDataCache
from core.exceptions import PriceDataError
from .signal_candidates import load_candidate_signals
from core.market_rules import infer_limit_pct
from core.constants import FLOAT_TOLERANCE


def clear_folder(folder_path: str) -> None:
    for filename in sorted(os.listdir(folder_path), key=str.casefold):
        file_path = os.path.join(folder_path, filename)
        if os.path.isfile(file_path):
            os.remove(file_path)


def extract_trade_segment(price_df: pd.DataFrame, start_date: pd.Timestamp, *, preprocessed: bool = False) -> pd.DataFrame:
    """
    从价格序列中提取单笔交易段落

    核心功能：根据买入信号日期，提取从该买入点到对应卖出点的完整交易段落。
    支持两种场景：
    1. 有卖出信号：提取买入日至第一个卖出日（含卖出后一交易日）
    2. 无卖出信号：提取买入日至时间序列末尾（自动在末日标注卖出）

    状态机逻辑：
    ```
    买入日期       中间持仓期间         卖出日期        后续日期(可选)
    [BUY signal]  [持仓，无信号]  [SELL signal]  [NaN signal]
    执行成交①     持仓中①          执行平仓①       不再成交
    ```

    关键设计：
    - T日信号在T+1日执行（next-bar-open 执行策略）
    - 若卖出后仍有交易数据，包含卖出后一日的价格（用于计算卖出时的收益）
    - 最后一日的 direction 列被清空，防止被误认为新信号

    Args:
        price_df: 价格DataFrame，需要包含列：
                 trade_date（日期）, stock_code（代码）, open/high/low/close（价格）, direction（信号）
        start_date: 买入信号日期，作为交易段的起点
        preprocessed: 是否已预处理（trade_date已是datetime类型且已排序）
                     True: 跳过日期解析和排序，加快处理
                     False: 执行完整预处理（默认）

    Returns:
        包含交易全过程的DataFrame，列顺序为：
        [trade_date, stock_code, open, high, low, close, direction]
        - direction: 买入日=买入信号，卖出日=卖出信号，其他日期=空值/NaN

    Raises:
        ValueError: price_df 为空或包含 NaT
        KeyError: 缺少必需列
        RuntimeError: 找不到指定日期的买入信号或买入信号在最后一日

    Examples:
        >>> # 获取 2025-05-16 的买入信号交易段
        >>> segment = extract_trade_segment(price_df, pd.Timestamp('2025-05-16'))
        >>> print(f"交易从 {segment['trade_date'].iloc[0]} 到 {segment['trade_date'].iloc[-1]}")
        >>> print(f"持仓天数: {len(segment)}")
    """
    base_cols = [COL_TRADE_DATE, COL_STOCK_CODE, "open", "close", "high", "low", SIGNAL_COL_DIRECTION]
    optional_cols = ["volume"]

    if price_df is None or len(price_df) == 0:
        raise ValueError("price_df 为空，无法提取交易段落。")

    if COL_TRADE_DATE not in price_df.columns:
        raise KeyError("price_df 缺少 trade_date 列，无法提取交易段落。")

    df = price_df
    if preprocessed:
        if not pd.api.types.is_datetime64_any_dtype(df[COL_TRADE_DATE]):
            raise TypeError("preprocessed=True 但 price_df['trade_date'] 不是 datetime64 类型。")

    if not preprocessed:
        df = price_df.copy()
        df = ensure_trade_date_normalized(df, col=COL_TRADE_DATE)
        df = df.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
        assert_sorted_unique(df, [COL_TRADE_DATE], name="price_df trade_date")
    else:
        if not isinstance(df.index, pd.RangeIndex):
            df = df.reset_index(drop=True)

    missing_cols = [c for c in base_cols if c not in df.columns]
    if missing_cols:
        raise KeyError(f"price_df 缺少列 {missing_cols}，无法提取交易段落。")
    cols_in = base_cols + [c for c in optional_cols if c in df.columns]

    start_date = pd.Timestamp(start_date).normalize()
    buy_mask = (df[SIGNAL_COL_DIRECTION] == DIRECTION_BUY) & (df[COL_TRADE_DATE] == start_date)
    buy_idxs = df.index[buy_mask]

    if buy_idxs.empty:
        raise RuntimeError(f"提取交易段落失败：没有找到买入信号 trade_date={start_date}（price_df 内无对应 buy）。")

    start_pos = int(buy_idxs[0])
    if start_pos >= len(df) - 1:
        raise RuntimeError(f"提取交易段落失败：买入信号位于样本最后一天 trade_date={start_date}，无法 next-bar-open 成交。")

    tail = df.iloc[start_pos + 1:]
    sell_idxs = tail.index[tail[SIGNAL_COL_DIRECTION] == DIRECTION_SELL]

    force_sell_at_end = False
    extra_day_included = False
    sell_pos = None

    if sell_idxs.empty:
        end_pos = len(df) - 1
        force_sell_at_end = True
    else:
        sell_pos_list = [int(x) for x in sell_idxs.to_list()]
        sell_pos = sell_pos_list[0]
        extra_pos = sell_pos + 1
        extra_day_included = extra_pos <= (len(df) - 1)
        end_pos = extra_pos if extra_day_included else sell_pos

    segment = df.iloc[start_pos:end_pos + 1][cols_in].copy()

    for c in base_cols:
        if c not in segment.columns:
            segment[c] = np.nan
    for c in optional_cols:
        if c not in segment.columns:
            segment[c] = np.nan
    segment = segment[base_cols + optional_cols]
    if isinstance(segment[SIGNAL_COL_DIRECTION].dtype, pd.CategoricalDtype):
        segment[SIGNAL_COL_DIRECTION] = segment[SIGNAL_COL_DIRECTION].astype(object)

    if force_sell_at_end and not segment.empty:
        segment.loc[segment.index[-1], SIGNAL_COL_DIRECTION] = DIRECTION_SELL

    if (not force_sell_at_end) and extra_day_included and (not segment.empty):
        segment.loc[segment.index[-1], SIGNAL_COL_DIRECTION] = np.nan

    return segment


def build_trade_segments(
    *,
    store: MemoryStore,
    clear_outputs: bool = True,
    signal_df: Optional[pd.DataFrame] = None,
    trade_days: Optional[List[pd.Timestamp] | pd.DataFrame] = None,
    trade_func=None,
    execution_policy=None,
    ctx: ExecutionContext | None = None,
) -> Dict[str, pd.DataFrame]:
    cfg = get_config()
    fast_pipeline = is_fast_pipeline(cfg)
    write_outputs = should_write_outputs(cfg)
    allow_missing_stock_data = bool(cfg.run.allow_missing_stock_data)
    trade_func = resolve_trade_function(trade_func)
    store = require_store(store, name="build_trade_segments")

    folders = [str(cfg.paths.return_date), str(cfg.paths.return_date_with_returns)]
    if clear_outputs:
        if fast_pipeline:
            store.return_date_dict.clear()
            store.return_date_with_returns_dict.clear()
        else:
            for folder in folders:
                if os.path.isdir(folder):
                    clear_folder(folder)

    log_info("生成滚动交易列表中...")

    if signal_df is None or signal_df.empty:
        raise ValueError("未提供 signal_df：请使用 save_signal_data(return_data=True) 传入本次回测的 TopN。")
    signal_df = signal_df.copy()
    signal_df[COL_TRADE_DATE] = pd.to_datetime(signal_df[COL_TRADE_DATE], errors="raise").dt.normalize()
    signal_df = signal_df.sort_values([COL_TRADE_DATE, COL_STOCK_CODE], kind="mergesort").reset_index(drop=True)
    if not signal_df[COL_TRADE_DATE].is_monotonic_increasing:
        raise AssertionError("signal_df trade_date 未按升序排列")
    if SIGNAL_COL_DIRECTION in signal_df.columns:
        signal_df[SIGNAL_COL_DIRECTION] = normalize_direction_series(signal_df[SIGNAL_COL_DIRECTION])
    assert_sorted_unique(signal_df, [COL_TRADE_DATE, COL_STOCK_CODE], name="signal_df trade_date+stock_code")
    assert_direction_values(signal_df, col=SIGNAL_COL_DIRECTION)
    if not {COL_TRADE_DATE, COL_STOCK_CODE}.issubset(signal_df.columns):
        raise KeyError("传入的 signal_df 缺少必要列（trade_date/stock_code），无法生成滚动交易列表。")
    stock_df = signal_df
    if stock_df[COL_TRADE_DATE].isna().any():
        raise ValueError("TopN 信号存在无法解析的 trade_date（请检查 merged_signals.csv / signal_df）。")

    stock_df[COL_STOCK_CODE] = stock_df[COL_STOCK_CODE].astype(str).str.strip()
    if (stock_df[COL_STOCK_CODE] == "").any():
        raise ValueError("TopN 信号存在空 stock_code（请检查 merged_signals.csv / signal_df）。")

    if stock_df.empty:
        raise RuntimeError("TopN 信号为空，无法生成滚动交易列表。")

    spec = get_strategy_spec()
    sort_spec_cols = [col for col, _asc in spec.sort_spec if col and str(col).lower() != COL_TRADE_DATE]
    if not sort_spec_cols:
        raise KeyError("TopN 排序列为空：请在策略中提供 rank/score 等排序字段。")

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
        raise KeyError(
            f"TopN 信号缺少排序列 {missing}，无法稳定分配滚动持仓。"
            "请在 merged_signals.csv / signal_df 保留排序字段。"
        )

    sort_cols_full = [COL_TRADE_DATE] + sort_cols
    sort_asc_full = [True] + sort_asc
    if "stock_code" not in sort_cols_full:
        sort_cols_full.append("stock_code")
        sort_asc_full.append(True)
    stock_df = stock_df.sort_values(sort_cols_full, ascending=sort_asc_full, kind="mergesort").reset_index(drop=True)

    signals_by_date: Dict[pd.Timestamp, List[str]] = {
        d: g[COL_STOCK_CODE].astype(str).tolist()
        for d, g in stock_df.groupby(COL_TRADE_DATE, sort=False)
    }

    # 候补信号（TopN 候选）用于递补：topn_candidate_factor>1 时尝试加载
    candidate_by_date: Dict[pd.Timestamp, List[str]] = {}
    cand_df = load_candidate_signals(
        sort_cols=sort_cols_full,
        sort_asc=sort_asc_full,
        store=store,
        cfg=cfg,
        fast_pipeline=fast_pipeline,
        signal_dir=cfg.paths.signal_data,
    )
    if cand_df is not None:
        candidate_by_date = {
            d: g[COL_STOCK_CODE].astype(str).tolist()
            for d, g in cand_df.groupby(COL_TRADE_DATE, sort=False)
        }

    cal_start_ts = stock_df[COL_TRADE_DATE].min()
    cal_end_ts = stock_df[COL_TRADE_DATE].max()

    if trade_days is None:
        raise ValueError("trade_days 不能为空：请从 save_signal_data(return_data=True) 传入交易日历。")
    if isinstance(trade_days, pd.DataFrame):
        if COL_TRADE_DATE in trade_days.columns:
            trade_days = trade_days[COL_TRADE_DATE].to_list()
        elif "cal_date" in trade_days.columns:
            trade_days = trade_days["cal_date"].to_list()
        else:
            raise KeyError("trade_days DataFrame 缺少 trade_date/cal_date 列。")

    trade_days = [pd.Timestamp(d).normalize() for d in trade_days if pd.notna(d)]
    trade_days = sorted([d for d in trade_days if cal_start_ts <= d <= cal_end_ts])
    if not trade_days:
        raise RuntimeError("trade_days 过滤后为空：请检查传入的 trade_days 是否覆盖信号日期范围。")

    next_date_map = {trade_days[i]: trade_days[i + 1] for i in range(len(trade_days) - 1)}

    num_j = int(spec.portfolio_num_j)
    num_i = int(spec.portfolio_num_i)
    out_cols = [COL_TRADE_DATE, COL_STOCK_CODE, "open", "close", "high", "low", SIGNAL_COL_DIRECTION, "volume"]
    dfs_rows: Dict[str, List[dict]] = {}
    keys: List[str] = []

    for j in range(1, num_j + 1):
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

    price_cache = PriceDataCache(
        cfg=cfg,
        store=store,
        use_store=fast_pipeline,
        allow_missing=allow_missing_stock_data,
    )

    def _load_price_df(code: str) -> pd.DataFrame | None:
        return price_cache.get(code, allow_missing=allow_missing_stock_data)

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
        }
        up_pct, down_pct = infer_limit_pct(
            code,
            base_up_pct=float(cons.limit_up_pct),
            base_down_pct=float(cons.limit_down_pct),
        )
        meta["limit_up_pct"] = float(up_pct)
        meta["limit_down_pct"] = float(down_pct)
        price_meta_cache[code] = meta
        return meta

    def _check_tradable_fast(meta: Dict[str, Any], idx: int) -> tuple[bool, str]:
        # idx 已保证不是最后一天
        i1 = idx + 1
        prev_close = meta["close"][idx]
        open_price = meta["open"][i1]
        high_price = meta["high"][i1]
        low_price = meta["low"][i1]
        close_price = meta["close"][i1]
        volume_arr = meta["volume"]
        volume = volume_arr[i1] if volume_arr is not None else None

        # 与 constraints.is_tradable 对齐：价格不可解析/非有限视为 missing_price（可放行）
        try:
            prices_f = [
                float(prev_close),
                float(open_price),
                float(high_price),
                float(low_price),
                float(close_price),
            ]
        except Exception:
            if cons.require_next_bar:
                return False, "missing_price"
            return True, "missing_price"
        if any((not np.isfinite(p)) for p in prices_f):
            if cons.require_next_bar:
                return False, "missing_price"
            return True, "missing_price"

        if cons.enable_no_trade_day:
            no_trade = (
                abs(prices_f[1]) <= FLOAT_TOLERANCE
                or abs(prices_f[2]) <= FLOAT_TOLERANCE
                or abs(prices_f[3]) <= FLOAT_TOLERANCE
                or abs(prices_f[4]) <= FLOAT_TOLERANCE
            )
            if not no_trade:
                try:
                    vol_f = float(volume) if volume is not None else float("nan")
                except Exception:
                    vol_f = float("nan")
                if (not np.isfinite(vol_f)) or vol_f <= FLOAT_TOLERANCE:
                    no_trade = True
            if no_trade:
                return False, "no_trade_day"

        if cons.enable_limit:
            is_flat = (
                abs(prices_f[1] - prices_f[2]) <= FLOAT_TOLERANCE
                and abs(prices_f[2] - prices_f[3]) <= FLOAT_TOLERANCE
                and abs(prices_f[3] - prices_f[4]) <= FLOAT_TOLERANCE
            )
            if is_flat and prices_f[0] > FLOAT_TOLERANCE:
                limit_up = prices_f[0] * (1.0 + float(meta["limit_up_pct"]))
                if prices_f[4] >= limit_up - FLOAT_TOLERANCE:
                    return False, "limit_locked"

        return True, "ok"

    def _append_row_from_pos(
        rows: List[dict],
        meta: Dict[str, Any],
        pos: int,
        *,
        force_sell: bool = False,
    ) -> None:
        dir_val = meta["dir"][pos]
        if force_sell:
            dir_val = DIRECTION_SELL
        volume_arr = meta["volume"]
        rows.append(
            {
                COL_TRADE_DATE: meta["dates"][pos],
                COL_STOCK_CODE: meta["stock_codes"][pos],
                "open": meta["open"][pos],
                "close": meta["close"][pos],
                "high": meta["high"][pos],
                "low": meta["low"][pos],
                SIGNAL_COL_DIRECTION: dir_val,
                "volume": (volume_arr[pos] if volume_arr is not None else np.nan),
            }
        )

    cons = cfg.trade_constraints
    total = len(trade_days) * len(keys)
    warn_missing_price = 0
    skip_missing_price = 0
    skip_no_next_bar = 0
    skip_no_trade = 0
    skip_limit = 0
    with tqdm(total=total, desc="处理中", disable=bool(cfg.run.quiet)) as pbar:
        for date in trade_days:
            date = pd.Timestamp(date).normalize()
            date_np = np.datetime64(date, "ns")
            base_signals = signals_by_date.get(date, [])
            extra_signals = candidate_by_date.get(date, [])
            signals: List[str] = []
            for code in base_signals + extra_signals:
                c = str(code).strip()
                if c and c not in signals:
                    signals.append(c)
            sig_idx = 0

            for key in keys:
                rows = dfs_rows[key]
                last_date = rows[-1][COL_TRADE_DATE]
                if isinstance(last_date, pd.Timestamp):
                    last_match = (last_date == date)
                else:
                    last_match = (np.datetime64(last_date, "ns") == date_np)
                if not last_match:
                    pbar.update(1)
                    continue

                next_date = next_date_map.get(date)
                if next_date is None:
                    pbar.update(1)
                    continue

                last_row = rows[-1]
                stock_code_val = last_row.get(COL_STOCK_CODE)
                row_is_empty = is_empty_value(stock_code_val)
                last_dir = normalize_direction(last_row.get(SIGNAL_COL_DIRECTION))
                allow_reentry = (not row_is_empty) and is_sell_signal(last_dir)

                assigned = False
                if row_is_empty or allow_reentry:
                    while sig_idx < len(signals):
                        code = signals[sig_idx]
                        sig_idx += 1

                        try:
                            price_df = _load_price_df(code)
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

                        meta = _get_price_meta(code, price_df)
                        dates_arr = meta["dates"]
                        idx = int(np.searchsorted(dates_arr, date_np, side="left"))
                        if idx >= len(dates_arr) or dates_arr[idx] != date_np:
                            skip_missing_price += 1
                            continue
                        if idx >= meta["last_idx"]:
                            skip_no_next_bar += 1
                            continue

                        ok, reason = _check_tradable_fast(meta, idx)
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
                            seg_end = meta["last_idx"]
                            force_sell_end = True
                        else:
                            seg_end = int(sell_pos_arr[next_sell_ptr])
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
                                for pos in range(idx + 1, seg_end + 1):
                                    _append_row_from_pos(
                                        rows,
                                        meta,
                                        pos,
                                        force_sell=(force_sell_end and pos == seg_end),
                                    )
                        else:
                            for pos in range(idx, seg_end + 1):
                                _append_row_from_pos(
                                    rows,
                                    meta,
                                    pos,
                                    force_sell=(force_sell_end and pos == seg_end),
                                )

                        assigned = True
                        break

                if not assigned:
                    rows.append({
                        COL_TRADE_DATE: next_date,
                        COL_STOCK_CODE: None,
                        "open": np.nan,
                        "close": np.nan,
                        "high": np.nan,
                        "low": np.nan,
                        SIGNAL_COL_DIRECTION: None,
                        "volume": np.nan,
                    })

                pbar.update(1)

    out = {name: pd.DataFrame(rows, columns=out_cols) for name, rows in dfs_rows.items()}

    if fast_pipeline:
        store.return_date_dict.clear()
        store.return_date_dict.update({k: v.copy() for k, v in out.items()})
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

    return out
