"""捕捉由常规交易时段价格推进、而非隔夜跳空贡献的持续需求。"""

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
    "name": "intraday_session_strength_seed116",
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
        "buy_logic": "将每日开盘至收盘收益与前收盘至今开盘收益分开，选择近期正收益主要由常规交易时段贡献、并在多数交易日保持日内上涨的个股；均线趋势作方向过滤，日内收益一致性与中期日内累积收益用于截面排序。该设计不把隔夜跳空当成买入动力，替代方案是直接使用 close-to-close 动量，但那无法区分隔夜与日内贡献。"
    }
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    open_px = df["open"].astype(float)
    close = df["close"].astype(float)
    prev_close = grouped["close"].shift(1).astype(float)
    intraday_ret = close / open_px.replace(0.0, np.nan) - 1.0
    overnight_ret = open_px / prev_close.replace(0.0, np.nan) - 1.0
    close_ret = close / prev_close.replace(0.0, np.nan) - 1.0
    intraday_sum5 = intraday_ret.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(5, min_periods=5).sum()
    )
    intraday_sum20 = intraday_ret.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(20, min_periods=18).sum()
    )
    intraday_sum60 = intraday_ret.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(60, min_periods=55).sum()
    )
    overnight_sum20 = overnight_ret.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(20, min_periods=18).sum()
    )
    total_sum20 = close_ret.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(20, min_periods=18).sum()
    )
    intraday_positive_share20 = (
        intraday_ret.gt(0.0)
        .groupby(df["stock_code"], sort=False)
        .transform(lambda x: x.rolling(20, min_periods=18).mean())
    )
    intraday_positive_share60 = (
        intraday_ret.gt(0.0)
        .groupby(df["stock_code"], sort=False)
        .transform(lambda x: x.rolling(60, min_periods=55).mean())
    )
    intraday_abs_sum20 = (
        intraday_ret.abs()
        .groupby(df["stock_code"], sort=False)
        .transform(lambda x: x.rolling(20, min_periods=18).sum())
    )
    intraday_efficiency20 = intraday_sum20 / intraday_abs_sum20.replace(0.0, np.nan)
    ma20 = grouped["close"].transform(lambda x: x.rolling(20, min_periods=20).mean())
    ma60 = grouped["close"].transform(lambda x: x.rolling(60, min_periods=60).mean())
    overnight_share = overnight_sum20.abs() / (intraday_sum20.abs() + overnight_sum20.abs()).replace(0.0, np.nan)

    out["intraday_sum5"] = intraday_sum5
    out["intraday_sum20"] = intraday_sum20
    out["intraday_sum60"] = intraday_sum60
    out["overnight_sum20"] = overnight_sum20
    out["total_sum20"] = total_sum20
    out["intraday_positive_share20"] = intraday_positive_share20
    out["intraday_positive_share60"] = intraday_positive_share60
    out["intraday_efficiency20"] = intraday_efficiency20
    out["overnight_share"] = overnight_share
    out["ma20"] = ma20
    out["ma60"] = ma60

    by_date = out.groupby("trade_date", sort=False)
    out["rank_intraday20"] = by_date["intraday_sum20"].rank(method="average", pct=True)
    out["rank_intraday60"] = by_date["intraday_sum60"].rank(method="average", pct=True)
    out["rank_consistency"] = by_date["intraday_positive_share20"].rank(method="average", pct=True)
    out["rank_efficiency"] = by_date["intraday_efficiency20"].rank(method="average", pct=True)
    out["rank_overnight_independence"] = by_date["overnight_share"].rank(method="average", ascending=False, pct=True)
    out["priority"] = (
        out["rank_intraday20"] * 0.25
        + out["rank_intraday60"] * 0.25
        + out["rank_consistency"] * 0.20
        + out["rank_efficiency"] * 0.20
        + out["rank_overnight_independence"] * 0.10
    )
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["intraday_sum20"] > 0.12)
        & (out["intraday_sum60"] > 0.25)
        & (out["intraday_positive_share20"] > 0.60)
        & (out["intraday_positive_share60"] > 0.56)
        & (out["intraday_efficiency20"] > 0.20)
        & (out["overnight_sum20"].abs() < out["intraday_sum20"] * 0.50)
        & (out["total_sum20"] > 0.02)
        & (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
    ).fillna(False)
    sell = (
        (out["close"] < out["ma20"] * 0.97) | (out["intraday_sum20"] < -0.02) | (out["total_sum20"] < -0.08)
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
