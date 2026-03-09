"""
Broker trade plan building and price data loading.
"""
from __future__ import annotations

from dataclasses import dataclass
import logging

import os
import pandas as pd

from config import get_config
from core import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    DIRECTION_SELL,
    MemoryStore,
    SIGNAL_COL_DIRECTION,
    ensure_trade_date_normalized,
    get_execution_context,
    normalize_price_frame,
)
from core.exceptions import PriceDataError, TradeSegmentError
from core.global_store import require_store
from core.pipeline_io import is_fast_pipeline
from core.normalizers import normalize_direction_series

from .trading_segment import extract_trade_segment

logger = logging.getLogger(__name__)


@dataclass
class TradePlan:
    stock_code: str
    signal_date: pd.Timestamp
    entry_date: pd.Timestamp
    exit_date: pd.Timestamp
    entry_price_type: str
    exit_price_type: str


def load_price_df(code: str, *, store: MemoryStore) -> pd.DataFrame:
    cfg = get_config()
    fast_pipeline = is_fast_pipeline(cfg)
    store = require_store(store, name="load_price_df")
    df_mem = store.prices.stock_data_dict.get(code) if fast_pipeline else None
    if df_mem is not None:
        return normalize_price_frame(df_mem, stock_code=code, source="memory")

    path = str(cfg.paths.stock_data / f"{code}_data.csv")
    if not os.path.exists(path):
        raise PriceDataError(f"{code}: stock_data 文件不存在：{path}")

    df_disk = pd.read_csv(path)
    df = normalize_price_frame(df_disk, stock_code=code, source="disk")
    if fast_pipeline:
        store.prices.stock_data_dict[code] = df.copy()
    return df


def build_trade_plan(
    signal_df: pd.DataFrame,
    *,
    trade_days: list[pd.Timestamp],
    store: MemoryStore,
    rank_map: dict[tuple[str, pd.Timestamp], int] | None = None,
) -> list[TradePlan]:
    cfg = get_config()
    ctx = get_execution_context(cfg)
    policy = ctx.execution_policy
    store = require_store(store, name="build_trade_plan")

    if signal_df is None or signal_df.empty:
        return []

    signal_df = ensure_trade_date_normalized(signal_df.copy(), col=COL_TRADE_DATE)
    trade_day_set = set([pd.Timestamp(d).normalize() for d in trade_days])

    plans: list[TradePlan] = []
    grouped = signal_df.groupby(COL_STOCK_CODE, sort=False)
    seen = set()
    for code, df_code in grouped:
        code = str(code).strip()
        if not code:
            continue
        price_df = load_price_df(code, store=store)
        dates = pd.to_datetime(price_df[COL_TRADE_DATE], errors="raise").dt.normalize().tolist()
        date_index = {d: idx for idx, d in enumerate(dates)}
        for row in df_code.itertuples():
            signal_date = pd.Timestamp(row.trade_date).normalize()
            key = (code, signal_date)
            if key in seen:
                continue
            seen.add(key)
            if signal_date not in trade_day_set:
                continue
            try:
                seg = extract_trade_segment(price_df, signal_date, preprocessed=True)
            except (TradeSegmentError, KeyError, ValueError, RuntimeError) as exc:
                logger.warning(
                    "extract_trade_segment_failed code=%s date=%s error=%s",
                    code,
                    str(signal_date.date()),
                    exc,
                )
                continue
            except Exception as exc:
                logger.exception(
                    "extract_trade_segment_unexpected code=%s date=%s error=%s",
                    code,
                    str(signal_date.date()),
                    exc,
                )
                raise TradeSegmentError(
                    f"extract_trade_segment 出现系统级异常: code={code} date={signal_date.date()} err={exc}"
                ) from exc

            if seg is None or seg.empty:
                continue
            if SIGNAL_COL_DIRECTION not in seg.columns:
                continue
            dir_series = normalize_direction_series(seg[SIGNAL_COL_DIRECTION])
            sell_rows = seg[dir_series == DIRECTION_SELL]
            if sell_rows.empty:
                exit_date = pd.Timestamp(seg.iloc[-1][COL_TRADE_DATE]).normalize()
            else:
                exit_date = pd.Timestamp(sell_rows.iloc[0][COL_TRADE_DATE]).normalize()

            entry_pos = date_index.get(signal_date)
            if entry_pos is None:
                continue
            entry_idx = entry_pos + 1
            if entry_idx >= len(dates):
                continue
            entry_date = dates[entry_idx]

            exit_exec_date = exit_date
            exit_price_type = "close"
            if policy.sell_timing == "next_open":
                exit_pos = date_index.get(exit_date)
                if exit_pos is not None:
                    exit_idx = exit_pos + 1
                    if exit_idx < len(dates):
                        exit_exec_date = dates[exit_idx]
                        exit_price_type = "open"

            plans.append(
                TradePlan(
                    stock_code=code,
                    signal_date=signal_date,
                    entry_date=pd.Timestamp(entry_date).normalize(),
                    exit_date=pd.Timestamp(exit_exec_date).normalize(),
                    entry_price_type="open",
                    exit_price_type=exit_price_type,
                )
            )

    def _rank(code: str, date: pd.Timestamp) -> int:
        if rank_map is None:
            return 0
        return rank_map.get((code, pd.Timestamp(date).normalize()), 10**9)

    plans.sort(key=lambda x: (x.entry_date, _rank(x.stock_code, x.signal_date), x.stock_code))
    return plans


__all__ = [
    "TradePlan",
    "build_trade_plan",
    "load_price_df",
]
