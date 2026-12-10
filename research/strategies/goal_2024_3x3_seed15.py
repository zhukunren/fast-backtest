"""低波动压缩后的放量扩张，以同期截面稳健分数排序。"""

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
    "name": "volatility_compression_expansion_robust_rank_seed15",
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
        "buy_logic": "先识别本股短波动相对中期波动收缩，再要求收盘突破昨日已知的20日高点并伴随量能扩张；用全截面的趋势、量能和收盘位置百分位构造稳健排序。相较固定波动率门槛，截面分数可适应不同波动环境，但仍可能遭遇假突破。"
    }
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    ret = grouped["close"].pct_change()
    vol5 = ret.groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(5, min_periods=5).std())
    vol20 = ret.groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(20, min_periods=20).std())
    compression = vol5 / vol20.replace(0.0, np.nan)
    prior_high20 = grouped["high"].transform(lambda x: x.shift(1).rolling(55, min_periods=55).max())
    vol_mean20 = grouped["volume"].transform(lambda x: x.shift(1).rolling(20, min_periods=20).mean())
    volume_multiple = volume / vol_mean20.replace(0.0, np.nan)
    ret5 = close / grouped["close"].shift(5).astype(float) - 1.0
    ret20 = close / grouped["close"].shift(20).astype(float) - 1.0
    ret1 = ret
    ma10 = grouped["close"].transform(lambda x: x.rolling(10, min_periods=10).mean())
    ma20 = grouped["close"].transform(lambda x: x.rolling(20, min_periods=20).mean())
    close_location = (close - low) / (high - low).replace(0.0, np.nan)
    out["compression"] = compression
    out["prior_high20"] = prior_high20
    out["volume_multiple"] = volume_multiple
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret1"] = ret1
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["close_location"] = close_location

    # Same-date robust percentile ranks avoid scale dependence and outlier-dominated sums.
    date_groups = out.groupby("trade_date", sort=False)
    out["rank_ret5"] = date_groups["ret5"].rank(method="average", pct=True)
    out["rank_ret20"] = date_groups["ret20"].rank(method="average", pct=True)
    out["rank_volume"] = date_groups["volume_multiple"].rank(method="average", pct=True)
    out["rank_location"] = date_groups["close_location"].rank(method="average", pct=True)
    out["priority"] = (
        out["rank_ret5"] * 0.28
        + out["rank_ret20"] * 0.26
        + out["rank_volume"] * 0.26
        + out["rank_location"] * 0.20
        - compression.clip(lower=0.0, upper=2.0) * 0.05
    )
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["compression"] < 0.95)
        & (out["close"] > out["prior_high20"])
        & (out["volume_multiple"] >= 1.6)
        & (out["close_location"] >= 0.75)
        & (out["ret5"] > 0.06)
        & (out["ret20"] > 0.15)
        & (out["ret1"] > 0.02)
        & (out["ma10"] >= out["ma20"])
    ).fillna(False)
    sell = ((out["close"] < out["ma10"] * 0.985) | (out["close"] < out["ma20"] * 0.95)).fillna(False)
    return buy.astype(bool), sell.astype(bool), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
