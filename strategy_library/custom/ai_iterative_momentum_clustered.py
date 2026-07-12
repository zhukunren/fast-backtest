from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from strategies.validation import validate_sort_spec_columns
from trading.signal_guardrails import finalize_signals, preprocess_ohlcv


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 4,
        "sort_spec": ["-score"],
        "portfolio_num_j": 2,
        "portfolio_num_i": 2,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
        "risk_control": {
            "enable_nv": False,
            "enable_dd": False,
        },
    }

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        df = preprocess_ohlcv(df.copy())
        df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

        close = pd.to_numeric(df["close"], errors="raise")
        high = pd.to_numeric(df["high"], errors="raise")
        low = pd.to_numeric(df["low"], errors="raise")
        volume = pd.to_numeric(df["volume"], errors="raise")

        ret10 = close.pct_change(10)
        ret40 = close.pct_change(40)
        breakout = close / high.rolling(40, min_periods=40).max() - 1.0
        drawup = close / low.rolling(20, min_periods=20).min() - 1.0
        vol_ratio = volume / volume.rolling(20, min_periods=20).mean()

        momentum = np.select(
            [ret40.gt(0.18), ret40.lt(0.02)],
            ["ai_acceleration", "ai_reset"],
            default="ai_rotation",
        )
        volatility = np.where(drawup.gt(0.18), "extended", "balanced")
        df["cluster_id"] = pd.Series(momentum, index=df.index).astype(str) + "_" + pd.Series(volatility, index=df.index).astype(str)

        df["score"] = (
            ret10.fillna(0.0) * 0.35
            + ret40.fillna(0.0) * 0.45
            + breakout.fillna(-0.10) * 0.10
            + (vol_ratio.fillna(1.0) - 1.0) * 0.10
        )
        buy_cond = ret10.gt(0.0) & ret40.gt(0.05) & breakout.gt(-0.08)
        sell_cond = ret10.lt(-0.08) | ret40.lt(-0.02)

        df = finalize_signals(df, buy_cond.fillna(False), sell_cond.fillna(False))
        validate_sort_spec_columns(df, self.STRATEGY_META.get("sort_spec"))
        return df
