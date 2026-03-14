"""
Lightweight TopN signal trade-segment evaluation.
"""
from __future__ import annotations

import os

import pandas as pd

from core.constants import COL_STOCK_CODE, COL_TRADE_DATE
from core.exceptions import DataValidationError
from core.global_store import MemoryStore, require_store
from core.logging_utils import log_info, log_warn
from core.pipeline_io import is_fast_pipeline, should_write_outputs
from core.price_cache import PriceDataCache

from ..allocation.segment import build_trade_windows_from_signals
from ..topn_trade_segments import (
    build_topn_trade_segments_summary_df,
    empty_topn_trade_segments_df,
    empty_topn_trade_segments_summary_df,
    finalize_topn_trade_segments_df,
    normalize_topn_signal_df,
)
from ..trade_calendar import normalize_trade_days_index
_DETAIL_COLS = empty_topn_trade_segments_df().columns.tolist()


def _store_outputs(
    *,
    details_df: pd.DataFrame,
    summary_df: pd.DataFrame,
    store: MemoryStore,
    cfg,
) -> None:
    fast_pipeline = is_fast_pipeline(cfg)
    write_outputs = should_write_outputs(cfg)
    store.signals.topn_trade_segments_df = details_df
    store.signals.topn_trade_segments_summary_df = summary_df

    if not write_outputs:
        return
    output_dir = str(cfg.paths.signal_data)
    os.makedirs(output_dir, exist_ok=True)
    details_df.to_csv(os.path.join(output_dir, "topn_trade_segments.csv"), index=False, encoding="utf-8-sig")
    summary_df.to_csv(os.path.join(output_dir, "topn_trade_segments_summary.csv"), index=False, encoding="utf-8-sig")
    if fast_pipeline:
        return


def evaluate_topn_signal_trade_segments(
    signal_df: pd.DataFrame,
    *,
    store: MemoryStore,
    execution_policy=None,
    cfg=None,
    logger=None,
    trade_days: pd.DatetimeIndex | list[pd.Timestamp] | pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    if cfg is None:
        raise DataValidationError("evaluate_topn_signal_trade_segments 需要显式传入 cfg。")
    if execution_policy is None:
        raise DataValidationError("evaluate_topn_signal_trade_segments 需要显式传入 execution_policy。")
    store = require_store(store, name="evaluate_topn_signal_trade_segments")

    topn_df = normalize_topn_signal_df(signal_df, drop_empty_codes=True)
    if topn_df.empty:
        details_df = empty_topn_trade_segments_df()
        summary_df = empty_topn_trade_segments_summary_df()
        _store_outputs(details_df=details_df, summary_df=summary_df, store=store, cfg=cfg)
        return details_df, summary_df

    total = int(len(topn_df))
    eval_df = topn_df
    window_end: pd.Timestamp | None = None
    skipped = 0
    if trade_days is not None:
        trade_days_idx = normalize_trade_days_index(trade_days, name="trade_days")
        signal_days_idx = pd.DatetimeIndex(eval_df[COL_TRADE_DATE]).normalize()
        missing_signal_days = signal_days_idx.difference(trade_days_idx)
        if len(missing_signal_days) > 0:
            sample = [pd.Timestamp(d).strftime("%Y-%m-%d") for d in missing_signal_days[:5]]
            raise DataValidationError(f"signal_df 存在不在 trade_days 中的日期：{sample}")
        window_end = pd.Timestamp(trade_days_idx[-1]).normalize()
        buy_timing = str(getattr(execution_policy, "buy_timing", "")).strip().lower()
        if buy_timing == "next_open":
            last_mask = eval_df[COL_TRADE_DATE].eq(window_end)
            skipped += int(last_mask.sum())
            if skipped:
                eval_df = eval_df.loc[~last_mask].reset_index(drop=True)

    allow_missing_stock_data = bool(getattr(cfg.run, "allow_missing_stock_data", False))
    price_cache = PriceDataCache(
        cfg=cfg,
        store=store,
        use_store=is_fast_pipeline(cfg),
        allow_missing=allow_missing_stock_data,
    )

    rows: list[dict[str, object]] = []
    failures: list[dict[str, object]] = []
    suppressed = 0
    grouped = eval_df.groupby(COL_STOCK_CODE, sort=False)
    for stock_code, grp in sorted(grouped, key=lambda kv: str(kv[0]).casefold()):
        code = str(stock_code).strip()
        if not code:
            continue
        price_df = price_cache.get(code, allow_missing=allow_missing_stock_data)
        if price_df is None or price_df.empty:
            skipped += int(len(grp))
            continue

        signal_dates = pd.to_datetime(grp[COL_TRADE_DATE], errors="raise").dt.normalize().tolist()
        try:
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
            for signal_date in signal_dates:
                failures.append(
                    {
                        COL_TRADE_DATE: pd.Timestamp(signal_date).normalize(),
                        COL_STOCK_CODE: code,
                        "reason": str(exc),
                    }
                )
            continue

        suppressed += int(len(suppressed_dates))
        for signal_date in missing_dates:
            failures.append(
                {
                    COL_TRADE_DATE: pd.Timestamp(signal_date).normalize(),
                    COL_STOCK_CODE: code,
                    "reason": f"{code}: 未找到 TopN 信号日期 {pd.Timestamp(signal_date).date()}。",
                }
            )
        for signal_date in no_next_bar_dates:
            failures.append(
                {
                    COL_TRADE_DATE: pd.Timestamp(signal_date).normalize(),
                    COL_STOCK_CODE: code,
                    "reason": f"{code}: 买入信号位于样本最后一天，无法 next_open 成交。",
                }
            )
        for row in windows_df.itertuples(index=False):
            rows.append(
                {
                    COL_TRADE_DATE: pd.Timestamp(getattr(row, "signal_date")).normalize(),
                    COL_STOCK_CODE: str(getattr(row, COL_STOCK_CODE)).strip(),
                    "buy_date": pd.Timestamp(getattr(row, "entry_date")).normalize(),
                    "sell_date": pd.Timestamp(getattr(row, "exit_date")).normalize(),
                    "trade_return": float(getattr(row, "trade_return")),
                    "segment_rows": int(getattr(row, "segment_rows")),
                }
            )

    details_df = finalize_topn_trade_segments_df(pd.DataFrame(rows, columns=_DETAIL_COLS))
    summary_df = build_topn_trade_segments_summary_df(details_df)
    _store_outputs(details_df=details_df, summary_df=summary_df, store=store, cfg=cfg)

    ok = int(len(details_df))
    log_info(f"TopN后交易段评估：总数 {total}，成功 {ok}，失败 {len(failures)}，跳过 {skipped}", logger)
    if suppressed > 0:
        log_info(f"TopN后交易段评估：忽略 {suppressed} 条持仓内重复 TopN 信号。", logger)
    if skipped > 0:
        log_warn(f"TopN后交易段评估：跳过 {skipped} 条信号（缺行情或窗口末日无法 next_open）。", logger)
    if failures:
        sample = failures[:5]
        log_warn(
            f"TopN后交易段评估：跳过 {len(failures)} 条不可评估信号，已保留成功结果。示例：{sample}",
            logger,
        )

    return details_df, summary_df


__all__ = ["evaluate_topn_signal_trade_segments"]
