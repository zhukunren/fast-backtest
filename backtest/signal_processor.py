"""
信号处理模块 - TopN信号提取
"""
from __future__ import annotations

import os
import math
from pathlib import Path
from typing import Optional, Tuple

import pandas as pd

from config import get_config
from core import (
    get_strategy_spec,
    resolve_trade_function,
    get_store,
    get_strategy_module,
    MemoryStore,
    normalize_signal_frame,
    normalize_price_frame,
    DIRECTION_BUY,
    SIGNAL_COL_DIRECTION,
    ExecutionContext,
    ensure_trade_date_normalized,
    assert_sorted_unique,
    assert_direction_values,
    get_run_logger,
)
from core.signal_schema import normalize_sort_spec, ensure_required_columns
from strategies.strategy_utils import apply_timing_filter, get_board_members, get_all_board_codes
from data import get_trade_calendar
from .trading_processor import extract_trade_segment
from .net_value_processor import add_position_and_returns_close_auto
from .constraints import is_limit_locked, is_no_trade_day


def get_trade_cal_tushare(start_date: str, end_date: str, exchange: str = "") -> list[pd.Timestamp]:
    """
    使用 Tushare 获取交易日历（仅保留开市日）。
    """
    cfg = get_config()
    exchange = exchange or cfg.tushare.exchange
    cal = get_trade_calendar(start_date, end_date, exchange=exchange)
    if cal is None or cal.empty:
        raise RuntimeError(
            f"Tushare trade_cal 返回空：exchange={exchange!r} start_date={start_date!r} end_date={end_date!r}"
        )

    days = pd.to_datetime(cal["cal_date"], errors="raise").dt.normalize()
    if days.isna().any():
        bad = cal.loc[days.isna()].head(5).to_dict(orient="records")
        raise ValueError(f"Tushare trade_cal cal_date 存在无法解析的日期（示例：{bad}）")
    out = sorted(days.tolist())
    if not out:
        raise RuntimeError(
            f"Tushare trade_cal 解析后交易日为空：exchange={exchange!r} start_date={start_date!r} end_date={end_date!r}"
        )
    return out


def read_and_concat_excels(
    folder_path: str | Path,
    *,
    allowed_stock_codes: set[str] | None = None,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    读取信号文件夹下所有信号文件，纵向合并。
    返回合并数据与读取报告。
    """

    def _read_csv_strict(path: str):
        return pd.read_csv(path, encoding="utf-8-sig"), "utf-8-sig"

    def _read_excel_strict(path: str):
        return pd.read_excel(path), "auto"

    all_dfs = []
    records = []

    folder_path = Path(folder_path)
    for filename in sorted(os.listdir(folder_path), key=str.casefold):
        lower = filename.lower()
        ext = os.path.splitext(lower)[1]

        if lower.startswith("~$"):
            records.append({"filename": filename, "status": "skipped", "reason": "excel_temp_file"})
            continue

        if lower in {"merged_signals.csv", "all_trade_dates.csv"}:
            records.append({"filename": filename, "status": "skipped", "reason": "generated_output"})
            continue
        if lower.endswith(".csv") and not lower.endswith("_signal.csv"):
            records.append({"filename": filename, "status": "skipped", "reason": "not_signal_csv"})
            continue
        if ext not in {".csv", ".xls", ".xlsx", ".xlsm"}:
            records.append({"filename": filename, "status": "skipped", "reason": "unsupported_ext"})
            continue

        filepath = os.path.join(str(folder_path), filename)
        if allowed_stock_codes is not None:
            base = os.path.splitext(filename)[0]
            if base.endswith("_signal"):
                base = base[: -len("_signal")]
            if base not in allowed_stock_codes:
                records.append({"filename": filename, "status": "skipped", "reason": "not_in_allowlist"})
                continue
        try:
            if ext == ".csv":
                df, used_engine = _read_csv_strict(filepath)
            else:
                df, used_engine = _read_excel_strict(filepath)
        except Exception as e:
            records.append({"filename": filename, "status": "failed", "reason": f"read_error: {e}"})
            continue

        if df is None or df.empty:
            records.append({"filename": filename, "status": "empty", "reason": "empty_dataframe", "engine": used_engine})
            continue

        try:
            df_norm = normalize_signal_frame(df)
        except Exception as e:
            records.append({
                "filename": filename,
                "status": "failed",
                "reason": f"invalid_signal_df: {e}",
                "engine": used_engine,
                "rows": int(df.shape[0]),
                "cols": int(df.shape[1]),
            })
            continue

        all_dfs.append(df_norm)
        records.append({
            "filename": filename,
            "status": "ok",
            "reason": "",
            "engine": used_engine,
            "rows": int(df_norm.shape[0]),
            "cols": int(df_norm.shape[1]),
        })

    combined_df = pd.concat(all_dfs, ignore_index=True) if all_dfs else pd.DataFrame()
    report_df = pd.DataFrame(records)
    return combined_df, report_df


def read_and_concat_dict(
    stock_df_dict: dict[str, pd.DataFrame],
    *,
    allowed_stock_codes: set[str] | None = None,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    从内存字典读取信号数据并合并。
    """
    all_dfs = []
    records = []

    keys = sorted(stock_df_dict.keys(), key=str)
    if allowed_stock_codes is not None:
        keys = [k for k in keys if k in allowed_stock_codes]

    for stock in keys:
        df = stock_df_dict.get(stock)

        if df is None:
            records.append({"stock": stock, "status": "failed", "reason": "df_is_none"})
            continue
        if not isinstance(df, pd.DataFrame):
            records.append({"stock": stock, "status": "failed", "reason": f"not_a_dataframe: {type(df)}"})
            continue
        if df.empty:
            records.append({"stock": stock, "status": "empty", "reason": "empty_dataframe"})
            continue

        try:
            df_norm = normalize_signal_frame(df)
        except Exception as e:
            records.append({
                "stock": stock,
                "status": "failed",
                "reason": f"invalid_signal_df: {e}",
                "rows": int(df.shape[0]),
                "cols": int(df.shape[1]),
            })
            continue

        all_dfs.append(df_norm)
        records.append({
            "stock": stock,
            "status": "ok",
            "reason": "",
            "rows": int(df_norm.shape[0]),
            "cols": int(df_norm.shape[1]),
        })

    combined_df = pd.concat(all_dfs, ignore_index=True) if all_dfs else pd.DataFrame()
    report_df = pd.DataFrame(records)
    return combined_df, report_df


def _precheck_tradable(df: pd.DataFrame, store: MemoryStore | None = None) -> pd.DataFrame:
    """
    对买入信号做可成交预检：
    - 次日开盘涨停则过滤（板块化限幅，与撮合层一致）
    - 无量/停牌（enable_no_trade_day）过滤
    - 缺少行情/next_bar 记警告但默认放行（避免误杀 TopN）
    仅过滤 buy，卖出留给状态机处理。
    """
    cfg = get_config()
    cons = cfg.trade_constraints
    if not (bool(getattr(cfg.run, "precheck_tradable_topn", False)) and cons):
        return df

    store = store or get_store()
    df = df.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"], errors="raise").dt.normalize()
    df = df.sort_values(["trade_date", "stock_code"], kind="mergesort").reset_index(drop=True)

    # 预先读取 next_open/prev_close 需要的价格：用 already normalized price frames in store if available
    price_cache = store.stock_data_dict if bool(cfg.run.fast_pipeline) else {}

    def _load_price(code: str) -> pd.DataFrame | None:
        if code in price_cache:
            return normalize_price_frame(price_cache[code], stock_code=code, source="memory")
        path = os.path.join(str(cfg.paths.stock_data), f"{code}_data.csv")
        if not os.path.exists(path):
            return None
        return normalize_price_frame(pd.read_csv(path), stock_code=code, source=path)

    filtered = []
    warn_missing_price = 0
    warn_no_next_bar = 0
    drop_no_trade = 0
    drop_limit = 0
    for code, g in df.groupby("stock_code", sort=False):
        price_df = _load_price(str(code).strip())
        if price_df is None or price_df.empty:
            warn_missing_price += len(g)
            filtered.append(g)
            continue
        price_df = price_df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        price_df["trade_date"] = pd.to_datetime(price_df["trade_date"], errors="raise").dt.normalize()
        price_df = price_df.drop_duplicates(subset=["trade_date"], keep="last")
        price_map = price_df.set_index("trade_date")

        keep_mask = []
        for row in g.itertuples():
            # 仅对买入信号进行过滤；若没有显式 buy_signal 列则按 direction 判断
            is_buy = True
            if hasattr(row, "buy_signal") or hasattr(row, "buy_signal_raw"):
                is_buy = bool(getattr(row, "buy_signal", False) or getattr(row, "buy_signal_raw", False))
            elif hasattr(row, "direction"):
                try:
                    is_buy = getattr(row, "direction") == DIRECTION_BUY or str(getattr(row, "direction")).lower() == "buy"
                except Exception:
                    is_buy = True

            if is_buy:
                t = pd.Timestamp(row.trade_date).normalize()
                if t not in price_map.index:
                    warn_missing_price += 1
                    keep_mask.append(True)
                    continue
                idx = price_map.index.get_loc(t)
                if idx == len(price_map.index) - 1:
                    warn_no_next_bar += 1
                    keep_mask.append(True)
                    continue
                next_open = price_map.iloc[idx + 1]["open"]
                prev_close = price_map.iloc[idx]["close"]
                high = price_map.iloc[idx]["high"]
                low = price_map.iloc[idx]["low"]
                vol = price_map.iloc[idx]["volume"] if "volume" in price_map.columns else None
                # 价格有效性校验
                try:
                    vals = [float(next_open), float(prev_close), float(high), float(low)]
                    if any(pd.isna(v) or not math.isfinite(v) for v in vals):
                        raise ValueError("nan_or_inf")
                except Exception:
                    warn_missing_price += 1
                    keep_mask.append(True)
                    continue
                # 无量/停牌过滤
                if cons.enable_no_trade_day and is_no_trade_day(
                    open_price=price_map.iloc[idx + 1]["open"],
                    high_price=price_map.iloc[idx + 1]["high"],
                    low_price=price_map.iloc[idx + 1]["low"],
                    close_price=price_map.iloc[idx + 1]["close"],
                    volume=vol,
                ):
                    drop_no_trade += 1
                    keep_mask.append(False)
                    continue
                # 涨停过滤
                if is_limit_locked(
                    open_price=price_map.iloc[idx + 1]["open"],
                    high_price=price_map.iloc[idx + 1]["high"],
                    low_price=price_map.iloc[idx + 1]["low"],
                    close_price=price_map.iloc[idx + 1]["close"],
                    prev_close=prev_close,
                    limit_up_pct=cons.limit_up_pct,
                    limit_down_pct=cons.limit_down_pct,
                    side="buy",
                    stock_code=code,
                ):
                    drop_limit += 1
                    keep_mask.append(False)
                    continue
            keep_mask.append(True)
        g = g.loc[keep_mask].reset_index(drop=True)
        filtered.append(g)

    out = pd.concat(filtered, ignore_index=True) if filtered else pd.DataFrame(columns=df.columns)
    if any(x > 0 for x in [warn_missing_price, warn_no_next_bar, drop_no_trade, drop_limit]):
        msg = (
            "预检结果："
            f"缺行情{warn_missing_price}，无next_bar{warn_no_next_bar}，"
            f"停牌/无量过滤{drop_no_trade}，涨停过滤{drop_limit}。"
            "（缺行情/无next_bar 已放行，仅记录告警）"
        )
        print(msg)
    return out


def extract_trade_merage_segment_fast(
    df: pd.DataFrame,
    *,
    trade_func=None,
    store: MemoryStore | None = None,
    execution_policy=None,
    ctx: ExecutionContext | None = None,
) -> None:
    """
    提取并保存所有交易段落（严格版）。
    """
    cfg = get_config()
    fast_pipeline = bool(cfg.run.fast_pipeline)
    store = store or get_store()
    output_dir = str(cfg.paths.signal_data)
    if not fast_pipeline:
        os.makedirs(output_dir, exist_ok=True)

    if df is None or df.empty:
        raise ValueError("extract_trade_merage_segment_fast: 输入 df 为空。")
    if not {"trade_date", "stock_code"}.issubset(df.columns):
        raise KeyError("extract_trade_merage_segment_fast: 输入 df 缺少 trade_date/stock_code 列。")

    trade_func = resolve_trade_function(trade_func)
    execution_policy = execution_policy or (ctx.execution_policy if ctx else None)

    temp = df.copy()
    temp["trade_date"] = pd.to_datetime(temp["trade_date"], errors="raise").dt.normalize()
    if temp["trade_date"].isna().any():
        bad = temp.loc[temp["trade_date"].isna(), ["trade_date", "stock_code"]].head(5).to_dict(orient="records")
        raise ValueError(f"输入 df.trade_date 存在 NaT（示例：{bad}）")

    temp["stock_code"] = temp["stock_code"].astype(str).str.strip()
    if (temp["stock_code"] == "").any():
        bad = temp.loc[temp["stock_code"] == "", ["trade_date", "stock_code"]].head(5).to_dict(orient="records")
        raise ValueError(f"输入 df.stock_code 存在空值（示例：{bad}）")

    temp = temp.sort_values(["trade_date", "stock_code"], kind="mergesort").reset_index(drop=True)

    def _load_price_df(code: str) -> pd.DataFrame:
        df_mem = store.stock_data_dict.get(code) if fast_pipeline else None
        if df_mem is not None:
            price_df = normalize_price_frame(df_mem, stock_code=code, source="memory")
        else:
            path = os.path.join(str(cfg.paths.stock_data), f"{code}_data.csv")
            if not os.path.exists(path):
                if not fast_pipeline:
                    raise FileNotFoundError(f"{code}: stock_data 文件不存在：{path}")
                from .engine import backtest_one_stock

                result = backtest_one_stock(
                    code,
                    cfg.backtest.start_time,
                    cfg.backtest.end_time,
                    trade_func,
                    compute_metrics=False,
                    return_payload=True,
                    return_status=True,
                    execution_policy=execution_policy,
                )
                if isinstance(result, dict) and result.get("_skip_reason"):
                    raise RuntimeError(
                        f"{code}: 回测失败，无法生成 stock_data：{result.get('_skip_reason')}"
                    )
                if not isinstance(result, dict) or result.get("price_df") is None:
                    raise RuntimeError(f"{code}: 回测未返回 price_df，无法生成 stock_data。")
                price_df = normalize_price_frame(result["price_df"], stock_code=code, source="backtest_one_stock")
                store.stock_data_dict[code] = price_df.copy()
            else:
                price_df = normalize_price_frame(pd.read_csv(path), stock_code=code, source=path)
                if fast_pipeline:
                    store.stock_data_dict[code] = price_df.copy()

        return price_df

    segments = []
    report_rows = []
    for row in temp.itertuples():
        code = str(row.stock_code).strip()
        date = pd.Timestamp(row.trade_date).normalize()

        try:
            price_df = _load_price_df(code)
            df_seg = extract_trade_segment(price_df, date, preprocessed=True)
            df_seg = add_position_and_returns_close_auto(df_seg, execution_policy=execution_policy)
        except Exception as e:
            report_rows.append({"trade_date": date, "stock_code": code, "status": "failed", "reason": str(e)})
            continue

        segments.append(df_seg)
        report_rows.append({"trade_date": date, "stock_code": code, "status": "ok", "reason": "", "segment_rows": int(len(df_seg))})

    base_cols = ["trade_date", "stock_code", "open", "close", "direction", "buy_price", "sell_price", "trade_return_pct"]
    all_trade_dates = pd.concat(segments, ignore_index=True) if segments else pd.DataFrame(columns=base_cols)
    if not all_trade_dates.empty:
        missing = [c for c in base_cols if c not in all_trade_dates.columns]
        if missing:
            raise KeyError(f"all_trade_dates 缺少列 {missing}（请检查 add_position_and_returns_close 输出）。")
        all_trade_dates = all_trade_dates[base_cols]

    report_df = pd.DataFrame(report_rows)

    if fast_pipeline:
        store.all_trade_dates_df = all_trade_dates.copy()
        store.all_trade_dates_report_df = report_df.copy()
    else:
        all_trade_path = os.path.join(output_dir, "all_trade_dates.csv")
        all_trade_dates.to_csv(all_trade_path, index=False, encoding="utf-8-sig")

        report_path = os.path.join(output_dir, "all_trade_dates_report.csv")
        report_df.to_csv(report_path, index=False, encoding="utf-8-sig")

    total = len(report_df)
    ok = int((report_df["status"] == "ok").sum()) if total else 0
    failed = total - ok
    report_loc = "内存(all_trade_dates_report_df)" if fast_pipeline else report_path
    print(f"交易段落提取：总数 {total}，成功 {ok}，失败 {failed}（详情：{report_loc}）")
    if fast_pipeline:
        print("交易信号已写入内存 all_trade_dates_df")
    else:
        print("交易信号已保存为 all_trade_dates.csv")

    if failed:
        bad = report_df[report_df["status"] == "failed"].head(5).to_dict(orient="records")
        raise RuntimeError(f"交易段落提取失败：failed={failed}/{total}（详情：{report_loc}）。示例：{bad}")


def save_signal_data(
    *,
    build_trade_segments: bool = False,
    return_data: bool = False,
    start_time: str | None = None,
    end_time: str | None = None,
    trade_func=None,
    allowed_stock_codes: set[str] | None = None,
    store: MemoryStore | None = None,
    execution_policy=None,
    ctx: ExecutionContext | None = None,
    logger=None,
) -> Tuple[Optional[pd.DataFrame], Optional[list[pd.Timestamp]]]:
    """
    合并信号并进行TopN排序
    """
    cfg = get_config()
    spec = get_strategy_spec()
    fast_pipeline = bool(cfg.run.fast_pipeline)
    store = store or get_store()
    execution_policy = execution_policy or (ctx.execution_policy if ctx else None)

    cal_start = str(start_time or cfg.tushare.trade_cal_start or cfg.backtest.start_time)
    cal_end = str(end_time or cfg.tushare.trade_cal_end or cfg.backtest.end_time)
    trade_days = get_trade_cal_tushare(cal_start, cal_end, exchange=cfg.tushare.exchange or "")
    print(f"Tushare 返回 {len(trade_days)} 个交易日")

    signal_dir = str(cfg.paths.signal_data)
    if fast_pipeline:
        if not store.signal_data_dict:
            raise RuntimeError("fast_pipeline=1 但 signal_data_dict 为空：请先运行批量回测生成信号。")
        df, read_report = read_and_concat_dict(store.signal_data_dict, allowed_stock_codes=allowed_stock_codes)
    else:
        df, read_report = read_and_concat_excels(signal_dir, allowed_stock_codes=allowed_stock_codes)

    report_path = os.path.join(signal_dir, "signal_input_report.csv")
    if fast_pipeline:
        store.signal_input_report_df = read_report.copy() if read_report is not None else None
    else:
        read_report.to_csv(report_path, index=False, encoding="utf-8-sig")
    report_loc = "内存(signal_input_report_df)" if fast_pipeline else report_path
    if read_report is not None and not read_report.empty and "status" in read_report.columns:
        summary = read_report["status"].value_counts(dropna=False).to_dict()
        print(f"信号文件读取：{summary}（详情：{report_loc}）")
    else:
        print(f"信号文件读取：无文件或无报告（{report_loc}）")

    if read_report is not None and not read_report.empty and "status" in read_report.columns:
        bad = read_report[read_report["status"].isin(["failed", "empty"])].copy()
        if not bad.empty:
            raise RuntimeError(
                f"信号文件读取失败/空表：{len(bad)} 个文件（详情：{report_loc}）。"
                f"示例：{bad.head(5).to_dict(orient='records')}"
            )
    
    if df is None or df.empty:
        raise RuntimeError("合并后的信号为空：请检查 signal_data/*_signal.csv 是否生成成功。")
    if not {"trade_date", "stock_code", SIGNAL_COL_DIRECTION}.issubset(df.columns):
        raise KeyError(f"合并后的信号缺少必要列（trade_date/stock_code/{SIGNAL_COL_DIRECTION}）。")

    df = ensure_trade_date_normalized(df, col="trade_date")
    df = df[df[SIGNAL_COL_DIRECTION] == DIRECTION_BUY]
    merged_cnt = len(df)
    buy_cnt = len(df[df[SIGNAL_COL_DIRECTION] == DIRECTION_BUY])
    trade_day_cnt = len(trade_days)
    msg = f"merged_signals rows={merged_cnt} buy_rows={buy_cnt} trade_days={trade_day_cnt}"
    if logger:
        logger.info(msg)
    else:
        print(msg)
    if not trade_days:
        raise RuntimeError("交易日历为空，无法生成 TopN。")
    print("平均每个交易日买入信号数量：", len(df[df[SIGNAL_COL_DIRECTION] == DIRECTION_BUY]) / len(trade_days))

    df = df.sort_values(["trade_date", "stock_code"], kind="mergesort").reset_index(drop=True)
    assert_sorted_unique(df, ["trade_date", "stock_code"], name="signal_df trade_date+stock_code")
    assert_direction_values(df, col=SIGNAL_COL_DIRECTION)

    df_temp = df[df["trade_date"].dt.normalize().isin(trade_days)]
    df_temp = df_temp[df_temp[SIGNAL_COL_DIRECTION] == DIRECTION_BUY]
    df_temp = df_temp.copy()

    # 预检：过滤次日涨停/无量停牌，减少 TopN 与撮合结果的偏差
    before_precheck = len(df_temp)
    df_temp = _precheck_tradable(df_temp, store=store)
    after_precheck = len(df_temp)
    if before_precheck != after_precheck:
        precheck_removed = before_precheck - after_precheck
        msg = f"precheck_filtered={precheck_removed} remaining={after_precheck}"
        if logger:
            logger.info(msg)
        else:
            print(f"信号预检：移除 {precheck_removed} 条不可成交买入信号，剩余 {after_precheck} 条。")

    # 指数择时过滤
    if spec.use_index_timing:
        if "time_ok" in df_temp.columns:
            timing_ok = df_temp["time_ok"].fillna(False).astype(bool)
        else:
            module = get_strategy_module()
            build_time_ok = getattr(module, "build_time_ok", None)
            if build_time_ok is None:
                raise AttributeError("策略模块缺少 build_time_ok，无法在汇总后应用择时过滤。")
            timing_ok = apply_timing_filter(
                df_temp,
                build_time_ok=build_time_ok,
                use_index_timing=True,
                apply_filter=True,
            )
        removed = len(df_temp) - int(timing_ok.sum())
        df_temp = df_temp.loc[timing_ok].copy()
        print(f"指数择时过滤：移除 {removed} 条 time_ok=False 的买入信号，剩余 {len(df_temp)} 条。")

    # 多板块择时 & 成分过滤（按日 OR：当日通过的板块，其成分股保留；未通过的板块成分剔除）
    board_keep_mask = pd.Series(False, index=df_temp.index)
    board_codes = list(spec.board_index_codes)
    if not board_codes and (spec.use_board_timing or spec.require_board_member):
        board_codes = list(get_all_board_codes())
    if board_codes:
        # 预先读取策略模块的构建函数（若需要）
        module = get_strategy_module()
        build_board_time_ok = getattr(module, "build_board_time_ok", None)

        for code in board_codes:
            # 成分过滤（可选）
            if spec.require_board_member:
                members = get_board_members(code)
                member_mask = df_temp["stock_code"].astype(str).str.upper().isin(members)
            else:
                member_mask = pd.Series(True, index=df_temp.index)

            # 择时过滤（可选）
            if spec.use_board_timing:
                if "board_time_ok" in df_temp.columns:
                    # 若上游已生成聚合列，则直接使用
                    time_mask = (
                        df_temp["board_time_ok"]
                        .fillna(False)
                        .infer_objects(copy=False)
                        .astype(bool)
                    )
                else:
                    if build_board_time_ok is None:
                        raise AttributeError("策略模块缺少 build_board_time_ok，无法在汇总后应用板块择时。")
                    board_df = build_board_time_ok(code)
                    board_series = pd.Series(
                        board_df.get("board_time_ok", board_df.get("time_ok")).astype(bool).to_numpy(),
                        index=board_df["trade_date"],
                    )
                    board_series = board_series[~board_series.index.duplicated(keep="last")]
                    time_mask = board_series.reindex(df_temp["trade_date"], fill_value=False).astype(bool)
                    # 对齐到 df_temp 索引，避免与 RangeIndex 对齐导致混合类型排序
                    time_mask.index = df_temp.index
            else:
                time_mask = pd.Series(True, index=df_temp.index)

            per_board_keep = member_mask & time_mask
            board_keep_mask = board_keep_mask | per_board_keep

        df_temp["board_time_ok"] = board_keep_mask  # 记录最终通过的标记
        if not board_keep_mask.all():
            removed = len(board_keep_mask) - int(board_keep_mask.sum())
            df_temp = df_temp.loc[board_keep_mask].copy()
            print(f"板块过滤：移除 {removed} 条不满足板块条件的买入信号，剩余 {len(df_temp)} 条。")

    sort_spec_list = normalize_sort_spec(spec.sort_spec, allow_empty=False)
    sort_spec_cols = [col for col, _asc in sort_spec_list]

    sort_cols = ["trade_date"]
    sort_asc = [True]
    for col, asc in sort_spec_list:
        if not col:
            continue
        if str(col).lower() == "trade_date":
            continue
        if col not in df_temp.columns:
            raise KeyError(f"TopN 排序列缺失：{col!r}（请在策略中计算并写入信号文件）。")

        if col not in {"stock_code", "direction"}:
            df_temp[col] = pd.to_numeric(df_temp[col], errors="raise")
            if df_temp[col].isna().any():
                bad_rows = df_temp.loc[df_temp[col].isna(), ["trade_date", "stock_code"]].head(5)
                raise ValueError(f"TopN 排序列 {col!r} 存在 NaN（示例：{bad_rows.to_dict(orient='records')}）。")

        sort_cols.append(col)
        sort_asc.append(bool(asc))

    if "stock_code" in df_temp.columns and "stock_code" not in sort_cols:
        # Use stock_code as the last stable tie-breaker.
        sort_cols.append("stock_code")
        sort_asc.append(True)
    elif "stock_code" not in df_temp.columns:
        raise KeyError("信号缺少 stock_code 列，无法做稳定排序。")

    df_sorted = df_temp.sort_values(sort_cols, ascending=sort_asc, kind="mergesort")
    if {"trade_date", "stock_code"}.issubset(df_sorted.columns):
        df_sorted = df_sorted.drop_duplicates(subset=["trade_date", "stock_code"], keep="first")

    candidate_factor = float(getattr(cfg.run, "topn_candidate_factor", 1.0) or 1.0)
    candidate_n = max(int(math.ceil(float(spec.top_n) * candidate_factor)), int(spec.top_n))

    df_candidates = (
        df_sorted
        .groupby("trade_date", sort=False)
        .head(candidate_n)
        .reset_index(drop=True)
    )

    if candidate_n > int(spec.top_n):
        df_top10_per_day = (
            df_candidates
            .groupby("trade_date", sort=False)
            .head(int(spec.top_n))
            .reset_index(drop=True)
        )
    else:
        df_top10_per_day = df_candidates.copy()

    daily_all = df_sorted.groupby("trade_date", sort=False).size().rename("signal_cnt")
    daily_candidate = df_candidates.groupby("trade_date", sort=False).size().rename("candidate_cnt")
    daily_top = df_top10_per_day.groupby("trade_date", sort=False).size().rename("top_cnt")
    daily_summary = (
        pd.concat([daily_all, daily_candidate, daily_top], axis=1)
        .fillna(0)
        .astype(int)
        .reset_index()
        .sort_values("trade_date", kind="mergesort")
    )
    summary_path = os.path.join(signal_dir, "signal_daily_summary.csv")
    if fast_pipeline:
        store.signal_daily_summary_df = daily_summary.copy()
    else:
        daily_summary.to_csv(summary_path, index=False, encoding="utf-8-sig")
    if not daily_summary.empty:
        summary_loc = "内存(signal_daily_summary_df)" if fast_pipeline else summary_path
        print(
            f"每日信号统计：天数 {len(daily_summary)}，"
            f"signal_cnt(min/mean/max)={daily_summary['signal_cnt'].min()}/"
            f"{daily_summary['signal_cnt'].mean():.2f}/"
            f"{daily_summary['signal_cnt'].max()}；"
            f"候补<= {candidate_n}；TopN<= {int(spec.top_n)}（详情：{summary_loc}）"
        )
        shortage = daily_summary[daily_summary["top_cnt"] < int(spec.top_n)]
        if not shortage.empty:
            print(
                f"[WARN] {len(shortage)} 天 TopN 不足：示例 {shortage.head(3).to_dict(orient='records')}"
            )
            # 若不足，尝试用候补补满
            if candidate_n > int(spec.top_n):
                need_map = shortage.set_index("trade_date")["top_cnt"].to_dict()
                filled = []
                for d, g in df_candidates.groupby("trade_date", sort=False):
                    need = int(spec.top_n) - int(need_map.get(d, int(spec.top_n)))
                    if need > 0:
                        extra = g.head(int(spec.top_n))
                        filled.append(extra)
                if filled:
                    df_top10_per_day = (
                        pd.concat([df_top10_per_day] + filled, ignore_index=True)
                        .sort_values(["trade_date"] + sort_cols[1:], ascending=[True] + sort_asc[1:], kind="mergesort")
                        .groupby("trade_date", sort=False)
                        .head(int(spec.top_n))
                        .reset_index(drop=True)
                    )

    output_path = os.path.join(signal_dir, "merged_signals.csv")
    candidate_output_path = os.path.join(signal_dir, "merged_signals_candidates.csv")
    if fast_pipeline:
        store.merged_signals_df = df_top10_per_day.copy()
        store.merged_signals_candidates_df = df_candidates.copy()
    else:
        df_top10_per_day.to_csv(output_path, index=False, encoding="utf-8-sig")
        if candidate_n > int(spec.top_n):
            df_candidates.to_csv(candidate_output_path, index=False, encoding="utf-8-sig")
        print(f"交易信号已保存为 {output_path}")

    if build_trade_segments:
        extract_trade_merage_segment_fast(
            df_top10_per_day,
            trade_func=trade_func,
            store=store,
            execution_policy=execution_policy,
            ctx=ctx,
        )

    if return_data:
        return df_top10_per_day, trade_days
    return None, None
