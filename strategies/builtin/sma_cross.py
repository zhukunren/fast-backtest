from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from .common import prepare_ohlcv, apply_trade_filter


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 10,
        "sort_spec": ["-score"],
        "append_stock_code_tiebreaker": True,
        "portfolio_num_j": 4,
        "portfolio_num_i": 2,
    }

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        df = prepare_ohlcv(df)

        close = df["close"]
        ma_fast = close.rolling(10, min_periods=10).mean()
        ma_slow = close.rolling(30, min_periods=30).mean()

        cross_up = (ma_fast > ma_slow) & (ma_fast.shift(1) <= ma_slow.shift(1))
        cross_down = (ma_fast < ma_slow) & (ma_fast.shift(1) >= ma_slow.shift(1))

        score = (ma_fast / ma_slow - 1).replace([np.inf, -np.inf], np.nan).fillna(0.0)

        buy_trade, sell_trade = apply_trade_filter(
            cross_up.fillna(False).to_numpy(dtype=bool),
            cross_down.fillna(False).to_numpy(dtype=bool),
        )

        df["ma_fast"] = ma_fast
        df["ma_slow"] = ma_slow
        df["score"] = pd.to_numeric(score, errors="coerce").fillna(0.0)
        df["BUY_SIGNAL"] = buy_trade
        df["SELL_SIGNAL"] = sell_trade
        df["direction"] = np.select(
            [df["SELL_SIGNAL"], df["BUY_SIGNAL"]],
            ["sell", "buy"],
            default="",
        )

        return df
