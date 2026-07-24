from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from strategy_library.builtin.common import finalize_signals, preprocess_ohlcv
from strategies.validation import validate_sort_spec_columns


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 10,
        "sort_spec": ["-score"],
        "portfolio_num_j": 5,
        "portfolio_num_i": 2,
    }

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        df = preprocess_ohlcv(df.copy())
        df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

        close = pd.to_numeric(df["close"], errors="raise")
        volume = pd.to_numeric(df["volume"], errors="raise")

        prior_high_20 = close.rolling(20, min_periods=20).max().shift(1)
        prior_low_10 = close.rolling(10, min_periods=10).min().shift(1)
        ma20 = close.rolling(20, min_periods=20).mean()
        avg_volume_20 = volume.rolling(20, min_periods=20).mean()

        breakout = close > prior_high_20
        trend_ok = close >= ma20
        volume_ok = volume >= avg_volume_20.fillna(0.0)
        buy_cond = breakout & trend_ok & volume_ok

        exit_break = close < prior_low_10
        exit_trend = close < ma20
        sell_cond = exit_break | exit_trend

        breakout_strength = (close / prior_high_20 - 1.0).replace([np.inf, -np.inf], np.nan)
        momentum_5 = close.pct_change(5)
        liquidity = (volume / avg_volume_20).replace([np.inf, -np.inf], np.nan)
        score = (
            breakout_strength.fillna(-1.0) * 0.6
            + momentum_5.fillna(-1.0) * 0.3
            + liquidity.fillna(0.0).clip(lower=0.0, upper=5.0) * 0.1
        )
        df["score"] = score.astype(float)

        df = finalize_signals(df, buy_cond, sell_cond)
        validate_sort_spec_columns(df, self.STRATEGY_META.get("sort_spec"))
        return df
