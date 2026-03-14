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
from ..trade_calendar import normalize_trade_days
from .trade_segment_summary import build_trade_segments_summary_df


_DETAIL_COLS = [
    COL_TRADE_DATE,
    COL_STOCK_CODE,
    "buy_date",
    "sell_date",
    "trade_return",
    "segment_rows",
]
_SUMMARY_COLS = [
    "TopN后交易段交易笔数",
    "TopN后交易段收益率为正的交易笔数",
    "TopN后交易段收益率为负的交易笔数",
    "TopN后交易段收益率为0的交易笔数",
    "TopN后交易段平均每笔收益率",
    "TopN后交易段胜率",
]


def _empty_topn_trade_segments_df() -> pd.DataFrame:
    return pd.DataFrame(columns=_DETAIL_COLS)


def _empty_topn_trade_segments_summary_df() -> pd.DataFrame:
    return pd.DataFrame(columns=_SUMMARY_COLS)


def _normalize_topn_df(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return _empty_topn_trade_segments_df()
    if not {COL_TRADE_DATE, COL_STOCK_CODE}.issubset(df.columns):
        raise DataValidationError("TopN 信号缺少 trade_date/stock_code 列。")

    out = df.copy()
    out[COL_TRADE_DATE] = pd.to_datetime(out[COL_TRADE_DATE], errors="raise").dt.normalize()
    out[COL_STOCK_CODE] = out[COL_STOCK_CODE].astype(str).str.strip()
    out = out.loc[out[COL_STOCK_CODE].ne("")].copy()
    if out.empty:
        return _empty_topn_trade_segments_df()

    out = out.sort_values([COL_TRADE_DATE, COL_STOCK_CODE], kind="mergesort").reset_index(drop=True)
    out = out.drop_duplicates(subset=[COL_TRADE_DATE, COL_STOCK_CODE], keep="first").reset_index(drop=True)
    return out


def _build_summary_df(details_df: pd.DataFrame) -> pd.DataFrame:
    if details_df is None or details_df.empty:
        return _empty_topn_trade_segments_summary_df()
    trades_df = details_df.rename(
        columns={
            "buy_date": "买入日",
            "sell_date": "卖出日",
            "trade_return": "盈亏",
        }
    )
    return build_trade_segments_summary_df(trades_df, prefix="TopN后交易段")


def _store_outputs(
    *,
    details_df: pd.DataFrame,
    summary_df: pd.DataFrame,
    store: MemoryStore,
    cfg,
) -> None:
    fast_pipeline = is_fast_pipeline(cfg)
    write_outputs = should_write_outputs(cfg)
    store.signals.topn_trade_segments_df = details_df.copy()
    store.signals.topn_trade_segments_summary_df = summary_df.copy()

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
    trade_days: list[pd.Timestamp] | pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    if cfg is None:
        raise DataValidationError("evaluate_topn_signal_trade_segments 需要显式传入 cfg。")
    if execution_policy is None:
        raise DataValidationError("evaluate_topn_signal_trade_segments 需要显式传入 execution_policy。")
    store = require_store(store, name="evaluate_topn_signal_trade_segments")

    topn_df = _normalize_topn_df(signal_df)
    if topn_df.empty:
        details_df = _empty_topn_trade_segments_df()
        summary_df = _empty_topn_trade_segments_summary_df()
        _store_outputs(details_df=details_df, summary_df=summary_df, store=store, cfg=cfg)
        return details_df, summary_df

    total = int(len(topn_df))
    eval_df = topn_df
    window_end: pd.Timestamp | None = None
    skipped = 0
    if trade_days is not None:
        trade_days_idx = pd.DatetimeIndex(normalize_trade_days(trade_days, name="trade_days"))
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

    details_df = pd.DataFrame(rows, columns=_DETAIL_COLS) if rows else _empty_topn_trade_segments_df()
    if not details_df.empty:
        details_df[COL_TRADE_DATE] = pd.to_datetime(details_df[COL_TRADE_DATE], errors="raise").dt.normalize()
        details_df["buy_date"] = pd.to_datetime(details_df["buy_date"], errors="raise").dt.normalize()
        details_df["sell_date"] = pd.to_datetime(details_df["sell_date"], errors="raise").dt.normalize()
        details_df["trade_return"] = pd.to_numeric(details_df["trade_return"], errors="coerce").fillna(0.0)
        details_df["segment_rows"] = pd.to_numeric(details_df["segment_rows"], errors="coerce").fillna(0).astype(int)
        details_df = details_df.sort_values([COL_TRADE_DATE, COL_STOCK_CODE], kind="mergesort").reset_index(drop=True)
    summary_df = _build_summary_df(details_df)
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
