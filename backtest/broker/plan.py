"""
Broker trade plan building and price data loading.
"""
from __future__ import annotations

from dataclasses import dataclass
import logging

import pandas as pd

from core.constants import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
)
from core.exceptions import ConfigurationError, DataValidationError, PriceDataError
from core.invariants import ensure_trade_date_normalized
from core.caching.price_data_cache import PriceDataCache

from ..allocation.segment import build_trade_windows_from_signals
from ..force_close import resolve_force_close_mode
from ..trade_calendar import normalize_trade_days_index

logger = logging.getLogger(__name__)


@dataclass
class TradePlan:
    stock_code: str
    signal_date: pd.Timestamp
    entry_date: pd.Timestamp
    exit_date: pd.Timestamp | None
    entry_price_type: str
    exit_price_type: str
    exit_is_forced: bool = False


def load_price_df(
    code: str,
    *,
    cfg=None,
    price_frames: dict[str, pd.DataFrame] | None = None,
    price_cache: PriceDataCache | None = None,
    runtime_cache=None,
) -> pd.DataFrame:
    if cfg is None:
        raise ConfigurationError("load_price_df 需要显式传入 cfg。")
    cache = price_cache or PriceDataCache(
        cfg=cfg,
        runtime_cache=runtime_cache,
        frames=price_frames,
        use_runtime_cache=True,
        allow_missing=False,
    )
    df = cache.get(str(code).strip(), allow_missing=False)
    if df is None:
        raise PriceDataError(f"{code}: stock_data 缺失")
    return df


def build_trade_plan(
    signal_df: pd.DataFrame,
    *,
    trade_days: pd.DatetimeIndex | list[pd.Timestamp] | pd.DataFrame,
    price_frames: dict[str, pd.DataFrame] | None = None,
    price_cache: PriceDataCache | None = None,
    runtime_cache=None,
    rank_map: dict[tuple[str, pd.Timestamp], int] | None = None,
    execution_policy=None,
    cfg=None,
) -> list[TradePlan]:
    if cfg is None:
        raise ConfigurationError("build_trade_plan 需要显式传入 cfg。")
    if execution_policy is None:
        raise ConfigurationError("build_trade_plan 需要显式传入 execution_policy。")
    policy = execution_policy
    if signal_df is None or signal_df.empty:
        return []

    signal_df = ensure_trade_date_normalized(signal_df.copy(), col=COL_TRADE_DATE)
    trade_days_idx = normalize_trade_days_index(trade_days, name="trade_days")
    trade_days = trade_days_idx.to_list()
    trade_day_set = set(trade_days)
    signal_days_idx = pd.DatetimeIndex(signal_df[COL_TRADE_DATE]).normalize()
    missing_signal_days = signal_days_idx.difference(trade_days_idx)
    if len(missing_signal_days) > 0:
        sample = [pd.Timestamp(d).strftime("%Y-%m-%d") for d in missing_signal_days[:5]]
        raise DataValidationError(f"signal_df 存在不在 trade_days 中的日期：{sample}")
    window_end = pd.Timestamp(trade_days[-1]).normalize()
    force_close_mode = resolve_force_close_mode(cfg, default="force")

    plans: list[TradePlan] = []
    grouped = signal_df.groupby(COL_STOCK_CODE, sort=False)
    allow_missing_stock_data = bool(getattr(cfg.run, "allow_missing_stock_data", False))
    price_cache = price_cache or PriceDataCache(
        cfg=cfg,
        runtime_cache=runtime_cache,
        frames=price_frames,
        use_runtime_cache=True,
        allow_missing=allow_missing_stock_data,
    )
    for code, df_code in grouped:
        code = str(code).strip()
        if not code:
            continue
        try:
            price_df = load_price_df(code, cfg=cfg, price_frames=price_frames, price_cache=price_cache)
        except PriceDataError as exc:
            if allow_missing_stock_data:
                logger.warning("broker_missing_stock_data_skip code=%s error=%s", code, exc)
                continue
            raise
        signal_dates = [
            pd.Timestamp(d).normalize()
            for d in pd.to_datetime(df_code[COL_TRADE_DATE], errors="raise").tolist()
            if pd.Timestamp(d).normalize() in trade_day_set
        ]
        windows_df, missing_dates, no_next_bar_dates, _suppressed_dates = build_trade_windows_from_signals(
            price_df,
            signal_dates,
            execution_policy=policy,
            stock_code=code,
            preprocessed=True,
            window_end=window_end,
            cfg=cfg,
        )

        for signal_date in missing_dates:
            logger.warning(
                "build_trade_windows_missing_signal code=%s date=%s",
                code,
                str(pd.Timestamp(signal_date).date()),
            )
        for signal_date in no_next_bar_dates:
            logger.warning(
                "build_trade_windows_no_next_bar code=%s date=%s",
                code,
                str(pd.Timestamp(signal_date).date()),
            )

        for row in windows_df.itertuples(index=False):
            exit_is_forced = bool(getattr(row, "exit_is_forced", False))
            exit_date = None
            if not (force_close_mode == "mark_to_market" and exit_is_forced):
                exit_date = pd.Timestamp(getattr(row, "exit_date")).normalize()
            plans.append(
                TradePlan(
                    stock_code=code,
                    signal_date=pd.Timestamp(getattr(row, "signal_date")).normalize(),
                    entry_date=pd.Timestamp(getattr(row, "entry_date")).normalize(),
                    exit_date=exit_date,
                    entry_price_type=str(getattr(row, "entry_price_type")),
                    exit_price_type=str(getattr(row, "exit_price_type")),
                    exit_is_forced=exit_is_forced,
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
