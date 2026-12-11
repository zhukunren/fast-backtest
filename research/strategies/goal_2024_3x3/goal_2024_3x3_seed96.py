"""以多周期收益一致性和路径效率刻画平滑的中期相对强势。"""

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
    "name": "persistent_orderly_relative_strength_seed96",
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
        "buy_logic": "寻找20日与60日趋势均为正、上涨日占比稳定且累计净变动相对每日绝对波动较高的股票；以当日截面的中期收益、上涨一致性与路径效率排序。该方法偏好持续推进，不依赖单日突破或成交额方向判断；替代方案是短期加速度排序，但更容易被短暂冲高主导。"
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
    abs_return = daily_return.abs()
    abs_sum60 = abs_return.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(60, min_periods=55).sum()
    )
    path_efficiency = ret60 / abs_sum60.replace(0.0, np.nan)
    positive_fraction20 = (
        daily_return.gt(0.0)
        .groupby(df["stock_code"], sort=False)
        .transform(lambda x: x.rolling(20, min_periods=18).mean())
    )
    positive_fraction60 = (
        daily_return.gt(0.0)
        .groupby(df["stock_code"], sort=False)
        .transform(lambda x: x.rolling(60, min_periods=55).mean())
    )
    return_vol20 = daily_return.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(20, min_periods=18).std()
    )
    return_vol60 = daily_return.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(60, min_periods=55).std()
    )
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["path_efficiency"] = path_efficiency
    out["positive_fraction20"] = positive_fraction20
    out["positive_fraction60"] = positive_fraction60
    out["return_vol20"] = return_vol20
    out["return_vol60"] = return_vol60

    by_date = out.groupby("trade_date", sort=False)
    out["rank_ret20"] = by_date["ret20"].rank(method="average", pct=True)
    out["rank_ret60"] = by_date["ret60"].rank(method="average", pct=True)
    out["rank_efficiency"] = by_date["path_efficiency"].rank(method="average", pct=True)
    out["rank_positive20"] = by_date["positive_fraction20"].rank(method="average", pct=True)
    out["rank_positive60"] = by_date["positive_fraction60"].rank(method="average", pct=True)
    # Reward sustained movement and directional consistency; lightly penalize unusually high recent noise.
    out["priority"] = (
        out["rank_ret20"] * 0.18
        + out["rank_ret60"] * 0.24
        + out["rank_efficiency"] * 0.26
        + out["rank_positive20"] * 0.14
        + out["rank_positive60"] * 0.18
        - (out["return_vol20"] / out["return_vol60"].replace(0.0, np.nan)).clip(0.0, 3.0) * 0.025
    )
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["ret20"] > 0.04)
        & (out["ret60"] > 0.10)
        & (out["path_efficiency"] > 0.18)
        & (out["positive_fraction20"] > 0.52)
        & (out["positive_fraction60"] > 0.51)
        & (out["ma20"] > out["ma60"])
        & (out["close"] > out["ma20"])
    ).fillna(False)
    sell = ((out["close"] < out["ma20"] * 0.975) | (out["ret20"] < -0.04) | (out["path_efficiency"] < -0.10)).fillna(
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
