from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from trading.signal_guardrails import finalize_signals, preprocess_ohlcv
from strategies.validation import validate_sort_spec_columns


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 10,
        "sort_spec": ["-cross_section_score"],
        "use_market_features": False,
        "portfolio_num_j": 5,
        "portfolio_num_i": 2,
        "risk_control": {
            "enable_nv": False,
            "enable_dd": False,
        },
    }

    @staticmethod
    def _attach_time_series_features(df: pd.DataFrame) -> pd.DataFrame:
        df = preprocess_ohlcv(df.copy())
        df["ret_1"] = df["close"].pct_change(1)
        df["mom_20"] = df["close"].pct_change(20)
        df["mom_60"] = df["close"].pct_change(60)
        df["ma_20"] = df["close"].rolling(20, min_periods=20).mean()
        df["ma_60"] = df["close"].rolling(60, min_periods=60).mean()
        df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()
        df["volume_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
        df["volume_ratio_20"] = (df["volume"] / df["volume_ma_20"]).replace([np.inf, -np.inf], np.nan)
        return df

    @staticmethod
    def _attach_score(df: pd.DataFrame) -> pd.DataFrame:
        trend_strength = (df["close"] / df["ma_60"] - 1.0).replace([np.inf, -np.inf], np.nan)
        volume_confirm = (df["volume_ratio_20"] - 1.0).replace([np.inf, -np.inf], np.nan)
        raw_score = (
            0.45 * df["mom_20"].clip(lower=-0.35, upper=0.60)
            + 0.25 * df["mom_60"].clip(lower=-0.50, upper=1.00)
            + 0.20 * trend_strength.clip(lower=-0.30, upper=0.50)
            + 0.10 * volume_confirm.clip(lower=-0.50, upper=2.00)
            - 0.35 * df["vol_20"].clip(lower=0.00, upper=0.12)
        )
        df["cross_section_score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
        return df

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        df = self._attach_time_series_features(df)
        df = self._attach_score(df)

        trend_ok = (df["close"] > df["ma_20"]) & (df["ma_20"] > df["ma_60"])
        momentum_ok = df["mom_20"] > 0.02
        liquidity_ok = df["volume_ratio_20"] > 0.80

        buy_cond = trend_ok & momentum_ok & liquidity_ok
        sell_cond = (df["close"] < df["ma_20"]) | (df["mom_20"] < -0.05) | (df["ma_20"] < df["ma_60"])

        df = finalize_signals(df, buy_cond.fillna(False), sell_cond.fillna(False))
        validate_sort_spec_columns(df, self.STRATEGY_META.get("sort_spec"))
        return df
