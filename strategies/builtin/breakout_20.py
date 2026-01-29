from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from strategies.builtin.common import finalize_signals, preprocess_ohlcv
from strategies.strategy_utils import validate_sort_spec_columns


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 10,
        "sort_spec": ["-score"],
        "portfolio_num_j": 5,
        "portfolio_num_i": 2,
        "risk_control": {
            "enable_nv": False,   # 净值风控开关
            "enable_dd": False,   # 回撤风控开关
            # 回撤阈值（负值）：warning/danger/lock
            "warn_dd": -0.05,
            "danger_dd": -0.08,
            "lock_dd": -0.12,
            # 风控仓位比例（净值风控）
            "nv_ratio_normal": 1.0,
            "nv_ratio_warning": 0.8,
            "nv_ratio_danger": 0.5,
            "nv_ratio_clear": 0.3,
            # 风控仓位比例（回撤风控）
            "dd_ratio_normal": 1.0,
            "dd_ratio_warning": 0.8,
            "dd_ratio_danger": 0.5,
            "dd_ratio_lock": 0.3,
        },
    }

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        df = preprocess_ohlcv(df)

        df["high_20"] = df["close"].rolling(20, min_periods=20).max().shift(1)
        df["low_10"] = df["close"].rolling(10, min_periods=10).min().shift(1)

        buy_cond = df["close"] > df["high_20"]
        sell_cond = df["close"] < df["low_10"]

        df["score"] = (df["close"] / df["high_20"] - 1.0).replace([np.inf, -np.inf], np.nan)
        df["score"] = df["score"].fillna(-1e9).astype(float)

        df = finalize_signals(df, buy_cond, sell_cond)
        validate_sort_spec_columns(df, self.STRATEGY_META.get("sort_spec"))
        return df
