"""把广度上行期的趋势突破与中性广度期的超跌修复组合。"""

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
    "name": "breadth_regime_breakout_reversion_hybrid_seed122",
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
        "buy_logic": "按完整截面上涨广度切换两类确定性规则：广度扩张时要求收盘突破此前55日高点并符合中期均线顺序；广度中性时要求个股仍在中期趋势上方、昨日仍处于20日峰值下方至少10%，今日阳线反弹且收复短均线。广度低于风险底线时不产生新仓。替代方案是始终使用一种趋势规则，但混合状态可能增加信号边界错配。"
    }
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    open_px = df["open"].astype(float)
    close = df["close"].astype(float)
    prev_close = grouped["close"].shift(1).astype(float)
    ret1 = close / prev_close - 1.0
    ret5 = close / grouped["close"].shift(5).astype(float) - 1.0
    ret20 = close / grouped["close"].shift(20).astype(float) - 1.0
    ret60 = close / grouped["close"].shift(60).astype(float) - 1.0
    realized_vol20 = ret1.groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(20, min_periods=18).std())
    risk_adjusted60 = ret60 / (realized_vol20 * np.sqrt(60.0)).replace(0.0, np.nan)
    ma10 = grouped["close"].transform(lambda x: x.rolling(10, min_periods=10).mean())
    ma20 = grouped["close"].transform(lambda x: x.rolling(20, min_periods=18).mean())
    ma50 = grouped["close"].transform(lambda x: x.rolling(50, min_periods=45).mean())
    prior_high55 = grouped["high"].transform(lambda x: x.shift(1).rolling(55, min_periods=50).max())
    prior_low20 = grouped["low"].transform(lambda x: x.shift(1).rolling(20, min_periods=18).min())
    prior_peak20 = grouped["close"].transform(lambda x: x.shift(1).rolling(20, min_periods=18).max())
    prior_drawdown20 = (prev_close / prior_peak20) - 1.0
    close_location = (close - low) / (high - low).replace(0.0, np.nan)
    breakout_distance = close / prior_high55 - 1.0
    rebound_distance = close / prior_low20 - 1.0
    above20 = (close > ma20).astype(float)
    breadth_frame = pd.DataFrame({"trade_date": df["trade_date"], "above20": above20, "ret1": ret1})
    breadth = breadth_frame.groupby("trade_date", sort=True).agg(
        breadth20=("above20", "mean"), median_r1=("ret1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)
    out["ret1"] = ret1
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["risk_adjusted60"] = risk_adjusted60
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma50"] = ma50
    out["prior_high55"] = prior_high55
    out["prior_low20"] = prior_low20
    out["prior_drawdown20"] = prior_drawdown20
    out["close_location"] = close_location
    out["breakout_distance"] = breakout_distance
    out["rebound_distance"] = rebound_distance
    out["market_breadth"] = df["trade_date"].map(breadth["breadth20"])
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"])
    out["market_median_r1"] = df["trade_date"].map(breadth["median_r1"])

    by_date = out.groupby("trade_date", sort=False)
    out["rank_r60"] = by_date["ret60"].rank(method="average", pct=True)
    out["rank_breakout"] = by_date["breakout_distance"].rank(method="average", pct=True)
    out["rank_rebound"] = by_date["rebound_distance"].rank(method="average", pct=True)
    out["rank_rebound_day"] = by_date["ret1"].rank(method="average", pct=True)
    breakout_priority = 0.55 * out["rank_r60"] + 0.45 * out["rank_breakout"]
    reversion_priority = 0.55 * out["rank_rebound"] + 0.45 * out["rank_rebound_day"]
    out["priority"] = np.maximum(breakout_priority, reversion_priority)
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    risk_on = (out["market_breadth"] >= 0.55) & (out["breadth_delta5"] > 0.02)
    neutral = (out["market_breadth"] >= 0.30) & (out["market_breadth"] < 0.458)
    breakout_entry = (
        risk_on
        & (out["close"] > out["prior_high55"])
        & (out["ret60"] > 0.15)
        & (out["ma20"] > out["ma50"])
        & (out["close_location"] > 0.65)
    )
    reversion_entry = (
        neutral
        & (out["prior_drawdown20"] < -0.14)
        & (out["ret60"] > 0.15)
        & (out["close"] > out["ma50"])
        & (out["ma20"] > out["ma50"] * 0.95)
        & (out["close"] < out["ma20"])
        & (out["ret1"] > 0.025)
        & (out["close"] > out["ma10"])
        & (out["close_location"] > 0.75)
    )
    buy = (breakout_entry | reversion_entry).fillna(False).astype(bool)
    buy = (buy & (out["risk_adjusted60"] > 1.6)).fillna(False).astype(bool)

    hard_exit = (out["market_breadth"] < 0.24) | (out["close"] < out["ma50"] * 0.94)
    breakout_exit = risk_on & (out["close"] < out["ma20"] * 0.97)
    neutral_reversion_exit = neutral & (out["close"] >= out["ma20"]) & (out["ret5"] > 0.03)
    sell = (hard_exit | breakout_exit | neutral_reversion_exit).fillna(False).astype(bool)
    return buy, sell, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
