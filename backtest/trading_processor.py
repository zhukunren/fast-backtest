"""
交易处理模块 - 滚动持仓分配
"""
from __future__ import annotations

import os
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
from tqdm import tqdm

from config import get_config
from core import (
    get_strategy_spec,
    resolve_trade_function,
    get_store,
    MemoryStore,
    normalize_price_frame,
    ExecutionContext,
    ensure_trade_date_normalized,
    assert_sorted_unique,
    assert_direction_values,
)
from core.constants import DIRECTION_BUY, DIRECTION_SELL, SIGNAL_COL_DIRECTION
from .constraints import is_no_trade_day, is_limit_locked


def clear_folder(folder_path: str) -> None:
    for filename in os.listdir(folder_path):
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
    base_cols = ["trade_date", "stock_code", "open", "close", "high", "low", "direction"]
    optional_cols = ["volume"]

    if price_df is None or len(price_df) == 0:
        raise ValueError("price_df 为空，无法提取交易段落。")

    if "trade_date" not in price_df.columns:
        raise KeyError("price_df 缺少 trade_date 列，无法提取交易段落。")

    df = price_df
    if preprocessed:
        if not pd.api.types.is_datetime64_any_dtype(df["trade_date"]):
            raise TypeError("preprocessed=True 但 price_df['trade_date'] 不是 datetime64 类型。")

    if not preprocessed:
        df = price_df.copy()
        df = ensure_trade_date_normalized(df, col="trade_date")
        df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        assert_sorted_unique(df, ["trade_date"], name="price_df trade_date")
    else:
        if not isinstance(df.index, pd.RangeIndex):
            df = df.reset_index(drop=True)

    missing_cols = [c for c in base_cols if c not in df.columns]
    if missing_cols:
        raise KeyError(f"price_df 缺少列 {missing_cols}，无法提取交易段落。")
    cols_in = base_cols + [c for c in optional_cols if c in df.columns]

    start_date = pd.Timestamp(start_date).normalize()
    buy_mask = (df[SIGNAL_COL_DIRECTION] == DIRECTION_BUY) & (df["trade_date"] == start_date)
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
    if isinstance(segment["direction"].dtype, pd.CategoricalDtype):
        segment["direction"] = segment["direction"].astype(object)

    if force_sell_at_end and not segment.empty:
        segment.loc[segment.index[-1], SIGNAL_COL_DIRECTION] = DIRECTION_SELL

    if (not force_sell_at_end) and extra_day_included and (not segment.empty):
        segment.loc[segment.index[-1], SIGNAL_COL_DIRECTION] = np.nan

    return segment


def save_paper_trading_data(
    clear_outputs: bool = True,
    write_files: bool = True,
    signal_df: Optional[pd.DataFrame] = None,
    trade_days: Optional[List[pd.Timestamp] | pd.DataFrame] = None,
    trade_func=None,
    store: MemoryStore | None = None,
    execution_policy=None,
    ctx: ExecutionContext | None = None,
) -> Dict[str, pd.DataFrame]:
    cfg = get_config()
    fast_pipeline = bool(cfg.run.fast_pipeline)
    trade_func = resolve_trade_function(trade_func)
    store = store or get_store()

    folders = [str(cfg.paths.return_date), str(cfg.paths.return_date_with_returns)]
    if clear_outputs:
        if fast_pipeline:
            store.return_date_dict.clear()
            store.return_date_with_returns_dict.clear()
        else:
            for folder in folders:
                if os.path.isdir(folder):
                    clear_folder(folder)

    print("生成滚动交易列表中...")

    if signal_df is None or signal_df.empty:
        raise ValueError("未提供 signal_df：请使用 save_signal_data(return_data=True) 传入本次回测的 TopN。")
    signal_df = signal_df.copy()
    signal_df["trade_date"] = pd.to_datetime(signal_df["trade_date"], errors="raise").dt.normalize()
    signal_df = signal_df.sort_values(["trade_date", "stock_code"], kind="mergesort").reset_index(drop=True)
    if not signal_df["trade_date"].is_monotonic_increasing:
        raise AssertionError("signal_df trade_date 未按升序排列")
    assert_sorted_unique(signal_df, ["trade_date", "stock_code"], name="signal_df trade_date+stock_code")
    assert_direction_values(signal_df, col=SIGNAL_COL_DIRECTION)
    if not {"trade_date", "stock_code"}.issubset(signal_df.columns):
        raise KeyError("传入的 signal_df 缺少必要列（trade_date/stock_code），无法生成滚动交易列表。")
    stock_df = signal_df.copy()

    stock_df["trade_date"] = pd.to_datetime(stock_df["trade_date"], errors="raise").dt.normalize()
    if stock_df["trade_date"].isna().any():
        raise ValueError("TopN 信号存在无法解析的 trade_date（请检查 merged_signals.csv / signal_df）。")

    stock_df["stock_code"] = stock_df["stock_code"].astype(str).str.strip()
    if (stock_df["stock_code"] == "").any():
        raise ValueError("TopN 信号存在空 stock_code（请检查 merged_signals.csv / signal_df）。")

    if stock_df.empty:
        raise RuntimeError("TopN 信号为空，无法生成滚动交易列表。")

    spec = get_strategy_spec()
    sort_spec_cols = [col for col, _asc in spec.sort_spec if col and str(col).lower() != "trade_date"]
    if not sort_spec_cols:
        raise KeyError("TopN 排序列为空：请在策略中提供 rank/score 等排序字段。")

    sort_cols = []
    sort_asc = []
    for col, asc in spec.sort_spec:
        if not col:
            continue
        if str(col).lower() == "trade_date":
            continue
        sort_cols.append(col)
        sort_asc.append(bool(asc))

    missing = [c for c in sort_cols if c not in stock_df.columns]
    if missing:
        raise KeyError(
            f"TopN 信号缺少排序列 {missing}，无法稳定分配滚动持仓。"
            "请在 merged_signals.csv / signal_df 保留排序字段。"
        )

    sort_cols_full = ["trade_date"] + sort_cols
    sort_asc_full = [True] + sort_asc
    if "stock_code" not in sort_cols_full:
        sort_cols_full.append("stock_code")
        sort_asc_full.append(True)
    stock_df = stock_df.sort_values(sort_cols_full, ascending=sort_asc_full, kind="mergesort").reset_index(drop=True)

    signals_by_date: Dict[pd.Timestamp, List[str]] = {
        d: g["stock_code"].astype(str).tolist()
        for d, g in stock_df.groupby("trade_date", sort=False)
    }

    # 候补信号（TopN 候选）用于递补：topn_candidate_factor>1 时尝试加载
    candidate_by_date: Dict[pd.Timestamp, List[str]] = {}
    candidate_factor = float(getattr(cfg.run, "topn_candidate_factor", 1.0) or 1.0)
    if candidate_factor > 1.0:
        cand_df = None
        if fast_pipeline:
            cand_df = getattr(store, "merged_signals_candidates_df", None)
        else:
            cand_path = os.path.join(str(cfg.paths.signal_data), "merged_signals_candidates.csv")
            if os.path.exists(cand_path):
                cand_df = pd.read_csv(cand_path)
        if cand_df is not None and len(cand_df) > 0:
            cand_df = cand_df.copy()
            cand_df["trade_date"] = pd.to_datetime(cand_df["trade_date"], errors="raise").dt.normalize()
            cand_df = cand_df.sort_values(sort_cols_full, ascending=sort_asc_full, kind="mergesort").reset_index(drop=True)
            candidate_by_date = {
                d: g["stock_code"].astype(str).tolist()
                for d, g in cand_df.groupby("trade_date", sort=False)
            }

    cal_start_ts = stock_df["trade_date"].min()
    cal_end_ts = stock_df["trade_date"].max()

    if trade_days is None:
        raise ValueError("trade_days 不能为空：请从 save_signal_data(return_data=True) 传入交易日历。")
    if isinstance(trade_days, pd.DataFrame):
        if "trade_date" in trade_days.columns:
            trade_days = trade_days["trade_date"].to_list()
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
    out_cols = ["trade_date", "stock_code", "open", "close", "high", "low", "direction", "volume"]
    dfs_rows: Dict[str, List[dict]] = {}
    keys: List[str] = []

    for j in range(1, num_j + 1):
        init_dates = trade_days[:j] if len(trade_days) >= j else trade_days
        for i in range(1, num_i + 1):
            key = f"df_{j}_{i}"
            keys.append(key)
            dfs_rows[key] = [
                {
                    "trade_date": d,
                    "stock_code": None,
                    "open": np.nan,
                    "close": np.nan,
                    "high": np.nan,
                    "low": np.nan,
                    "direction": None,
                }
                for d in init_dates
            ]

    def _load_price_df(code: str) -> pd.DataFrame:
        df_mem = store.stock_data_dict.get(code) if fast_pipeline else None
        if df_mem is not None:
            df = normalize_price_frame(df_mem, stock_code=code, source="memory")
        else:
            path = os.path.join(str(cfg.paths.stock_data), f"{code}_data.csv")
            if not os.path.exists(path):
                if not fast_pipeline:
                    raise FileNotFoundError(f"缺少 stock_data 文件：{path}")
                from .engine import backtest_one_stock

                result = backtest_one_stock(
                    code,
                    cfg.backtest.start_time,
                    cfg.backtest.end_time,
                    trade_func,
                    compute_metrics=False,
                    return_payload=True,
                    return_status=True,
                )
                if isinstance(result, dict) and result.get("_skip_reason"):
                    raise RuntimeError(
                        f"{code}: 回测失败，无法生成 stock_data：{result.get('_skip_reason')}"
                    )
                if not isinstance(result, dict) or result.get("price_df") is None:
                    raise RuntimeError(f"{code}: 回测未返回 price_df，无法生成 stock_data。")
                df = normalize_price_frame(result["price_df"], stock_code=code, source="backtest_one_stock")
                store.stock_data_dict[code] = df.copy()
            else:
                df_disk = pd.read_csv(path)
                df = normalize_price_frame(df_disk, stock_code=code, source="disk")
                if fast_pipeline:
                    store.stock_data_dict[code] = df.copy()

        return df

    cons = cfg.trade_constraints
    total = len(trade_days) * len(keys)
    skip_missing_price = 0
    skip_no_next_bar = 0
    skip_no_trade = 0
    skip_limit = 0
    with tqdm(total=total, desc="处理中") as pbar:
        for date in trade_days:
            date = pd.Timestamp(date).normalize()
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
                last_date = pd.Timestamp(rows[-1]["trade_date"]).normalize()
                if last_date != date:
                    pbar.update(1)
                    continue

                next_date = next_date_map.get(date)
                if next_date is None:
                    pbar.update(1)
                    continue

                last_row = rows[-1]
                stock_code_val = last_row.get("stock_code")
                row_is_empty = pd.isna(stock_code_val) or stock_code_val is None or str(stock_code_val).strip() == ""
                last_dir = str(last_row.get("direction") or "").strip().lower()
                allow_reentry = (not row_is_empty) and (last_dir == "sell")

                assigned = False
                if row_is_empty or allow_reentry:
                    while sig_idx < len(signals):
                        code = str(signals[sig_idx]).strip()
                        sig_idx += 1

                        try:
                            price_df = _load_price_df(code)
                        except Exception:
                            skip_missing_price += 1
                            continue

                        idx_list = price_df.index[price_df["trade_date"] == date].tolist()
                        if not idx_list:
                            skip_missing_price += 1
                            continue
                        idx = idx_list[0]
                        if idx >= len(price_df) - 1:
                            skip_no_next_bar += 1
                            continue

                        row_next = price_df.iloc[idx + 1]
                        prev_close = price_df.iloc[idx]["close"]
                        if cons.enable_no_trade_day and is_no_trade_day(
                            open_price=row_next.get("open"),
                            high_price=row_next.get("high"),
                            low_price=row_next.get("low"),
                            close_price=row_next.get("close"),
                            volume=row_next.get("volume") if "volume" in row_next else None,
                        ):
                            skip_no_trade += 1
                            continue
                        if cons.enable_limit and is_limit_locked(
                            open_price=row_next.get("open"),
                            high_price=row_next.get("high"),
                            low_price=row_next.get("low"),
                            close_price=row_next.get("close"),
                            prev_close=prev_close,
                            limit_up_pct=cons.limit_up_pct,
                            limit_down_pct=cons.limit_down_pct,
                            side="buy",
                            stock_code=code,
                        ):
                            skip_limit += 1
                            continue

                        try:
                            seg = extract_trade_segment(price_df, date, preprocessed=True)
                        except Exception:
                            skip_missing_price += 1
                            continue

                        seg_for_concat = seg
                        if len(seg_for_concat) >= 2:
                            last_seg_dir = seg_for_concat.iloc[-1]["direction"]
                            prev_seg_dir = seg_for_concat.iloc[-2]["direction"]
                            if (pd.isna(last_seg_dir) or str(last_seg_dir).strip() == "") and str(prev_seg_dir).strip().lower() == "sell":
                                seg_for_concat = seg_for_concat.iloc[:-1]

                        first_date = pd.Timestamp(seg_for_concat.iloc[0]["trade_date"]).normalize()
                        if first_date != date:
                            raise RuntimeError(
                                f"交易段落起点不匹配：signal_date={date} segment_first_date={first_date} stock_code={code}"
                            )

                        if row_is_empty:
                            row0 = seg_for_concat.iloc[0]
                            last_row["stock_code"] = row0["stock_code"]
                            last_row["open"] = row0["open"]
                            last_row["close"] = row0["close"]
                            last_row["high"] = row0["high"]
                            last_row["low"] = row0["low"]
                            last_row["direction"] = row0["direction"]
                            if "volume" in row0:
                                last_row["volume"] = row0["volume"]

                            if len(seg_for_concat) > 1:
                                rows.extend(seg_for_concat.iloc[1:][out_cols].to_dict("records"))
                        else:
                            rows.extend(seg_for_concat[out_cols].to_dict("records"))

                        assigned = True
                        break

                if not assigned:
                    rows.append({
                        "trade_date": next_date,
                        "stock_code": None,
                        "open": np.nan,
                        "close": np.nan,
                        "high": np.nan,
                        "low": np.nan,
                        "direction": None,
                        "volume": np.nan,
                    })

                pbar.update(1)

    out = {name: pd.DataFrame(rows, columns=out_cols) for name, rows in dfs_rows.items()}

    if fast_pipeline:
        store.return_date_dict.clear()
        store.return_date_dict.update({k: v.copy() for k, v in out.items()})
    else:
        if write_files:
            os.makedirs(cfg.paths.return_date, exist_ok=True)
            for name, df_out in out.items():
                df_out.to_csv(os.path.join(str(cfg.paths.return_date), f"{name}.csv"), index=False)
            print("滚动交易列表已保存")

    skipped_total = skip_missing_price + skip_no_next_bar + skip_no_trade + skip_limit
    if skipped_total > 0:
        print(
            f"滚动分配约束过滤：缺行情/异常 {skip_missing_price}，无next_bar {skip_no_next_bar}，"
            f"停牌/无量 {skip_no_trade}，涨跌停 {skip_limit}。"
        )

    return out
