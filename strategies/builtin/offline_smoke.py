from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from strategies.builtin.common import finalize_signals, preprocess_ohlcv
from strategies.strategy_utils import validate_sort_spec_columns


class Strategy(BaseStrategy):
    """离线样例策略：用于本地样例数据的快速回归验证。"""

    STRATEGY_META = {
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 2,
        "risk_control": {
            "enable_nv": False,
            "enable_dd": False,
            "warn_dd": -0.05,
            "danger_dd": -0.08,
            "lock_dd": -0.12,
            "nv_ratio_normal": 1.0,
            "nv_ratio_warning": 0.8,
            "nv_ratio_danger": 0.5,
            "nv_ratio_clear": 0.3,
            "dd_ratio_normal": 1.0,
            "dd_ratio_warning": 0.8,
            "dd_ratio_danger": 0.5,
            "dd_ratio_lock": 0.3,
        },
    }

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        df = preprocess_ohlcv(df)

        idx = np.arange(len(df))
        buy_cond = (idx % 7 == 0)
        sell_cond = (idx % 7 == 3)

        df["score"] = df["close"].pct_change().fillna(0.0)
        df = finalize_signals(df, buy_cond, sell_cond)
        validate_sort_spec_columns(df, self.STRATEGY_META.get("sort_spec"))
        return df
