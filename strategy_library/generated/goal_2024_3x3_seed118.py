"""通过高低点方向移动衡量趋势推进强度与方向优势。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, compute_feature_batch, compute_signal_batch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "directional_movement_trend_strength_seed118",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "buy_logic": "从逐日最高价与最低价变化提取正负方向移动，以平滑后的 +DI/-DI 比值表示推进方向，以 ADX 上升表示方向性增强；仅在方向优势、趋势强度和价格正漂移同时成立时买入。该方法强调高低点的有效行程，不依赖成交额、市场广度或收盘收益排名；替代方案是直接比较收盘收益，但会忽略盘中方向移动结构。"
    }
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)
    prev_high = grouped["high"].shift(1).astype(float)
    prev_low = grouped["low"].shift(1).astype(float)
    prev_close = grouped["close"].shift(1).astype(float)
    up_move = high - prev_high
    down_move = prev_low - low
    plus_dm = up_move.where((up_move > down_move) & (up_move > 0.0), 0.0)
    minus_dm = down_move.where((down_move > up_move) & (down_move > 0.0), 0.0)
    true_range = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1
    ).max(axis=1)
    tr14 = true_range.groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(14, min_periods=12).sum())
    plus14 = plus_dm.groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(14, min_periods=12).sum())
    minus14 = minus_dm.groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(14, min_periods=12).sum())
    plus_di = 100.0 * plus14 / tr14.replace(0.0, np.nan)
    minus_di = 100.0 * minus14 / tr14.replace(0.0, np.nan)
    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan)
    adx = dx.groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(14, min_periods=12).mean())
    adx_lag5 = adx.groupby(df["stock_code"], sort=False).shift(5)
    r20 = close / grouped["close"].shift(20).astype(float) - 1.0
    r60 = close / grouped["close"].shift(60).astype(float) - 1.0
    ma20 = grouped["close"].transform(lambda x: x.rolling(20, min_periods=18).mean())
    ma50 = grouped["close"].transform(lambda x: x.rolling(50, min_periods=45).mean())
    di_spread = (plus_di - minus_di) / (plus_di + minus_di).replace(0.0, np.nan)
    adx_change5 = adx - adx_lag5

    out["plus_di"] = plus_di
    out["minus_di"] = minus_di
    out["adx"] = adx
    out["adx_change5"] = adx_change5
    out["di_spread"] = di_spread
    out["r20"] = r20
    out["r60"] = r60
    out["ma20"] = ma20
    out["ma50"] = ma50
    by_date = out.groupby("trade_date", sort=False)
    out["rank_spread"] = by_date["di_spread"].rank(method="average", pct=True)
    out["rank_adx"] = by_date["adx"].rank(method="average", pct=True)
    out["rank_adx_change"] = by_date["adx_change5"].rank(method="average", pct=True)
    out["rank_r20"] = by_date["r20"].rank(method="average", pct=True)
    out["rank_r60"] = by_date["r60"].rank(method="average", pct=True)
    out["priority"] = (
        out["rank_spread"] * 0.28
        + out["rank_adx"] * 0.22
        + out["rank_adx_change"] * 0.20
        + out["rank_r20"] * 0.15
        + out["rank_r60"] * 0.15
    )
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["plus_di"] > out["minus_di"] * 1.12)
        & (out["di_spread"] > 0.12)
        & (out["adx"] > 18.0)
        & (out["adx_change5"] > 0.0)
        & (out["rank_spread"] > 0.75)
        & (out["rank_adx"] > 0.70)
        & (out["r20"] > 0.03)
        & (out["r60"] > 0.08)
        & (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma50"] * 0.98)
    ).fillna(False)
    sell = (
        (out["adx"] < 10.0)
        | (out["close"] < out["ma20"] * 0.97)
        | (out["r20"] < -0.08)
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
