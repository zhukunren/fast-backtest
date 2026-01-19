from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from .common import prepare_ohlcv, apply_trade_filter, rsi


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 8,
        "sort_spec": ["-score"],
        "append_stock_code_tiebreaker": True,
        "portfolio_num_j": 4,
        "portfolio_num_i": 2,
    }

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        df = prepare_ohlcv(df)

        open_ = df["open"]
        high = df["high"]
        low = df["low"]
        close = df["close"]
        volume = df["volume"]

        prev_close = close.shift(1)

        df["ret1"] = close.pct_change(1)
        df["ret3"] = close / close.shift(3) - 1
        df["ret5"] = close / close.shift(5) - 1
        df["ret10"] = close / close.shift(10) - 1
        df["mom20"] = close / close.shift(20) - 1
        df["mom60"] = close / close.shift(60) - 1

        df["ma5"] = close.rolling(5, min_periods=5).mean()
        df["ma10"] = close.rolling(10, min_periods=10).mean()
        df["ma20"] = close.rolling(20, min_periods=20).mean()
        df["ma60"] = close.rolling(60, min_periods=60).mean()
        df["ma120"] = close.rolling(120, min_periods=120).mean()

        df["ema12"] = close.ewm(span=12, adjust=False, min_periods=12).mean()
        df["ema20"] = close.ewm(span=20, adjust=False, min_periods=20).mean()
        df["ema26"] = close.ewm(span=26, adjust=False, min_periods=26).mean()

        tr = np.maximum(
            (high - low).abs(),
            np.maximum((high - prev_close).abs(), (low - prev_close).abs()),
        )
        df["atr14"] = tr.rolling(14, min_periods=14).mean()
        df["atr_pct"] = df["atr14"] / close.replace(0, np.nan)

        df["vol_ma20"] = volume.rolling(20, min_periods=20).mean()
        df["vol_ratio"] = volume / df["vol_ma20"].replace(0, np.nan)

        df["rsi6"] = rsi(close, 6)
        df["rsi14"] = rsi(close, 14)

        df["bb_mid"] = df["ma20"]
        df["bb_std"] = close.rolling(20, min_periods=20).std(ddof=0)
        df["bb_upper"] = df["bb_mid"] + 2.0 * df["bb_std"]
        df["bb_lower"] = df["bb_mid"] - 2.0 * df["bb_std"]
        df["bb_width"] = (df["bb_upper"] - df["bb_lower"]) / df["bb_mid"].replace(0, np.nan)

        df["high_20"] = high.rolling(20, min_periods=20).max().shift(1)
        df["low_20"] = low.rolling(20, min_periods=20).min().shift(1)
        df["high_55"] = high.rolling(55, min_periods=55).max().shift(1)
        df["low_55"] = low.rolling(55, min_periods=55).min().shift(1)

        df["macd"] = df["ema12"] - df["ema26"]
        df["macd_signal"] = df["macd"].ewm(span=9, adjust=False, min_periods=9).mean()
        df["macd_hist"] = df["macd"] - df["macd_signal"]

        llv14 = low.rolling(14, min_periods=14).min()
        hhv14 = high.rolling(14, min_periods=14).max()
        denom = (hhv14 - llv14).replace(0, np.nan)
        df["stoch_k"] = 100 * (close - llv14) / denom
        df["stoch_d"] = df["stoch_k"].rolling(3, min_periods=3).mean()

        tp = (high + low + close) / 3.0
        sma_tp = tp.rolling(20, min_periods=20).mean()
        mean_dev = (tp - sma_tp).abs().rolling(20, min_periods=20).mean()
        df["cci20"] = (tp - sma_tp) / (0.015 * mean_dev.replace(0, np.nan))

        df["body"] = close / open_.replace(0, np.nan) - 1
        df["upper_wick"] = (high - close) / close.replace(0, np.nan)
        df["lower_wick"] = (open_ - low) / close.replace(0, np.nan)
        df["gap"] = open_ / prev_close.replace(0, np.nan) - 1

        timing_ok = (df["ma20"] > df["ma60"]) & (df["ret1"].abs() < 0.19)
        buy_cond = (df["rsi14"] > 30) & (df["rsi14"].shift(1) <= 30) & (close > df["ma20"]) & (df["vol_ratio"] >= 1.1)
        sell_cond = ((df["rsi14"] < 75) & (df["rsi14"].shift(1) >= 75)) | (close < df["ma20"])

        df["score"] = ((50 - df["rsi14"].fillna(50)) / 50.0 + 0.2 * np.log1p(df["vol_ratio"].fillna(0.0)))
        df["score"] = pd.to_numeric(df["score"], errors="coerce").fillna(0.0)

        buy_cond = buy_cond.fillna(False) & timing_ok.fillna(False)
        sell_cond = sell_cond.fillna(False)

        buy_trade, sell_trade = apply_trade_filter(
            buy_cond.to_numpy(dtype=bool),
            sell_cond.to_numpy(dtype=bool),
        )

        df["BUY_SIGNAL"] = buy_trade
        df["SELL_SIGNAL"] = sell_trade

        df["direction"] = np.select(
            [df["SELL_SIGNAL"], df["BUY_SIGNAL"]],
            ["sell", "buy"],
            default="",
        )

        return df
