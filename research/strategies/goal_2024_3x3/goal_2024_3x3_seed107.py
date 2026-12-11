"""筛选上行实现占优且下行半方差受控的正漂移个股。"""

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
    "name": "upside_semivariance_dominance_seed107",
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
        "buy_logic": "以股票自身40日正收益平方均值和负收益平方均值比较上行、下行半方差，并考察上涨日占比与20/60日正漂移；优先持有上行实现占优、下行波动较低且趋势向上的股票。替代方案是总波动率调整动量，但半方差拆分能区分有利与不利的实现方向。"
    }
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    close = df["close"].astype(float)
    daily_return = grouped["close"].pct_change()
    ret20 = close / grouped["close"].shift(20).astype(float) - 1.0
    ret60 = close / grouped["close"].shift(60).astype(float) - 1.0
    ma20 = grouped["close"].transform(lambda x: x.rolling(20, min_periods=20).mean())
    ma60 = grouped["close"].transform(lambda x: x.rolling(60, min_periods=60).mean())
    positive_sq = daily_return.clip(lower=0.0) ** 2
    negative_sq = daily_return.clip(upper=0.0) ** 2
    up_semivar = positive_sq.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(40, min_periods=35).mean()
    )
    down_semivar = negative_sq.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(40, min_periods=35).mean()
    )
    upside_dominance = up_semivar / down_semivar.replace(0.0, np.nan)
    downside_vol = np.sqrt(down_semivar)
    upside_vol = np.sqrt(up_semivar)
    up_share = (
        daily_return.gt(0.0)
        .groupby(df["stock_code"], sort=False)
        .transform(lambda x: x.rolling(40, min_periods=35).mean())
    )
    return_vol20 = daily_return.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(20, min_periods=18).std()
    )
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["upside_dominance"] = upside_dominance
    out["downside_vol"] = downside_vol
    out["upside_vol"] = upside_vol
    out["up_share"] = up_share
    out["return_vol20"] = return_vol20

    by_date = out.groupby("trade_date", sort=False)
    out["rank_upside_dominance"] = by_date["upside_dominance"].rank(method="average", pct=True)
    out["rank_ret20"] = by_date["ret20"].rank(method="average", pct=True)
    out["rank_ret60"] = by_date["ret60"].rank(method="average", pct=True)
    out["rank_up_share"] = by_date["up_share"].rank(method="average", pct=True)
    out["rank_downside_vol"] = by_date["downside_vol"].rank(method="average", ascending=False, pct=True)
    out["priority"] = (
        out["rank_upside_dominance"] * 0.25
        + out["rank_ret20"] * 0.18
        + out["rank_ret60"] * 0.22
        + out["rank_up_share"] * 0.18
        + out["rank_downside_vol"] * 0.17
    )
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["upside_dominance"] > 2.0)
        & (out["up_share"] > 0.56)
        & (out["ret20"] > 0.08)
        & (out["ret60"] > 0.18)
        & (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
    ).fillna(False)
    sell = ((out["close"] < out["ma20"] * 0.98) | (out["upside_dominance"] < 0.90) | (out["ret20"] < -0.05)).fillna(
        False
    )
    return buy.astype(bool), sell.astype(bool), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
