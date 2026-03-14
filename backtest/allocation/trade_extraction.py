"""
Build trade segments from TopN merged signals.
"""
from __future__ import annotations

import os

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

from ..context import BacktestContext
from ..trade_calendar import normalize_trade_days
from .segment import build_trade_segment_frame, build_trade_windows_from_signals


def _empty_topn_trade_segments_df() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            COL_TRADE_DATE,
            COL_STOCK_CODE,
            "buy_date",
            "sell_date",
            "trade_return",
            "segment_rows",
        ]
    )


def _empty_topn_trade_segments_summary_df() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            "TopN后交易段交易笔数",
            "TopN后交易段收益率为正的交易笔数",
            "TopN后交易段收益率为负的交易笔数",
            "TopN后交易段收益率为0的交易笔数",
            "TopN后交易段平均每笔收益率",
            "TopN后交易段胜率",
        ]
    )


def _build_topn_trade_segment_row(
    trade_window: dict[str, object],
) -> dict[str, object]:
    return {
        COL_TRADE_DATE: pd.Timestamp(trade_window["signal_date"]).normalize(),
        COL_STOCK_CODE: str(trade_window[COL_STOCK_CODE]).strip(),
        "buy_date": pd.Timestamp(trade_window["entry_date"]).normalize(),
        "sell_date": pd.Timestamp(trade_window["exit_date"]).normalize(),
        "trade_return": float(trade_window["trade_return"]),
        "segment_rows": int(trade_window["segment_rows"]),
    }


def _build_topn_trade_segments_summary_df(trades_df: pd.DataFrame) -> pd.DataFrame:
    if trades_df is None or trades_df.empty or "trade_return" not in trades_df.columns:
        return _empty_topn_trade_segments_summary_df()

    returns = pd.to_numeric(trades_df["trade_return"], errors="coerce").fillna(0.0)
    eps = 1e-8
    trade_cnt = int(len(returns))
    pos_cnt = int((returns > eps).sum())
    neg_cnt = int((returns < -eps).sum())
    zero_cnt = int((returns.abs() <= eps).sum())
    avg_trade_return = float(returns.mean()) if trade_cnt > 0 else 0.0
    win_rate = float(pos_cnt / trade_cnt) if trade_cnt > 0 else 0.0

    return pd.DataFrame(
        [
            {
                "TopN后交易段交易笔数": trade_cnt,
                "TopN后交易段收益率为正的交易笔数": pos_cnt,
                "TopN后交易段收益率为负的交易笔数": neg_cnt,
                "TopN后交易段收益率为0的交易笔数": zero_cnt,
                "TopN后交易段平均每笔收益率": avg_trade_return,
                "TopN后交易段胜率": win_rate,
            }
        ]
    )


def build_all_trade_segments(
    df: pd.DataFrame,
    *,
    store: MemoryStore,
    trade_func=None,
    execution_policy=None,
    ctx: BacktestContext | None = None,
    cfg=None,
    trade_days: list[pd.Timestamp] | pd.DataFrame | None = None,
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

    execution_policy = execution_policy or getattr(ctx, "execution_policy", None)
    if execution_policy is None:
        raise DataValidationError("build_all_trade_segments 需要显式传入 execution_policy（或提供包含 execution_policy 的 ctx）。")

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
    temp = temp.drop_duplicates(subset=[COL_TRADE_DATE, COL_STOCK_CODE], keep="first").reset_index(drop=True)

    window_end: pd.Timestamp | None = None
    report_rows: list[dict[str, object]] = []
    if trade_days is not None:
        trade_days_idx = pd.DatetimeIndex(normalize_trade_days(trade_days, name="trade_days"))
        signal_days_idx = pd.DatetimeIndex(temp[COL_TRADE_DATE]).normalize()
        missing_signal_days = signal_days_idx.difference(trade_days_idx)
        if len(missing_signal_days) > 0:
            sample = [pd.Timestamp(d).strftime("%Y-%m-%d") for d in missing_signal_days[:5]]
            raise DataValidationError(f"signal_df 存在不在 trade_days 中的日期：{sample}")
        window_end = pd.Timestamp(trade_days_idx[-1]).normalize()
        buy_timing = str(getattr(execution_policy, "buy_timing", "")).strip().lower()
        if buy_timing == "next_open":
            last_mask = temp[COL_TRADE_DATE].eq(window_end)
            if bool(last_mask.any()):
                for row in temp.loc[last_mask, [COL_TRADE_DATE, COL_STOCK_CODE]].itertuples(index=False):
                    report_rows.append(
                        {
                            COL_TRADE_DATE: pd.Timestamp(row.trade_date).normalize(),
                            COL_STOCK_CODE: str(row.stock_code).strip(),
                            "status": "skipped",
                            "reason": "window_end_no_next_open",
                        }
                    )
                temp = temp.loc[~last_mask].reset_index(drop=True)

    price_cache = PriceDataCache(
        cfg=cfg,
        store=store,
        use_store=fast_pipeline,
        allow_missing=allow_missing_stock_data,
    )

    def _load_price_df(code: str) -> pd.DataFrame | None:
        return price_cache.get(code, allow_missing=allow_missing_stock_data)

    segments = []
    trade_rows: list[dict[str, object]] = []
    grouped = temp.groupby(COL_STOCK_CODE, sort=False)
    for stock_code, grp in sorted(grouped, key=lambda kv: str(kv[0]).casefold()):
        code = str(stock_code).strip()
        signal_dates = pd.to_datetime(grp[COL_TRADE_DATE], errors="raise").dt.normalize().tolist()
        try:
            price_df = _load_price_df(code)
            if price_df is None or price_df.empty:
                for date in signal_dates:
                    report_rows.append(
                        {
                            COL_TRADE_DATE: date,
                            COL_STOCK_CODE: code,
                            "status": "skipped",
                            "reason": "missing_stock_data",
                        }
                    )
                continue

            windows_df, missing_dates, no_next_bar_dates, suppressed_dates = build_trade_windows_from_signals(
                price_df,
                signal_dates,
                execution_policy=execution_policy,
                stock_code=code,
                preprocessed=True,
                window_end=window_end,
                cfg=cfg,
            )
        except Exception as exc:
            for date in signal_dates:
                report_rows.append({COL_TRADE_DATE: date, COL_STOCK_CODE: code, "status": "failed", "reason": str(exc)})
            continue

        for date in missing_dates:
            report_rows.append(
                {
                    COL_TRADE_DATE: pd.Timestamp(date).normalize(),
                    COL_STOCK_CODE: code,
                    "status": "failed",
                    "reason": f"{code}: 未找到 TopN 信号日期 {pd.Timestamp(date).date()}。",
                }
            )
        for date in no_next_bar_dates:
            report_rows.append(
                {
                    COL_TRADE_DATE: pd.Timestamp(date).normalize(),
                    COL_STOCK_CODE: code,
                    "status": "failed",
                    "reason": f"{code}: 买入信号位于样本最后一天，无法 next_open 成交。",
                }
            )
        for date in suppressed_dates:
            report_rows.append(
                {
                    COL_TRADE_DATE: pd.Timestamp(date).normalize(),
                    COL_STOCK_CODE: code,
                    "status": "skipped",
                    "reason": "overlap_existing_position",
                }
            )
        for row in windows_df.itertuples(index=False):
            trade_window = row._asdict()
            df_seg = build_trade_segment_frame(price_df, trade_window, preprocessed=True)
            trade_rows.append(_build_topn_trade_segment_row(trade_window))
            segments.append(df_seg)
            report_rows.append(
                {
                    COL_TRADE_DATE: pd.Timestamp(trade_window["signal_date"]).normalize(),
                    COL_STOCK_CODE: code,
                    "status": "ok",
                    "reason": "",
                    "segment_rows": int(trade_window["segment_rows"]),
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
            raise DataValidationError(f"all_trade_dates 缺少列 {missing}（请检查交易段拼接输出）。")
        all_trade_dates = all_trade_dates[base_cols]
        all_trade_dates[COL_TRADE_DATE] = pd.to_datetime(all_trade_dates[COL_TRADE_DATE], errors="raise").dt.normalize()
        all_trade_dates = all_trade_dates.sort_values([COL_TRADE_DATE, COL_STOCK_CODE], kind="mergesort").reset_index(drop=True)

    topn_trade_segments_df = pd.DataFrame(trade_rows) if trade_rows else _empty_topn_trade_segments_df()
    if not topn_trade_segments_df.empty:
        topn_trade_segments_df[COL_TRADE_DATE] = pd.to_datetime(topn_trade_segments_df[COL_TRADE_DATE], errors="raise").dt.normalize()
        topn_trade_segments_df["buy_date"] = pd.to_datetime(topn_trade_segments_df["buy_date"], errors="coerce").dt.normalize()
        topn_trade_segments_df["sell_date"] = pd.to_datetime(topn_trade_segments_df["sell_date"], errors="coerce").dt.normalize()
        topn_trade_segments_df["trade_return"] = pd.to_numeric(topn_trade_segments_df["trade_return"], errors="coerce").fillna(0.0)
        topn_trade_segments_df["segment_rows"] = pd.to_numeric(topn_trade_segments_df["segment_rows"], errors="coerce").fillna(0).astype(int)
        topn_trade_segments_df = topn_trade_segments_df.sort_values([COL_TRADE_DATE, COL_STOCK_CODE], kind="mergesort").reset_index(drop=True)
    topn_trade_segments_summary_df = _build_topn_trade_segments_summary_df(topn_trade_segments_df)

    report_df = pd.DataFrame(report_rows)
    if not report_df.empty and COL_TRADE_DATE in report_df.columns:
        report_df[COL_TRADE_DATE] = pd.to_datetime(report_df[COL_TRADE_DATE], errors="raise").dt.normalize()
        report_df = report_df.sort_values([COL_TRADE_DATE, COL_STOCK_CODE], kind="mergesort").reset_index(drop=True)
    store.signals.topn_trade_segments_df = topn_trade_segments_df.copy()
    store.signals.topn_trade_segments_summary_df = topn_trade_segments_summary_df.copy()

    report_path = os.path.join(output_dir, "all_trade_dates_report.csv")
    if fast_pipeline:
        store.signals.all_trade_dates_df = all_trade_dates.copy()
        store.signals.all_trade_dates_report_df = report_df.copy()
    elif write_outputs:
        all_trade_path = os.path.join(output_dir, "all_trade_dates.csv")
        topn_trade_path = os.path.join(output_dir, "topn_trade_segments.csv")
        topn_trade_summary_path = os.path.join(output_dir, "topn_trade_segments_summary.csv")
        all_trade_dates.to_csv(all_trade_path, index=False, encoding="utf-8-sig")
        report_df.to_csv(report_path, index=False, encoding="utf-8-sig")
        topn_trade_segments_df.to_csv(topn_trade_path, index=False, encoding="utf-8-sig")
        topn_trade_segments_summary_df.to_csv(topn_trade_summary_path, index=False, encoding="utf-8-sig")

    total = len(report_df)
    ok = int((report_df["status"] == "ok").sum()) if total else 0
    failed = int((report_df["status"] == "failed").sum()) if total else 0
    skipped = int((report_df["status"] == "skipped").sum()) if total else 0
    report_loc = "内存(all_trade_dates_report_df)" if fast_pipeline else report_path
    log_info(f"交易段落提取：总数 {total}，成功 {ok}，失败 {failed}，跳过 {skipped}（详情：{report_loc}）")
    if fast_pipeline:
        log_info("交易信号已写入内存 all_trade_dates_df")
        log_info("TopN后交易段汇总已写入内存 topn_trade_segments_df")
    else:
        log_info("交易信号已保存为 all_trade_dates.csv")
        log_info("TopN后交易段汇总已保存为 topn_trade_segments.csv")

    if skipped > 0:
        log_warn("交易段落提取：跳过 %d 条信号（缺行情、窗口末日或持仓内重复，详见报告）。" % skipped)

    if failed:
        bad = report_df[report_df["status"] == "failed"].head(5).to_dict(orient="records")
        raise TradeSegmentError(f"交易段落提取失败：failed={failed}/{total}（详情：{report_loc}）。示例：{bad}")


__all__ = ["build_all_trade_segments"]

