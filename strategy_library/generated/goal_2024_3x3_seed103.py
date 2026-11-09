"""中期趋势中的数日卖压耗尽与日内强修复。"""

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
    "name": "trend_context_downside_exhaustion_seed103",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "buy_logic": "在中期均线趋势尚未破坏时，等待连续数日下跌后出现阳线、明显下影与收盘靠近日高的日内修复；按超跌幅度、收盘位置、修复强度及中期趋势强弱截面排序。该规则交易卖压衰竭后的均值回归段，不使用成交额或跳空信息；相较单纯超卖指标，加入当日价格修复以减少仍在下跌中的介入。"
    }
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    open_px = df["open"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)
    prev_close = grouped["close"].shift(1).astype(float)
    ret1 = close / prev_close - 1.0
    ret3 = close / grouped["close"].shift(3).astype(float) - 1.0
    ret5 = close / grouped["close"].shift(5).astype(float) - 1.0
    ret20 = close / grouped["close"].shift(20).astype(float) - 1.0
    ret60 = close / grouped["close"].shift(60).astype(float) - 1.0
    ma10 = grouped["close"].transform(lambda x: x.rolling(10, min_periods=10).mean())
    ma20 = grouped["close"].transform(lambda x: x.rolling(20, min_periods=20).mean())
    ma60 = grouped["close"].transform(lambda x: x.rolling(60, min_periods=60).mean())
    day_range = (high - low).replace(0.0, np.nan)
    close_location = (close - low) / day_range
    lower_wick = (pd.concat([open_px, close], axis=1).min(axis=1) - low) / prev_close.replace(0.0, np.nan)
    intraday_recovery = (close - low) / prev_close.replace(0.0, np.nan)
    out["ret1"] = ret1
    out["ret3"] = ret3
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["close_location"] = close_location
    out["lower_wick"] = lower_wick
    out["intraday_recovery"] = intraday_recovery
    out["oversold_score"] = (-ret3).clip(lower=0.0, upper=0.30)

    by_date = out.groupby("trade_date", sort=False)
    out["rank_oversold"] = by_date["oversold_score"].rank(method="average", pct=True)
    out["rank_close_location"] = by_date["close_location"].rank(method="average", pct=True)
    out["rank_recovery"] = by_date["intraday_recovery"].rank(method="average", pct=True)
    out["rank_trend"] = by_date["ret60"].rank(method="average", pct=True)
    out["priority"] = (
        out["rank_oversold"] * 0.24
        + out["rank_close_location"] * 0.26
        + out["rank_recovery"] * 0.24
        + out["rank_trend"] * 0.26
    )
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["ret3"] < -0.06)
        & (out["ret3"] > -0.22)
        & (out["ret1"] > 0.012)
        & (out["close"] > out["open"])
        & (out["close_location"] > 0.72)
        & (out["lower_wick"] > 0.012)
        & (out["intraday_recovery"] > 0.035)
        & (out["ret20"] > -0.02)
        & (out["ret60"] > 0.05)
        & (out["close"] > out["ma60"] * 0.97)
        & (out["ma20"] > out["ma60"] * 0.95)
    ).fillna(False)
    sell = (
        (out["close"] < out["ma20"] * 0.965)
        | (out["close"] < out["open"])
        | (out["ret5"] < -0.10)
        | (out["ret20"] < -0.15)
    ).fillna(False)
    return buy.astype(bool), sell.astype(bool), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
