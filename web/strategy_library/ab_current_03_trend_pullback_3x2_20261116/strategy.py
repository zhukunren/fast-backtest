"""趋势背景中的短线回落修复；只使用因果日线与当日完整合格截面。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    compute_feature_batch,
    compute_signal_batch,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "ab_current_03_trend_pullback_3x2_20261116",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "强势市场中的三日回落可能修复；市场广度转弱时退出以限制系统性回落。",
    "alternative": "替代为更早反弹退出；波动率惩罚用于控制强度排序中的高波动偏好。",
}


def _compute_panel_features(df: pd.DataFrame, eligible: np.ndarray) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    group = df.groupby("stock_code", sort=False)
    close = df["close"]
    for period in (1, 3, 5, 10, 20, 60, 120):
        out[f"ret_{period}"] = close / group["close"].shift(period) - 1.0
    for period in (5, 10, 20, 60, 120):
        out[f"ma_{period}"] = group["close"].transform(lambda x: x.rolling(period, min_periods=period).mean())
    out["volatility"] = (
        out["ret_1"].groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(20, min_periods=20).std())
    )
    out["high_20_prev"] = group["high"].transform(lambda x: x.shift(1).rolling(20, min_periods=20).max())
    out["volume_ratio"] = df["volume"] / group["volume"].transform(lambda x: x.rolling(20, min_periods=20).mean())
    sample = eligible & (df["volume"].to_numpy() > 0) & out["ma_60"].notna().to_numpy()
    above = (close > out["ma_20"]).where(sample)
    breadth = above.groupby(df["trade_date"], sort=True).mean()
    market_return = out["ret_20"].where(sample).groupby(df["trade_date"], sort=True).median()
    out["market_breadth"] = df["trade_date"].map(breadth).astype(float)
    out["market_ret_20"] = df["trade_date"].map(market_return)
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy(deep=False)
    market_ok = (out["market_breadth"] > 0.7) & (out["market_ret_20"] > -0.05)
    buy = (
        market_ok
        & (out["ret_3"] < 0)
        & (out["close"] > out["ma_20"])
        & (out["close"] > out["ma_60"])
        & (out["ret_20"] > 0.1)
        & (out["ret_60"] > 0.1)
        & (out["volatility"] > 0.015)
        & (out["volatility"] < 0.08)
    )
    sell = (out["ret_1"] > 0.06) | (out["close"] < out["ma_20"] * 0.95) | (out["market_breadth"] < 0.4)
    out["candidate_priority"] = (out["ret_20"] / out["volatility"].clip(lower=0.01).pow(0.5)).fillna(0.0)
    return (buy.fillna(False), sell.fillna(False), out)


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        mask = panel.universe_eligible
        eligible = np.ones(panel.row_count, dtype=bool) if mask is None else np.asarray(mask, dtype=bool)
        return compute_feature_batch(
            panel, lambda df: _compute_panel_features(df, eligible), strategy_meta=self.STRATEGY_META
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
