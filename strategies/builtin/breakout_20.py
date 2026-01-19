from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from .common import prepare_ohlcv, apply_trade_filter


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

        high = df["high"]
        low = df["low"]
        close = df["close"]

        high_20 = high.rolling(20, min_periods=20).max().shift(1)
        low_10 = low.rolling(10, min_periods=10).min().shift(1)

        breakout = close > high_20
        breakdown = close < low_10

        score = (close / high_20 - 1).replace([np.inf, -np.inf], np.nan).fillna(0.0)

        buy_trade, sell_trade = apply_trade_filter(
            breakout.fillna(False).to_numpy(dtype=bool),
            breakdown.fillna(False).to_numpy(dtype=bool),
        )

        df["high_20"] = high_20
        df["low_10"] = low_10
        df["score"] = pd.to_numeric(score, errors="coerce").fillna(0.0)
        df["BUY_SIGNAL"] = buy_trade
        df["SELL_SIGNAL"] = sell_trade
        df["direction"] = np.select(
            [df["SELL_SIGNAL"], df["BUY_SIGNAL"]],
            ["sell", "buy"],
            default="",
        )

        return df
