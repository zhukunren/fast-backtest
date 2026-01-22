"""
信号处理模块 - TopN信号提取
"""
from __future__ import annotations

import os
from collections import OrderedDict
from pathlib import Path
from typing import Optional, Tuple

import pandas as pd

from config import get_config
from core import get_strategy_spec, resolve_trade_function, get_store, MemoryStore, normalize_signal_frame
from data import get_trade_calendar, read_ohlcv_from_mysql, select_time
from .trading_processor import extract_trade_segment
from .net_value_processor import add_position_and_returns_close_auto


def _sanitize_exchange_key(raw: str) -> str:
    raw = (raw or "").strip()
    if not raw:
        return "ALL"
    out = []
    for ch in raw:
        if ch.isalnum() or ch in {"-", "_"}:
            out.append(ch)
        else:
            out.append("_")
    return "".join(out)


def _normalize_date_key(raw: str) -> str:
    raw = str(raw).strip()
    if not raw:
        return "unknown"
    try:
        ts = pd.to_datetime(raw, errors="raise")
    except Exception:
        return "".join(ch for ch in raw if ch.isalnum() or ch in {"-", "_"})
    return ts.strftime("%Y%m%d")


def _trade_cal_cache_path(cfg, exchange: str, start_date: str, end_date: str) -> Path:
    cache_root = Path(cfg.paths.data_root) / ".cache" / "trade_calendar"
    safe_exchange = _sanitize_exchange_key(exchange)
    start_key = _normalize_date_key(start_date)
    end_key = _normalize_date_key(end_date)
    filename = f"trade_cal_{safe_exchange}_{start_key}_{end_key}.csv"
    return cache_root / filename


def _read_trade_cal_cache(path: Path) -> Optional[list[pd.Timestamp]]:
    if not path.exists():
        return None
    try:
        cached = pd.read_csv(path, dtype=str)
    except Exception:
        return None
    if cached is None or cached.empty:
        return None
    if "trade_date" in cached.columns:
        col = "trade_date"
    elif "cal_date" in cached.columns:
        col = "cal_date"
    else:
        return None
    raw = cached[col].astype(str).str.strip()
    if raw.str.fullmatch(r"\d{8}").all():
        days = pd.to_datetime(raw, format="%Y%m%d", errors="coerce").dt.normalize()
    else:
        days = pd.to_datetime(raw, errors="coerce").dt.normalize()
    if days.isna().any():
        return None
    out = sorted(days.tolist())
    if out and all(d == pd.Timestamp("1970-01-01") for d in out):
        return None
    return out or None


def _write_trade_cal_cache(path: Path, days: list[pd.Timestamp]) -> None:
    try:
        os.makedirs(path.parent, exist_ok=True)
        payload = pd.DataFrame({"trade_date": [d.strftime("%Y%m%d") for d in days]})
        payload.to_csv(path, index=False, encoding="utf-8-sig")
    except Exception:
        return


def get_trade_cal_tushare(start_date: str, end_date: str, exchange: str = "") -> list[pd.Timestamp]:
    """
    使用 Tushare 获取交易日历（仅保留开市日）。
    """
    cfg = get_config()
    exchange = exchange or cfg.tushare.exchange
    cache_path = _trade_cal_cache_path(cfg, exchange, start_date, end_date)
    cached = _read_trade_cal_cache(cache_path)
    if cached:
        return cached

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
    _write_trade_cal_cache(cache_path, out)
    return out


def read_and_concat_excels(folder_path: str | Path) -> Tuple[pd.DataFrame, pd.DataFrame]:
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


def read_and_concat_dict(stock_df_dict: dict[str, pd.DataFrame]) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    从内存字典读取信号数据并合并。
    """
    all_dfs = []
    records = []

    for stock in sorted(stock_df_dict.keys(), key=str):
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


def extract_trade_merage_segment_fast(
    df: pd.DataFrame,
    *,
    trade_func=None,
    store: MemoryStore | None = None,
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

    cache_size = max(0, int(cfg.performance.price_cache_size))
    price_cache: "OrderedDict[str, pd.DataFrame]" = OrderedDict()

    def _normalize_price_df(code: str, price_df: pd.DataFrame, *, source: str) -> pd.DataFrame:
        price_df = price_df.copy()
        price_df.columns = price_df.columns.astype(str).str.lower()

        required_cols = {"trade_date", "stock_code", "open", "close", "high", "low", "direction"}
        missing = required_cols - set(price_df.columns)
        if missing:
            raise KeyError(f"{code}: stock_data 缺少列 {sorted(missing)}：{source}")

        price_df["trade_date"] = pd.to_datetime(price_df["trade_date"], errors="raise").dt.normalize()
        if price_df["trade_date"].isna().any():
            bad = price_df.loc[price_df["trade_date"].isna()].head(5).to_dict(orient="records")
            raise ValueError(f"{code}: stock_data trade_date 存在 NaT：{source} 示例：{bad}")

        for c in ("open", "close", "high", "low"):
            price_df[c] = pd.to_numeric(price_df[c], errors="raise")
            if price_df[c].isna().any():
                bad = price_df.loc[price_df[c].isna(), ["trade_date", "stock_code"]].head(5).to_dict(orient="records")
                raise ValueError(f"{code}: stock_data 列 {c} 存在 NaN（示例：{bad}）：{source}")

        price_df = price_df.sort_values("trade_date").reset_index(drop=True)
        if isinstance(price_df["direction"].dtype, pd.CategoricalDtype):
            price_df["direction"] = price_df["direction"].astype(object)
        price_df["direction"] = price_df["direction"].fillna("")
        price_df = price_df[["trade_date", "stock_code", "open", "close", "high", "low", "direction"]]
        if price_df.empty:
            raise ValueError(f"{code}: stock_data 为空：{source}")
        return price_df

    def _load_price_df(code: str) -> pd.DataFrame:
        if cache_size > 0 and code in price_cache:
            price_cache.move_to_end(code)
            return price_cache[code]

        df_mem = store.stock_data_dict.get(code) if fast_pipeline else None
        if df_mem is not None:
            price_df = _normalize_price_df(code, df_mem, source="memory")
        else:
            path = os.path.join(str(cfg.paths.stock_data), f"{code}_data.csv")
            if not os.path.exists(path):
                if not fast_pipeline:
                    raise FileNotFoundError(f"{code}: stock_data 文件不存在：{path}")

                start_ts = pd.to_datetime(cfg.backtest.start_time, format="%Y%m%d", errors="raise").normalize()
                end_ts = pd.to_datetime(cfg.backtest.end_time, format="%Y%m%d", errors="raise").normalize()
                lookback_days = max(0, int(cfg.backtest.lookback_days))
                start_with_buffer = (start_ts - pd.Timedelta(days=lookback_days)).strftime("%Y%m%d")
                df_mysql = read_ohlcv_from_mysql(code, "stock", start_date=start_with_buffer, end_date=end_ts.strftime("%Y%m%d"))
                df_mysql = trade_func(df_mysql)
                df_mysql = select_time(df_mysql, start_ts.strftime("%Y%m%d"), end_ts.strftime("%Y%m%d"))
                price_df = _normalize_price_df(code, df_mysql, source="mysql")
                store.stock_data_dict[code] = price_df.copy()
            else:
                price_df = _normalize_price_df(code, pd.read_csv(path), source=path)
                if fast_pipeline:
                    store.stock_data_dict[code] = price_df.copy()

        if cache_size > 0:
            price_cache[code] = price_df
            price_cache.move_to_end(code)
            while len(price_cache) > cache_size:
                price_cache.popitem(last=False)

        return price_df

    segments = []
    report_rows = []
    for row in temp.itertuples():
        code = str(row.stock_code).strip()
        date = pd.Timestamp(row.trade_date).normalize()

        try:
            price_df = _load_price_df(code)
            df_seg = extract_trade_segment(price_df, date, preprocessed=True)
            df_seg = add_position_and_returns_close_auto(df_seg)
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
    store: MemoryStore | None = None,
) -> Tuple[Optional[pd.DataFrame], Optional[list[pd.Timestamp]]]:
    """
    合并信号并进行TopN排序
    """
    cfg = get_config()
    spec = get_strategy_spec()
    fast_pipeline = bool(cfg.run.fast_pipeline)
    store = store or get_store()

    cal_start = str(start_time or cfg.tushare.trade_cal_start or cfg.backtest.start_time)
    cal_end = str(end_time or cfg.tushare.trade_cal_end or cfg.backtest.end_time)
    trade_days = get_trade_cal_tushare(cal_start, cal_end, exchange=cfg.tushare.exchange or "")
    print(f"Tushare 返回 {len(trade_days)} 个交易日")

    signal_dir = str(cfg.paths.signal_data)
    if fast_pipeline and (not store.signal_data_dict) and os.path.isdir(signal_dir):
        for filename in sorted(os.listdir(signal_dir), key=str.casefold):
            lower = filename.lower()
            if not lower.endswith("_signal.csv"):
                continue
            stock_code = filename[: -len("_signal.csv")]
            path = os.path.join(signal_dir, filename)
            try:
                df_one = pd.read_csv(path, encoding="utf-8-sig")
            except Exception:
                continue
            if df_one is None or df_one.empty:
                continue
            try:
                df_one = normalize_signal_frame(df_one)
            except Exception:
                continue
            store.signal_data_dict[stock_code] = df_one

    if fast_pipeline:
        df, read_report = read_and_concat_dict(store.signal_data_dict)
    else:
        df, read_report = read_and_concat_excels(signal_dir)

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
    if not {"trade_date", "stock_code", "direction"}.issubset(df.columns):
        raise KeyError("合并后的信号缺少必要列（trade_date/stock_code/direction）。")

    df = df[df["direction"] == "buy"]
    print(f"合并后的 DataFrame 共有 {len(df)} 行，{len(df.columns)} 列")
    print(f"买入信号数量：{len(df[df['direction'] == 'buy'])}")
    print("交易日", len(trade_days))
    if not trade_days:
        raise RuntimeError("交易日历为空，无法生成 TopN。")
    print("平均每个交易日买入信号数量：", len(df[df["direction"] == "buy"]) / len(trade_days))

    df["trade_date"] = pd.to_datetime(df["trade_date"], errors="raise").dt.normalize()
    if df["trade_date"].isna().any():
        bad = df.loc[df["trade_date"].isna(), ["trade_date", "stock_code"]].head(5).to_dict(orient="records")
        raise ValueError(f"合并信号 trade_date 存在 NaT（示例：{bad}）")

    df_temp = df[df["trade_date"].dt.normalize().isin(trade_days)]
    df_temp = df_temp[df_temp["direction"] == "buy"]
    sel_start = str(start_time or cfg.backtest.start_time)
    sel_end = str(end_time or cfg.backtest.end_time)
    df_temp = select_time(df_temp, start_time=sel_start, end_time=sel_end)
    df_temp = df_temp.copy()

    sort_cols = ["trade_date"]
    sort_asc = [True]
    for col, asc in spec.sort_spec:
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

    if spec.append_stock_code_tiebreaker and "stock_code" in df_temp.columns and "stock_code" not in sort_cols:
        sort_cols.append("stock_code")
        sort_asc.append(True)
    elif spec.append_stock_code_tiebreaker and "stock_code" not in df_temp.columns:
        raise KeyError("append_stock_code_tiebreaker=1 但信号缺少 stock_code 列。")

    df_sorted = df_temp.sort_values(sort_cols, ascending=sort_asc, kind="mergesort")
    if {"trade_date", "stock_code"}.issubset(df_sorted.columns):
        df_sorted = df_sorted.drop_duplicates(subset=["trade_date", "stock_code"], keep="first")

    df_top10_per_day = (
        df_sorted
        .groupby("trade_date", sort=False)
        .head(int(spec.top_n))
        .reset_index(drop=True)
    )

    daily_all = df_sorted.groupby("trade_date", sort=False).size().rename("signal_cnt")
    daily_top = df_top10_per_day.groupby("trade_date", sort=False).size().rename("top10_cnt")
    daily_summary = (
        pd.concat([daily_all, daily_top], axis=1)
        .fillna(0)
        .astype(int)
        .reset_index()
        .sort_values("trade_date")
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
            f"TopN<= {int(spec.top_n)}（详情：{summary_loc}）"
        )

    output_path = os.path.join(signal_dir, "merged_signals.csv")
    if fast_pipeline:
        store.merged_signals_df = df_top10_per_day.copy()
    else:
        df_top10_per_day.to_csv(output_path, index=False, encoding="utf-8-sig")
        print(f"交易信号已保存为 {output_path}")

    if build_trade_segments:
        extract_trade_merage_segment_fast(df_top10_per_day, trade_func=trade_func, store=store)

    if return_data:
        return df_top10_per_day, trade_days
    return None, None
