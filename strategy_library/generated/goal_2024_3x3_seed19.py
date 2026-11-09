"""价格成交额分布识别吸筹累积，并用趋势过滤寻找有效上攻。"""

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
    "name": "price_amount_accumulation_distribution_seed19",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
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
        "buy_logic": "以收盘位置乘成交额构造当日资金累积/派发压力，再用20日与5日累积压力占成交额比例观察吸筹持续性；过滤在下跌趋势中的正流入，并要求近期价格强势和放量。成交额单位为CNY千元，分子分母统一使用成交额，因此比例不依赖单位换算。替代方案是仅按涨跌日成交量差，成交额加权能降低高价股与低价股量纲差异。"
    }
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    amount = df["amount"].astype(float)
    volume = df["volume"].astype(float)
    bar_range = (high - low).replace(0.0, np.nan)
    close_location = ((2.0 * close - high - low) / bar_range).clip(-1.0, 1.0)
    money_flow = close_location * amount
    flow_sum20 = money_flow.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(20, min_periods=20).sum()
    )
    amount_sum20 = amount.groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(20, min_periods=20).sum())
    flow_sum5 = money_flow.groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(5, min_periods=5).sum())
    amount_sum5 = amount.groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(5, min_periods=5).sum())
    cmf20 = flow_sum20 / amount_sum20.replace(0.0, np.nan)
    cmf5 = flow_sum5 / amount_sum5.replace(0.0, np.nan)
    ret1 = close / grouped["close"].shift(1).astype(float) - 1.0
    ret5 = close / grouped["close"].shift(5).astype(float) - 1.0
    ret20 = close / grouped["close"].shift(20).astype(float) - 1.0
    ma10 = grouped["close"].transform(lambda x: x.rolling(10, min_periods=10).mean())
    ma20 = grouped["close"].transform(lambda x: x.rolling(20, min_periods=20).mean())
    amount_mean20 = amount.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.shift(1).rolling(20, min_periods=20).mean()
    )
    volume_mean20 = volume.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.shift(1).rolling(20, min_periods=20).mean()
    )
    amount_multiple = amount / amount_mean20.replace(0.0, np.nan)
    volume_multiple = volume / volume_mean20.replace(0.0, np.nan)
    cmf_change = cmf5 - cmf20

    out["close_location"] = close_location
    out["cmf20"] = cmf20
    out["cmf5"] = cmf5
    out["cmf_change"] = cmf_change
    out["ret1"] = ret1
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["amount_multiple"] = amount_multiple
    out["volume_multiple"] = volume_multiple

    # Same-date percentile scoring limits the influence of outliers while preserving cross-sectional ordering.
    by_date = out.groupby("trade_date", sort=False)
    out["rank_cmf20"] = by_date["cmf20"].rank(method="average", pct=True)
    out["rank_cmf_change"] = by_date["cmf_change"].rank(method="average", pct=True)
    out["rank_ret5"] = by_date["ret5"].rank(method="average", pct=True)
    out["rank_ret20"] = by_date["ret20"].rank(method="average", pct=True)
    out["rank_amount"] = by_date["amount_multiple"].rank(method="average", pct=True)
    out["priority"] = (
        out["rank_cmf20"] * 0.28
        + out["rank_cmf_change"] * 0.25
        + out["rank_ret5"] * 0.17
        + out["rank_ret20"] * 0.17
        + out["rank_amount"] * 0.13
    )
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["cmf20"] > 0.08)
        & (out["cmf5"] > out["cmf20"])
        & (out["cmf_change"] > 0.03)
        & (out["close_location"] > 0.30)
        & (out["amount_multiple"] > 1.20)
        & (out["volume_multiple"] > 1.10)
        & (out["ret5"] > 0.02)
        & (out["ret20"] > 0.04)
        & (out["close"] > out["ma10"])
        & (out["ma10"] > out["ma20"])
    ).fillna(False)
    sell = ((out["close"] < out["ma10"] * 0.97) | (out["cmf5"] < -0.10) | (out["ret20"] < -0.08)).fillna(False)
    return buy.astype(bool), sell.astype(bool), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
