"""
Signal input readers and trade calendar helpers.
"""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

from core.dataframe_schema import normalize_signal_frame
from core.exceptions import DataValidationError
from core.schema import SIGNAL_NORMALIZED_ATTR
from data import get_trade_days_cached


def get_trade_days(
    start_date: str,
    end_date: str,
    exchange: str = "",
    *,
    cfg=None,
    calendar_cache=None,
) -> list[pd.Timestamp]:
    """
    获取交易日历（仅保留开市日，优先使用本地缓存/数据源）。
    """
    if cfg is None:
        raise DataValidationError("get_trade_days 需要显式传入 cfg。")
    exchange = exchange or cfg.tushare.exchange
    days = get_trade_days_cached(
        start_date,
        end_date,
        exchange=exchange,
        cfg=cfg,
        calendar_cache=calendar_cache,
    )
    if not days:
        raise DataValidationError(
            f"trade_cal 为空：exchange={exchange!r} start_date={start_date!r} end_date={end_date!r}"
        )
    return list(days)


def read_and_concat_signal_files(
    folder_path: str | Path,
    *,
    allowed_stock_codes: set[str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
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
        except Exception as exc:
            records.append({"filename": filename, "status": "failed", "reason": f"read_error: {exc}"})
            continue

        if df is None or df.empty:
            records.append(
                {
                    "filename": filename,
                    "status": "empty",
                    "reason": "empty_dataframe",
                    "engine": used_engine,
                }
            )
            continue

        try:
            df_norm = normalize_signal_frame(df)
        except Exception as exc:
            records.append(
                {
                    "filename": filename,
                    "status": "failed",
                    "reason": f"invalid_signal_df: {exc}",
                    "engine": used_engine,
                    "rows": int(df.shape[0]),
                    "cols": int(df.shape[1]),
                }
            )
            continue

        all_dfs.append(df_norm)
        records.append(
            {
                "filename": filename,
                "status": "ok",
                "reason": "",
                "engine": used_engine,
                "rows": int(df_norm.shape[0]),
                "cols": int(df_norm.shape[1]),
            }
        )

    combined_df = pd.concat(all_dfs, ignore_index=True) if all_dfs else pd.DataFrame()
    report_df = pd.DataFrame(records)
    return combined_df, report_df


def read_and_concat_signal_dict(
    stock_df_dict: dict[str, pd.DataFrame],
    *,
    allowed_stock_codes: set[str] | None = None,
    build_report: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    从内存字典读取信号数据并合并。
    """
    all_dfs = []
    records = [] if build_report else None

    keys = sorted(stock_df_dict.keys(), key=lambda key: str(key).casefold())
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
            except Exception as exc:
                if build_report:
                    records.append(
                        {
                            "stock": stock,
                            "status": "failed",
                            "reason": f"invalid_signal_df: {exc}",
                            "rows": int(df.shape[0]),
                            "cols": int(df.shape[1]),
                        }
                    )
                continue

        all_dfs.append(df_norm)
        if build_report:
            records.append(
                {
                    "stock": stock,
                    "status": "ok",
                    "reason": "",
                    "rows": int(df_norm.shape[0]),
                    "cols": int(df_norm.shape[1]),
                }
            )

    combined_df = pd.concat(all_dfs, ignore_index=True) if all_dfs else pd.DataFrame()
    report_df = pd.DataFrame(records) if build_report else pd.DataFrame()
    return combined_df, report_df


__all__ = [
    "get_trade_days",
    "read_and_concat_signal_dict",
    "read_and_concat_signal_files",
]
