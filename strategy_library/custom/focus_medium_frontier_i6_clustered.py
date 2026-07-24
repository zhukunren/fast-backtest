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
        volume = pd.to_numeric(df["volume"], errors="raise")
        ma20 = close.rolling(20, min_periods=20).mean()
        ma60 = close.rolling(60, min_periods=60).mean()
        ret20 = close.pct_change(20)
        ret60 = close.pct_change(60)
        vol_ratio = volume / volume.rolling(30, min_periods=30).mean()

        trend = np.select(
            [ret20.gt(0.08), ret20.lt(0.0)],
            ["frontier_momentum", "frontier_repair"],
            default="frontier_base",
        )
        activity = np.where(vol_ratio.gt(1.35), "active", "normal")
        df["cluster_id"] = pd.Series(trend, index=df.index).astype(str) + "_" + pd.Series(activity, index=df.index).astype(str)

        df["score"] = (
            ret20.fillna(0.0) * 0.55
            + ret60.fillna(0.0) * 0.30
            + (vol_ratio.fillna(1.0) - 1.0) * 0.15
        )
        buy_cond = close.gt(ma20) & ma20.gt(ma60) & ret20.gt(0.02)
        sell_cond = close.lt(ma20) | ret20.lt(-0.06)

        df = finalize_signals(df, buy_cond.fillna(False), sell_cond.fillna(False))
        validate_sort_spec_columns(df, self.STRATEGY_META.get("sort_spec"))
        return df
