"""
Build trade segments from TopN merged signals.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from core.constants import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    SIGNAL_COL_DIRECTION,
)
from core.exceptions import DataValidationError, TradeSegmentError
from core.global_store import MemoryStore, require_store
from core.logging_utils import log_info, log_warn
from core.pipeline_io import is_fast_pipeline, should_write_outputs
from core.price_cache import PriceDataCache
from core.strategy_spec import resolve_trade_function

from ..context import BacktestContext
from ..netvalue.positions import add_position_and_returns_close_auto
from .segment import extract_trade_segment


def build_all_trade_segments(
    df: pd.DataFrame,
    *,
    store: MemoryStore,
    trade_func=None,
    execution_policy=None,
    ctx: BacktestContext | None = None,
    cfg=None,
) -> None:
    """
    提取并保存所有交易段落（严格版）。
    """
    cfg = cfg or getattr(ctx, "cfg", None)
    if cfg is None:
        raise DataValidationError("build_all_trade_segments 需要显式传入 cfg（或提供包含 cfg 的 ctx）。")
    fast_pipeline = is_fast_pipeline(cfg)
    write_outputs = should_write_outputs(cfg)
    allow_missing_stock_data = bool(cfg.run.allow_missing_stock_data)
    store = require_store(store, name="build_all_trade_segments")
    output_dir = str(cfg.paths.signal_data)
    if write_outputs:
        os.makedirs(output_dir, exist_ok=True)

    if df is None or df.empty:
        raise DataValidationError("build_all_trade_segments: 输入 df 为空。")
    if not {COL_TRADE_DATE, COL_STOCK_CODE}.issubset(df.columns):
        raise DataValidationError("build_all_trade_segments: 输入 df 缺少 trade_date/stock_code 列。")

    trade_func = resolve_trade_function(trade_func)
    execution_policy = execution_policy or getattr(ctx, "execution_policy", None)

    temp = df.copy()
    temp[COL_TRADE_DATE] = pd.to_datetime(temp[COL_TRADE_DATE], errors="raise").dt.normalize()
    if temp[COL_TRADE_DATE].isna().any():
        bad = (
            temp.loc[temp[COL_TRADE_DATE].isna(), [COL_TRADE_DATE, COL_STOCK_CODE]]
            .head(5)
            .to_dict(orient="records")
        )
        raise DataValidationError(f"输入 df.trade_date 存在 NaT（示例：{bad}）")

    temp[COL_STOCK_CODE] = temp[COL_STOCK_CODE].astype(str).str.strip()
    if (temp[COL_STOCK_CODE] == "").any():
        bad = (
            temp.loc[temp[COL_STOCK_CODE] == "", [COL_TRADE_DATE, COL_STOCK_CODE]]
            .head(5)
            .to_dict(orient="records")
        )
        raise DataValidationError(f"输入 df.stock_code 存在空值（示例：{bad}）")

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
    seg_codes = temp[COL_STOCK_CODE].to_numpy()
    seg_dates = temp[COL_TRADE_DATE].to_numpy()
    for row_idx in range(len(temp)):
        code = str(seg_codes[row_idx]).strip()
        date = pd.Timestamp(seg_dates[row_idx]).normalize()

        try:
            price_df = _load_price_df(code)
            if price_df is None or price_df.empty:
                report_rows.append(
                    {
                        COL_TRADE_DATE: date,
                        COL_STOCK_CODE: code,
                        "status": "skipped",
                        "reason": "missing_stock_data",
                    }
                )
                continue
            df_seg = extract_trade_segment(price_df, date, preprocessed=True)
            df_seg = add_position_and_returns_close_auto(
                df_seg,
                execution_policy=execution_policy,
                cfg=cfg,
            )
        except Exception as exc:
            report_rows.append({COL_TRADE_DATE: date, COL_STOCK_CODE: code, "status": "failed", "reason": str(exc)})
            continue

        segments.append(df_seg)
        report_rows.append(
            {
                COL_TRADE_DATE: date,
                COL_STOCK_CODE: code,
                "status": "ok",
                "reason": "",
                "segment_rows": int(len(df_seg)),
            }
        )

    base_cols = [
        COL_TRADE_DATE,
        COL_STOCK_CODE,
        "open",
        "close",
        SIGNAL_COL_DIRECTION,
        "buy_price",
        "sell_price",
        "trade_return",
    ]
    all_trade_dates = pd.concat(segments, ignore_index=True) if segments else pd.DataFrame(columns=base_cols)
    if not all_trade_dates.empty:
        missing = [c for c in base_cols if c not in all_trade_dates.columns]
        if missing:
            raise DataValidationError(f"all_trade_dates 缺少列 {missing}（请检查 add_position_and_returns_close 输出）。")
        all_trade_dates = all_trade_dates[base_cols]

    report_df = pd.DataFrame(report_rows)

    report_path = os.path.join(output_dir, "all_trade_dates_report.csv")
    if fast_pipeline:
        store.signals.all_trade_dates_df = all_trade_dates.copy()
        store.signals.all_trade_dates_report_df = report_df.copy()
    elif write_outputs:
        all_trade_path = os.path.join(output_dir, "all_trade_dates.csv")
        all_trade_dates.to_csv(all_trade_path, index=False, encoding="utf-8-sig")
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
        log_warn("交易段落提取：跳过 %d 条缺行情（allow_missing_stock_data=1）。" % skipped)

    if failed:
        bad = report_df[report_df["status"] == "failed"].head(5).to_dict(orient="records")
        raise TradeSegmentError(f"交易段落提取失败：failed={failed}/{total}（详情：{report_loc}）。示例：{bad}")


__all__ = ["build_all_trade_segments"]

