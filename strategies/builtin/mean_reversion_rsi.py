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

        close = df["close"]
        ma20 = close.rolling(20, min_periods=20).mean()
        rsi14 = rsi(close, 14)

        buy_cond = (rsi14 < 30) & (close < ma20)
        sell_cond = rsi14 > 50

        score = ((30 - rsi14) / 30.0).replace([np.inf, -np.inf], np.nan).fillna(0.0)

        buy_trade, sell_trade = apply_trade_filter(
            buy_cond.fillna(False).to_numpy(dtype=bool),
            sell_cond.fillna(False).to_numpy(dtype=bool),
        )

        df["ma20"] = ma20
        df["rsi14"] = rsi14
        df["score"] = pd.to_numeric(score, errors="coerce").fillna(0.0)
        df["BUY_SIGNAL"] = buy_trade
        df["SELL_SIGNAL"] = sell_trade
        df["direction"] = np.select(
            [df["SELL_SIGNAL"], df["BUY_SIGNAL"]],
            ["sell", "buy"],
            default="",
        )

        return df
