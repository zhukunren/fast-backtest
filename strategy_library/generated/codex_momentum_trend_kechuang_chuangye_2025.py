from __future__ import annotations

from data.timing_readers import (
    read_index_for_timing,
)

import numpy as np
import pandas as pd

from core.market_timing import apply_timing_filter
from strategies.base import BaseStrategy
from strategy_library.builtin.common import finalize_signals, preprocess_ohlcv
from strategies.validation import validate_sort_spec_columns


def build_time_ok(stock_code: str) -> pd.DataFrame:
    from config import get_config
    from data import compute_trade_date_offset

    cfg = get_config()
    start_date = str(cfg.backtest.start_time)
    end_date = str(cfg.backtest.end_time)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    if offset_days > 0:
        start_date, end_date = compute_trade_date_offset(
            start_date,
            end_date,
            offset_days,
            exchange=cfg.tushare.exchange,
            cal_start=cfg.tushare.trade_cal_start,
            cal_end=cfg.tushare.trade_cal_end,
            allow_clamp=True,
            stock_code=stock_code,
            cfg=cfg,
        )

    index_df = read_index_for_timing(
        "399006.SZ",
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "open", "high", "low"],
        cfg=cfg,
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")

    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["open"] = pd.to_numeric(index_df["open"], errors="raise")
    index_df["high"] = pd.to_numeric(index_df["high"], errors="raise")
    index_df["low"] = pd.to_numeric(index_df["low"], errors="raise")

    index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
    index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
    index_df["ret10"] = index_df["close"].pct_change(10)
    index_df["ret20"] = index_df["close"].pct_change(20)
    index_df["time_ok"] = (
        (index_df["close"] >= index_df["ma20"] * 0.99)
        & (index_df["ma20"] >= index_df["ma60"] * 0.99)
        & (index_df["ret10"] > -0.08)
        & (index_df["ret20"] > -0.12)
    ).fillna(False).astype(bool)
    return index_df[["trade_date", "time_ok"]]


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 8,
        "sort_spec": ["-score"],
        "portfolio_num_j": 4,
        "portfolio_num_i": 2,
        "use_index_timing": True,
        "use_board_timing": False,
        "board_index_codes": [],
        "require_board_member": False,
    }

    @staticmethod
    def build_time_ok(stock_code: str) -> pd.DataFrame:
        return build_time_ok(stock_code)

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        df = preprocess_ohlcv(df)

        _ = apply_timing_filter(
            df,
            build_time_ok=build_time_ok,
            use_index_timing=bool(self.STRATEGY_META.get("use_index_timing", False)),
            apply_filter=False,
        )

        close = pd.to_numeric(df["close"], errors="raise")
        open_ = pd.to_numeric(df["open"], errors="raise")
        high = pd.to_numeric(df["high"], errors="raise")
        low = pd.to_numeric(df["low"], errors="raise")
        volume = pd.to_numeric(df["volume"], errors="raise")

        ma10 = close.rolling(10, min_periods=10).mean()
        ma20 = close.rolling(20, min_periods=20).mean()
        ma60 = close.rolling(60, min_periods=60).mean()
        ma120 = close.rolling(120, min_periods=120).mean()
        ma20_slope = ma20 / ma20.shift(5) - 1.0

        ret1 = close.pct_change(1)
        ret5 = close.pct_change(5)
        ret20 = close.pct_change(20)
        ret60 = close.pct_change(60)
        ret120 = close.pct_change(120)

        dev10 = close / ma10 - 1.0
        dev20 = close / ma20 - 1.0
        vol20 = ret1.rolling(20, min_periods=20).std()
        vol_ma20 = volume.rolling(20, min_periods=20).mean()
        vol_ratio = (volume / vol_ma20).replace([np.inf, -np.inf], np.nan)
        range_pct = (high - low) / close

        candle_range = (high - low).replace(0, np.nan)
        body = (close - open_).abs()
        body_pct = body / candle_range
        close_pos = (close - low) / candle_range

        trend_strength = (
            1.2 * ret60.clip(lower=-0.30, upper=1.50)
            + 0.6 * ret120.clip(lower=-0.40, upper=2.00)
            + 4.0 * (ma20 / ma60 - 1.0).clip(lower=-0.10, upper=0.25)
            + 2.0 * (ma60 / ma120 - 1.0).clip(lower=-0.10, upper=0.25)
        )
        pullback_score = (-dev20).clip(lower=0.0, upper=0.12)
        rebound_score = ret1.clip(lower=-0.05, upper=0.10) + 0.5 * close_pos.clip(lower=0.0, upper=1.0)
        liquidity_score = (vol_ratio - 1.0).clip(lower=-0.5, upper=3.0)
        risk_penalty = 5.0 * vol20.clip(lower=0.0, upper=0.12) + 2.5 * range_pct.clip(lower=0.0, upper=0.20)
        raw_score = trend_strength + 3.0 * pullback_score + 0.8 * rebound_score + 0.4 * liquidity_score - risk_penalty
        df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

        trend_ok = (
            (ma20 > ma60)
            & (ma60 > ma120)
            & (ma20_slope > 0.0)
            & (ret60 >= 0.15)
            & (ret120 >= 0.20)
        )
        pullback_ok = (dev20 <= -0.015) & (dev20 >= -0.09) & (dev10 >= -0.08)
        rebound_ok = (ret1 >= 0.004) & (close_pos >= 0.55) & (body_pct >= 0.18)
        liquidity_ok = (vol_ratio >= 0.80) & (vol20 <= 0.065) & (range_pct <= 0.12)
        buy_cond = trend_ok & pullback_ok & rebound_ok & liquidity_ok

        time_exit = buy_cond.shift(10)
        take_profit = (dev20 >= 0.06) | (ret5 >= 0.09) | (ret20 >= 0.14)
        stop_loss = (dev20 <= -0.10) | (ret1 <= -0.065) | (close < ma20 * 0.965)
        sell_cond = time_exit | take_profit | stop_loss

        df = finalize_signals(df, buy_cond.fillna(False), sell_cond.fillna(False))
        validate_sort_spec_columns(df, self.STRATEGY_META.get("sort_spec"))
        return df
