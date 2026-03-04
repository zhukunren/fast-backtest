"""
信号处理模块 - TopN信号提取
"""
from __future__ import annotations

import os
import math
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
import pandas as pd

from config import get_config
from core import (
    get_strategy_spec,
    resolve_trade_function,
    get_strategy_module,
    MemoryStore,
    normalize_signal_frame,
    DIRECTION_BUY,
    SIGNAL_COL_DIRECTION,
    COL_TRADE_DATE,
    COL_STOCK_CODE,
    ExecutionContext,
    get_run_logger,
)
from core.global_store import require_store
from core.pipeline_io import is_fast_pipeline, should_write_outputs
from core.logging_utils import log_info, log_warn
from core.schema import SIGNAL_NORMALIZED_ATTR, SIGNAL_SORTED_DATE_CODE_ATTR
from core.signal_schema import normalize_sort_spec
from core.validators import normalize_direction_series
from core.normalizers import dedup_by_trade_date, dedup_by_date_code
from core.price_cache import PriceDataCache
from strategies.strategy_utils import apply_timing_filter, get_board_members, get_all_board_codes
from data import get_trade_days_cached
from .trading_processor import extract_trade_segment
from .net_value_processor import add_position_and_returns_close_auto
from .constraints import is_tradable

_BOARD_TIME_CACHE: dict[tuple[int, str], pd.Series] = {}


def _get_board_time_series_cached(build_board_time_ok, board_code: str) -> pd.Series:
    key = (id(build_board_time_ok), str(board_code))
    cached = _BOARD_TIME_CACHE.get(key)
    if cached is not None:
        return cached
    board_df = build_board_time_ok(board_code)
    if board_df is None or board_df.empty:
        raise ValueError(f"板块指数数据为空: {board_code}")
    if COL_TRADE_DATE not in board_df.columns:
        raise KeyError(f"板块指数缺少列 {COL_TRADE_DATE}: {board_code}")
    value_col = "board_time_ok" if "board_time_ok" in board_df.columns else "time_ok"
    if value_col not in board_df.columns:
        raise KeyError(f"板块指数缺少列 board_time_ok/time_ok: {board_code}")
    out = pd.Series(
        board_df[value_col].astype(bool).to_numpy(),
        index=pd.to_datetime(board_df[COL_TRADE_DATE], errors="raise").dt.normalize(),
    )
    out = out[~out.index.duplicated(keep="last")]
    _BOARD_TIME_CACHE[key] = out
    return out


def get_trade_days(start_date: str, end_date: str, exchange: str = "") -> list[pd.Timestamp]:
    """
    获取交易日历（仅保留开市日，优先使用本地缓存/数据源）。
    """
    cfg = get_config()
    exchange = exchange or cfg.tushare.exchange
    days = get_trade_days_cached(start_date, end_date, exchange=exchange)
    if not days:
        raise RuntimeError(
            f"trade_cal 为空：exchange={exchange!r} start_date={start_date!r} end_date={end_date!r}"
        )
    return list(days)


def read_and_concat_signal_files(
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


def read_and_concat_signal_dict(
    stock_df_dict: dict[str, pd.DataFrame],
    *,
    allowed_stock_codes: set[str] | None = None,
    build_report: bool = True,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    从内存字典读取信号数据并合并。
    """
    all_dfs = []
    records = [] if build_report else None

    keys = sorted(stock_df_dict.keys(), key=str)
    if allowed_stock_codes is not None:
        keys = [k for k in keys if k in allowed_stock_codes]

    for stock in keys:
        df = stock_df_dict.get(stock)

        if df is None:
            if build_report:
                records.append({"stock": stock, "status": "failed", "reason": "df_is_none"})
            continue
        if not isinstance(df, pd.DataFrame):
            if build_report:
                records.append({"stock": stock, "status": "failed", "reason": f"not_a_dataframe: {type(df)}"})
            continue
        if df.empty:
            if build_report:
                records.append({"stock": stock, "status": "empty", "reason": "empty_dataframe"})
            continue

        if bool(df.attrs.get(SIGNAL_NORMALIZED_ATTR, False)):
            df_norm = df
        else:
            try:
                df_norm = normalize_signal_frame(df)
            except Exception as e:
                if build_report:
                    records.append({
                        "stock": stock,
                        "status": "failed",
                        "reason": f"invalid_signal_df: {e}",
                        "rows": int(df.shape[0]),
                        "cols": int(df.shape[1]),
                    })
                continue

        all_dfs.append(df_norm)
        if build_report:
            records.append({
                "stock": stock,
                "status": "ok",
                "reason": "",
                "rows": int(df_norm.shape[0]),
                "cols": int(df_norm.shape[1]),
            })

    combined_df = pd.concat(all_dfs, ignore_index=True) if all_dfs else pd.DataFrame()
    report_df = pd.DataFrame(records) if build_report else pd.DataFrame()
    return combined_df, report_df




def _precheck_tradable(df: pd.DataFrame, store: MemoryStore) -> pd.DataFrame:
    """
    对买入信号做可成交预检：
    - 次日开盘涨停则过滤（板块化限幅，与撮合层一致）
    - 无量/停牌（enable_no_trade_day）过滤
    - 缺少行情/next_bar：默认过滤，可通过 config.trade_constraints.require_next_bar=0 放行
    仅过滤 buy，卖出留给状态机处理。
    """
    cfg = get_config()
    fast_pipeline = is_fast_pipeline(cfg)
    cons = cfg.trade_constraints
    if not (cfg.run.precheck_tradable_topn and cons):
        return df

    store = require_store(store, name="_precheck_tradable")
    df = df.copy()
    df = df.reset_index(drop=True)

    price_cache = PriceDataCache(
        cfg=cfg,
        store=store,
        use_store=fast_pipeline,
        allow_missing=True,
    )

    filtered = []
    warn_missing_price = 0
    drop_missing_price = 0
    drop_no_trade = 0
    drop_limit = 0
    for code, g in df.groupby("stock_code", sort=False):
        code = str(code).strip()
        price_df = price_cache.get(code, allow_missing=True)
        if price_df is None or price_df.empty:
            if cons.require_next_bar:
                drop_missing_price += len(g)
                continue
            warn_missing_price += len(g)
            filtered.append(g)
            continue
        price_df = dedup_by_trade_date(
            price_df,
            date_col=COL_TRADE_DATE,
            keep="last",
            presorted=True,
            assume_normalized=True,
        )
        price_dates = pd.Index(price_df[COL_TRADE_DATE])
        # 仅对 buy 行做逐行判断，减少 Python 开销
        if "buy_signal" in g.columns or "buy_signal_raw" in g.columns:
            buy_mask = pd.Series(False, index=g.index)
            if "buy_signal" in g.columns:
                buy_mask = buy_mask | g["buy_signal"].fillna(False).astype(bool)
            if "buy_signal_raw" in g.columns:
                buy_mask = buy_mask | g["buy_signal_raw"].fillna(False).astype(bool)
            is_buy = buy_mask.to_numpy(dtype=bool)
        elif "direction" in g.columns:
            dirs = normalize_direction_series(g["direction"])
            is_buy = dirs.eq(DIRECTION_BUY).to_numpy(dtype=bool)
        else:
            is_buy = np.ones(len(g), dtype=bool)

        trade_dates = g[COL_TRADE_DATE].to_numpy()
        idx_pos = price_dates.get_indexer(trade_dates)
        keep_mask = np.ones(len(g), dtype=bool)
        last_idx = len(price_df) - 1
        for i in range(len(g)):
            if not is_buy[i]:
                continue
            idx = int(idx_pos[i])
            if idx < 0:
                if cons.require_next_bar:
                    drop_missing_price += 1
                    keep_mask[i] = False
                else:
                    warn_missing_price += 1
                continue
            if idx >= last_idx:
                if cons.require_next_bar:
                    drop_missing_price += 1
                    keep_mask[i] = False
                else:
                    warn_missing_price += 1
                continue

            bar_today = price_df.iloc[idx]
            bar_next = price_df.iloc[idx + 1]
            ok, reason = is_tradable(
                bar_today=bar_today,
                bar_next=bar_next,
                cons=cons,
                side="buy",
                stock_code=code,
            )
            if not ok:
                if reason == "no_trade_day":
                    drop_no_trade += 1
                elif reason == "limit_locked":
                    drop_limit += 1
                else:
                    drop_missing_price += 1
                keep_mask[i] = False
                continue
            if reason == "missing_price":
                warn_missing_price += 1
        g = g.loc[keep_mask].reset_index(drop=True)
        filtered.append(g)

    out = pd.concat(filtered, ignore_index=True) if filtered else pd.DataFrame(columns=df.columns)
    if any(x > 0 for x in [warn_missing_price, drop_missing_price, drop_no_trade, drop_limit]):
        parts = []
        if warn_missing_price:
            parts.append(f"缺行情/缺next_bar 放行 {warn_missing_price}")
        if drop_missing_price:
            parts.append(f"缺行情/缺next_bar 过滤 {drop_missing_price}")
        if drop_no_trade:
            parts.append(f"停牌/无量过滤 {drop_no_trade}")
        if drop_limit:
            parts.append(f"涨停过滤 {drop_limit}")
        log_info("预检结果：" + "，".join(parts) + "。")
    return out


def build_all_trade_segments(
    df: pd.DataFrame,
    *,
    store: MemoryStore,
    trade_func=None,
    execution_policy=None,
    ctx: ExecutionContext | None = None,
) -> None:
    """
    提取并保存所有交易段落（严格版）。
    """
    cfg = get_config()
    fast_pipeline = is_fast_pipeline(cfg)
    write_outputs = should_write_outputs(cfg)
    allow_missing_stock_data = bool(cfg.run.allow_missing_stock_data)
    store = require_store(store, name="build_all_trade_segments")
    output_dir = str(cfg.paths.signal_data)
    if write_outputs:
        os.makedirs(output_dir, exist_ok=True)

    if df is None or df.empty:
        raise ValueError("build_all_trade_segments: 输入 df 为空。")
    if not {COL_TRADE_DATE, COL_STOCK_CODE}.issubset(df.columns):
        raise KeyError("build_all_trade_segments: 输入 df 缺少 trade_date/stock_code 列。")

    trade_func = resolve_trade_function(trade_func)
    execution_policy = execution_policy or (ctx.execution_policy if ctx else None)

    temp = df.copy()
    temp[COL_TRADE_DATE] = pd.to_datetime(temp[COL_TRADE_DATE], errors="raise").dt.normalize()
    if temp[COL_TRADE_DATE].isna().any():
        bad = temp.loc[temp[COL_TRADE_DATE].isna(), [COL_TRADE_DATE, COL_STOCK_CODE]].head(5).to_dict(orient="records")
        raise ValueError(f"输入 df.trade_date 存在 NaT（示例：{bad}）")

    temp[COL_STOCK_CODE] = temp[COL_STOCK_CODE].astype(str).str.strip()
    if (temp[COL_STOCK_CODE] == "").any():
        bad = temp.loc[temp[COL_STOCK_CODE] == "", [COL_TRADE_DATE, COL_STOCK_CODE]].head(5).to_dict(orient="records")
        raise ValueError(f"输入 df.stock_code 存在空值（示例：{bad}）")

    temp = temp.sort_values([COL_TRADE_DATE, COL_STOCK_CODE], kind="mergesort").reset_index(drop=True)

    price_cache = PriceDataCache(
        cfg=cfg,
        store=store,
        use_store=fast_pipeline,
        allow_missing=allow_missing_stock_data,
    )

    def _load_price_df(code: str) -> pd.DataFrame | None:
        return price_cache.get(code, allow_missing=allow_missing_stock_data)

    segments = []
    report_rows = []
    for row in temp.itertuples():
        code = str(row.stock_code).strip()
        date = pd.Timestamp(row.trade_date).normalize()

        try:
            price_df = _load_price_df(code)
            if price_df is None or price_df.empty:
                report_rows.append({
                    COL_TRADE_DATE: date,
                    COL_STOCK_CODE: code,
                    "status": "skipped",
                    "reason": "missing_stock_data",
                })
                continue
            df_seg = extract_trade_segment(price_df, date, preprocessed=True)
            df_seg = add_position_and_returns_close_auto(df_seg, execution_policy=execution_policy)
        except Exception as e:
            report_rows.append({COL_TRADE_DATE: date, COL_STOCK_CODE: code, "status": "failed", "reason": str(e)})
            continue

        segments.append(df_seg)
        report_rows.append({COL_TRADE_DATE: date, COL_STOCK_CODE: code, "status": "ok", "reason": "", "segment_rows": int(len(df_seg))})

    base_cols = [COL_TRADE_DATE, COL_STOCK_CODE, "open", "close", SIGNAL_COL_DIRECTION, "buy_price", "sell_price", "trade_return_pct"]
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
    elif write_outputs:
        all_trade_path = os.path.join(output_dir, "all_trade_dates.csv")
        all_trade_dates.to_csv(all_trade_path, index=False, encoding="utf-8-sig")

        report_path = os.path.join(output_dir, "all_trade_dates_report.csv")
        report_df.to_csv(report_path, index=False, encoding="utf-8-sig")



    total = len(report_df)
    ok = int((report_df["status"] == "ok").sum()) if total else 0
    failed = int((report_df["status"] == "failed").sum()) if total else 0
    skipped = int((report_df["status"] == "skipped").sum()) if total else 0
    report_loc = "内存(all_trade_dates_report_df)" if fast_pipeline else report_path
    log_info(f"交易段落提取：总数 {total}，成功 {ok}，失败 {failed}，跳过 {skipped}（详情：{report_loc}）")
    if fast_pipeline:
        log_info("交易信号已写入内存 all_trade_dates_df")
    else:
        log_info("交易信号已保存为 all_trade_dates.csv")

    if skipped > 0:
        log_warn(
            f"交易段落提取：跳过 {skipped} 条缺行情（allow_missing_stock_data=1）。"
        )

    if failed:
        bad = report_df[report_df["status"] == "failed"].head(5).to_dict(orient="records")
        raise RuntimeError(f"交易段落提取失败：failed={failed}/{total}（详情：{report_loc}）。示例：{bad}")


def save_signal_data(
    *,
    store: MemoryStore,
    build_trade_segments: bool = False,
    return_data: bool = False,
    start_time: str | None = None,
    end_time: str | None = None,
    trade_func=None,
    allowed_stock_codes: set[str] | None = None,
    execution_policy=None,
    ctx: ExecutionContext | None = None,
    logger=None,
) -> Tuple[Optional[pd.DataFrame], Optional[list[pd.Timestamp]]]:
    """
    合并信号并进行TopN排序
    """
    cfg = get_config()
    spec = get_strategy_spec()
    fast_pipeline = is_fast_pipeline(cfg)
    write_outputs = should_write_outputs(cfg)
    store = require_store(store, name="save_signal_data")
    execution_policy = execution_policy or (ctx.execution_policy if ctx else None)

    cal_start = str(start_time or cfg.tushare.trade_cal_start or cfg.backtest.start_time)
    cal_end = str(end_time or cfg.tushare.trade_cal_end or cfg.backtest.end_time)
    trade_days = get_trade_days(cal_start, cal_end, exchange=cfg.tushare.exchange or "")
    log_info(f"Tushare 返回 {len(trade_days)} 个交易日", logger)

    signal_dir = str(cfg.paths.signal_data)
    if fast_pipeline:
        if not store.signal_data_dict:
            raise RuntimeError("fast_pipeline=1 但 signal_data_dict 为空：请先运行批量回测生成信号。")
        df, read_report = read_and_concat_signal_dict(
            store.signal_data_dict,
            allowed_stock_codes=allowed_stock_codes,
            build_report=(not bool(cfg.run.quiet)),
        )
    else:
        df, read_report = read_and_concat_signal_files(signal_dir, allowed_stock_codes=allowed_stock_codes)

    report_path = os.path.join(signal_dir, "signal_input_report.csv")
    if fast_pipeline:
        store.signal_input_report_df = read_report.copy() if read_report is not None else None
    elif write_outputs:
        read_report.to_csv(report_path, index=False, encoding="utf-8-sig")
    report_loc = "内存(signal_input_report_df)" if fast_pipeline else report_path
    if read_report is not None and not read_report.empty and "status" in read_report.columns:
        summary = read_report["status"].value_counts(dropna=False).to_dict()
        log_info(f"信号文件读取：{summary}（详情：{report_loc}）", logger)
    else:
        log_info(f"信号文件读取：无文件或无报告（{report_loc}）", logger)

    if read_report is not None and not read_report.empty and "status" in read_report.columns:
        bad = read_report[read_report["status"].isin(["failed", "empty"])].copy()
        if not bad.empty:
            raise RuntimeError(
                f"信号文件读取失败/空表：{len(bad)} 个文件（详情：{report_loc}）。"
                f"示例：{bad.head(5).to_dict(orient='records')}"
            )
    
    if df is None or df.empty:
        raise RuntimeError("合并后的信号为空：请检查 signal_data/*_signal.csv 是否生成成功。")
    if not {COL_TRADE_DATE, COL_STOCK_CODE, SIGNAL_COL_DIRECTION}.issubset(df.columns):
        raise KeyError(f"合并后的信号缺少必要列（trade_date/stock_code/{SIGNAL_COL_DIRECTION}）。")

    # read_and_concat_signal_* 已逐文件做规范化，这里避免重复全量规范化。
    df = df[df[SIGNAL_COL_DIRECTION] == DIRECTION_BUY]
    merged_cnt = len(df)
    buy_cnt = len(df[df[SIGNAL_COL_DIRECTION] == DIRECTION_BUY])
    trade_day_cnt = len(trade_days)
    msg = f"merged_signals rows={merged_cnt} buy_rows={buy_cnt} trade_days={trade_day_cnt}"
    log_info(msg, logger)
    if not trade_days:
        raise RuntimeError("交易日历为空，无法生成 TopN。")
    log_info(
        "平均每个交易日买入信号数量："
        f"{len(df[df[SIGNAL_COL_DIRECTION] == DIRECTION_BUY]) / len(trade_days):.4f}",
        logger,
    )

    df = df.sort_values([COL_TRADE_DATE, COL_STOCK_CODE], kind="mergesort").reset_index(drop=True)

    df_temp = df[df[COL_TRADE_DATE].dt.normalize().isin(trade_days)]
    df_temp = df_temp[df_temp[SIGNAL_COL_DIRECTION] == DIRECTION_BUY]

    # 预检：过滤次日涨停/无量停牌，减少 TopN 与撮合结果的偏差
    before_precheck = len(df_temp)
    df_temp = _precheck_tradable(df_temp, store=store)
    after_precheck = len(df_temp)
    if before_precheck != after_precheck:
        precheck_removed = before_precheck - after_precheck
        msg = f"precheck_filtered={precheck_removed} remaining={after_precheck}"
        log_info(msg, logger)
        log_info(
            f"信号预检：移除 {precheck_removed} 条不可成交买入信号，剩余 {after_precheck} 条。",
            logger,
        )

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
        log_info(f"指数择时过滤：移除 {removed} 条 time_ok=False 的买入信号，剩余 {len(df_temp)} 条。", logger)

    # 多板块择时 & 成分过滤（按日 OR：当日通过的板块，其成分股保留；未通过的板块成分剔除）
    board_keep_mask = pd.Series(False, index=df_temp.index)
    board_codes = list(spec.board_index_codes)
    if not board_codes and (spec.use_board_timing or spec.require_board_member):
        board_codes = list(get_all_board_codes())
    if board_codes:
        # 预先读取策略模块的构建函数（若需要）
        module = get_strategy_module()
        build_board_time_ok = getattr(module, "build_board_time_ok", None)
        date_series = df_temp[COL_TRADE_DATE]

        # require_board_member=False 时，最终过滤只与“日期是否至少一个板块 time_ok=True”有关。
        # 先在日维度聚合可显著降低 395*行数 的布尔运算。
        if (not spec.require_board_member) and spec.use_board_timing:
            if "board_time_ok" in df_temp.columns:
                board_keep_mask = (
                    df_temp["board_time_ok"]
                    .fillna(False)
                    .infer_objects(copy=False)
                    .astype(bool)
                )
            else:
                if build_board_time_ok is None:
                    raise AttributeError("策略模块缺少 build_board_time_ok，无法在汇总后应用板块择时。")
                unique_days = pd.DatetimeIndex(date_series.drop_duplicates().sort_values())
                day_keep = pd.Series(False, index=unique_days)
                for code in board_codes:
                    board_series = _get_board_time_series_cached(build_board_time_ok, code)
                    day_keep |= board_series.reindex(unique_days, fill_value=False)
                    if bool(day_keep.all()):
                        break
                board_keep_mask = pd.Series(
                    day_keep.reindex(date_series, fill_value=False).to_numpy(dtype=bool),
                    index=df_temp.index,
                )
        else:
            if spec.require_board_member:
                stock_codes_upper = df_temp[COL_STOCK_CODE].astype(str).str.upper()
            true_mask = pd.Series(True, index=df_temp.index)

            for code in board_codes:
                # 成分过滤（可选）
                if spec.require_board_member:
                    members = get_board_members(code)
                    member_mask = stock_codes_upper.isin(members)
                else:
                    member_mask = true_mask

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
                        board_series = _get_board_time_series_cached(build_board_time_ok, code)
                        time_mask = board_series.reindex(date_series, fill_value=False).astype(bool)
                        # 对齐到 df_temp 索引，避免与 RangeIndex 对齐导致混合类型排序
                        time_mask.index = df_temp.index
                else:
                    time_mask = true_mask

                per_board_keep = member_mask & time_mask
                board_keep_mask = board_keep_mask | per_board_keep
                if bool(board_keep_mask.all()):
                    break

        df_temp["board_time_ok"] = board_keep_mask  # 记录最终通过的标记
        if not board_keep_mask.all():
            removed = len(board_keep_mask) - int(board_keep_mask.sum())
            df_temp = df_temp.loc[board_keep_mask].copy()
            log_info(f"板块过滤：移除 {removed} 条不满足板块条件的买入信号，剩余 {len(df_temp)} 条。", logger)

    sort_spec_list = normalize_sort_spec(spec.sort_spec, allow_empty=False)
    sort_spec_cols = [col for col, _asc in sort_spec_list]

    sort_cols = [COL_TRADE_DATE]
    sort_asc = [True]
    for col, asc in sort_spec_list:
        if not col:
            continue
        if str(col).lower() == COL_TRADE_DATE:
            continue
        if col not in df_temp.columns:
            raise KeyError(f"TopN 排序列缺失：{col!r}（请在策略中计算并写入信号文件）。")

        if col not in {"stock_code", "direction"}:
            df_temp[col] = pd.to_numeric(df_temp[col], errors="raise")
            if df_temp[col].isna().any():
                bad_rows = df_temp.loc[df_temp[col].isna(), [COL_TRADE_DATE, COL_STOCK_CODE]].head(5)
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
    if {COL_TRADE_DATE, COL_STOCK_CODE}.issubset(df_sorted.columns):
        df_sorted = dedup_by_date_code(
            df_sorted,
            date_col=COL_TRADE_DATE,
            code_col=COL_STOCK_CODE,
            keep="first",
            sort_cols=sort_cols,
            sort_asc=sort_asc,
            presorted=True,
            assume_normalized=True,
        )

    candidate_factor = float(cfg.run.topn_candidate_factor or 1.0)
    candidate_n = max(int(math.ceil(float(spec.top_n) * candidate_factor)), int(spec.top_n))

    df_candidates = (
        df_sorted
        .groupby(COL_TRADE_DATE, sort=False)
        .head(candidate_n)
        .reset_index(drop=True)
    )

    if candidate_n > int(spec.top_n):
        df_top10_per_day = (
            df_candidates
            .groupby(COL_TRADE_DATE, sort=False)
            .head(int(spec.top_n))
            .reset_index(drop=True)
        )
    else:
        df_top10_per_day = df_candidates

    daily_all = df_sorted.groupby(COL_TRADE_DATE, sort=False).size().rename("signal_cnt")
    daily_candidate = df_candidates.groupby(COL_TRADE_DATE, sort=False).size().rename("candidate_cnt")
    daily_top = df_top10_per_day.groupby(COL_TRADE_DATE, sort=False).size().rename("top_cnt")
    daily_summary = (
        pd.concat([daily_all, daily_candidate, daily_top], axis=1)
        .fillna(0)
        .astype(int)
        .reset_index()
        .sort_values(COL_TRADE_DATE, kind="mergesort")
    )
    summary_path = os.path.join(signal_dir, "signal_daily_summary.csv")
    if fast_pipeline:
        store.signal_daily_summary_df = daily_summary.copy()
    elif write_outputs:
        daily_summary.to_csv(summary_path, index=False, encoding="utf-8-sig")
    if not daily_summary.empty:
        summary_loc = "内存(signal_daily_summary_df)" if fast_pipeline else summary_path
        log_info(
            f"每日信号统计：天数 {len(daily_summary)}，"
            f"signal_cnt(min/mean/max)={daily_summary['signal_cnt'].min()}/"
            f"{daily_summary['signal_cnt'].mean():.2f}/"
            f"{daily_summary['signal_cnt'].max()}；"
            f"候补<= {candidate_n}；TopN<= {int(spec.top_n)}（详情：{summary_loc}）",
            logger,
        )
        shortage = daily_summary[daily_summary["top_cnt"] < int(spec.top_n)]
        if not shortage.empty:
            log_warn(
                f"{len(shortage)} 天 TopN 不足：示例 {shortage.head(3).to_dict(orient='records')}",
                logger,
            )
            # 若不足，候补仅在当日候选数超过 TopN 时才有意义
            if candidate_n > int(spec.top_n):
                filled = []
                for d, g in df_candidates.groupby(COL_TRADE_DATE, sort=False):
                    if len(g) <= int(spec.top_n):
                        continue
                    existing = set(
                        df_top10_per_day.loc[df_top10_per_day[COL_TRADE_DATE] == d, COL_STOCK_CODE]
                        .astype(str)
                        .tolist()
                    )
                    extra = g.loc[~g["stock_code"].astype(str).isin(existing)]
                    if extra.empty:
                        continue
                    need = int(spec.top_n) - int(
                        df_top10_per_day.loc[df_top10_per_day[COL_TRADE_DATE] == d].shape[0]
                    )
                    if need > 0:
                        filled.append(extra.head(need))
                if filled:
                    df_top10_per_day = (
                        pd.concat([df_top10_per_day] + filled, ignore_index=True)
                        .sort_values([COL_TRADE_DATE] + sort_cols[1:], ascending=[True] + sort_asc[1:], kind="mergesort")
                        .groupby(COL_TRADE_DATE, sort=False)
                        .head(int(spec.top_n))
                        .reset_index(drop=True)
                    )

    if not df_top10_per_day.empty:
        df_top10_per_day = dedup_by_date_code(
            df_top10_per_day,
            date_col=COL_TRADE_DATE,
            code_col=COL_STOCK_CODE,
            keep="first",
            sort_cols=sort_cols,
            sort_asc=sort_asc,
            presorted=True,
            assume_normalized=True,
        )
        df_top10_per_day.attrs[SIGNAL_NORMALIZED_ATTR] = True
        df_top10_per_day.attrs[SIGNAL_SORTED_DATE_CODE_ATTR] = True

    output_path = os.path.join(signal_dir, "merged_signals.csv")
    candidate_output_path = os.path.join(signal_dir, "merged_signals_candidates.csv")
    if fast_pipeline:
        store.merged_signals_df = df_top10_per_day.copy()
        store.merged_signals_candidates_df = df_candidates.copy()
    elif write_outputs:
        df_top10_per_day.to_csv(output_path, index=False, encoding="utf-8-sig")
        if candidate_n > int(spec.top_n):
            df_candidates.to_csv(candidate_output_path, index=False, encoding="utf-8-sig")
        log_info(f"交易信号已保存为 {output_path}", logger)

    if build_trade_segments:
        build_all_trade_segments(
            df_top10_per_day,
            trade_func=trade_func,
            store=store,
            execution_policy=execution_policy,
            ctx=ctx,
        )

    if return_data:
        return df_top10_per_day, trade_days
    return None, None
