"""用市场上涨广度的改善状态控制入场，再选截面相对强势个股。"""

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
    "name": "market_breadth_participation_seed98",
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
        "buy_logic": "先以完整股票截面中收盘高于本股20日均线的比例衡量上涨广度，再要求当日广度高于近5日均值，避免只在少数个股孤立走强时开仓；个股需有正向中期收益并处于均线趋势上方，按相对收益、均线斜率和低噪声排序。替代方案是独立指数择时，但当前规则直接使用策略已提供的完整股票截面。"
    }
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    prev_close = grouped["close"].shift(1).astype(float)
    ret1 = grouped["close"].pct_change()
    ret5 = close / grouped["close"].shift(5).astype(float) - 1.0
    ret20 = close / grouped["close"].shift(20).astype(float) - 1.0
    ret60 = close / grouped["close"].shift(60).astype(float) - 1.0
    ma10 = grouped["close"].transform(lambda x: x.rolling(10, min_periods=10).mean())
    ma20 = grouped["close"].transform(lambda x: x.rolling(20, min_periods=20).mean())
    ma60 = grouped["close"].transform(lambda x: x.rolling(60, min_periods=60).mean())
    true_range = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    atr20 = true_range.groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(20, min_periods=18).mean())
    overextension_atr = (close - ma20) / atr20.replace(0.0, np.nan)
    ret1 = close / prev_close - 1.0
    vol20 = ret1.groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(20, min_periods=18).std())
    above20 = (close > ma20).astype(float)
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["overextension_atr"] = overextension_atr
    out["ret1"] = ret1
    out["vol20"] = vol20
    out["above20"] = above20

    daily = out.groupby("trade_date", sort=True).agg(
        market_breadth=("above20", "mean"), market_return20=("ret20", "median")
    )
    daily["breadth_mean5"] = daily["market_breadth"].rolling(5, min_periods=5).mean()
    daily["breadth_change5"] = daily["market_breadth"] - daily["breadth_mean5"]
    out["market_breadth"] = out["trade_date"].map(daily["market_breadth"])
    out["breadth_mean5"] = out["trade_date"].map(daily["breadth_mean5"])
    out["breadth_change5"] = out["trade_date"].map(daily["breadth_change5"])
    out["market_return20"] = out["trade_date"].map(daily["market_return20"])
    out["trend_ratio"] = out["ma20"] / out["ma60"].replace(0.0, np.nan)

    by_date = out.groupby("trade_date", sort=False)
    out["rank_ret5"] = by_date["ret5"].rank(method="average", pct=True)
    out["rank_ret20"] = by_date["ret20"].rank(method="average", pct=True)
    out["rank_ret60"] = by_date["ret60"].rank(method="average", pct=True)
    out["rank_trend"] = by_date["trend_ratio"].rank(method="average", pct=True)
    out["rank_low_noise"] = by_date["vol20"].rank(method="average", ascending=False, pct=True)
    out["priority"] = (
        out["rank_ret5"] * 0.16
        + out["rank_ret20"] * 0.24
        + out["rank_ret60"] * 0.22
        + out["rank_trend"] * 0.22
        + out["rank_low_noise"] * 0.16
    )
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["market_breadth"] > 0.54)
        & (out["breadth_change5"] > 0.04)
        & (out["market_return20"] > 0.02)
        & (out["ret5"] > 0.04)
        & (out["ret1"] > 0.0075)
        & (out["ret20"] > 0.12)
        & (out["ret60"] > 0.12)
        & (out["close"] > out["ma20"] * 1.005)
        & (out["ma20"] > out["ma60"] * 1.01)
    ).fillna(False)
    sell = (
        ((out["overextension_atr"] > 1.5) & (out["ret1"] < 0.0))
        | (out["ret20"] < -0.06)
        | (out["market_breadth"] < 0.28)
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
