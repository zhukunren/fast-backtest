from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, validate_sort_spec_columns
from strategies.api import preprocess_ohlcv
from strategies.api import FeatureBatch, PanelView, SignalBatch
from strategies.api import compute_feature_batch, compute_signal_batch


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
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

    def _compute_panel_frame(
        self,
        df: pd.DataFrame,
    ) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
        df = preprocess_ohlcv(df.copy())
        df = df.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
        grouped = df.groupby("stock_code", sort=False)

        close = pd.to_numeric(df["close"], errors="raise")
        volume = pd.to_numeric(df["volume"], errors="raise")

        ret10 = grouped["close"].pct_change(10)
        ret40 = grouped["close"].pct_change(40)
        breakout = close / (
            grouped["high"].rolling(40, min_periods=40).max().reset_index(level=0, drop=True)
        ) - 1.0
        drawup = close / (
            grouped["low"].rolling(20, min_periods=20).min().reset_index(level=0, drop=True)
        ) - 1.0
        vol_ratio = volume / (
            grouped["volume"].rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
        )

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

        validate_sort_spec_columns(df, self.STRATEGY_META.get("sort_spec"))
        return df, buy_cond.fillna(False), sell_cond.fillna(False)

    def _build_panel_feature_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        frame, _buy_raw, _sell_raw = self._compute_panel_frame(df)
        return frame

    def _build_panel_signal_frame(
        self,
        df: pd.DataFrame,
    ) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
        frame, buy_raw, sell_raw = self._compute_panel_frame(df)
        return buy_raw, sell_raw, frame

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel,
            self._build_panel_feature_frame,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, self._build_panel_signal_frame)
