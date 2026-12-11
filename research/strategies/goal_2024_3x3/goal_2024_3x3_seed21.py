"""温和向上跳空获承接且收于日高附近时，参与趋势中的次日延续。"""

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
    "name": "supported_moderate_gap_continuation_seed21",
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
        "buy_logic": "识别前收盘至今开盘的温和正缺口，要求日内回撤后收盘仍上涨且靠近日高；以均线和中期收益过滤逆势缺口，并用当日及历史成交量相对强度排序。相较单纯突破，缺口在盘中被承接才视为供需改善信号；高开过大或量能极端时排除。"
    }
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    open_px = df["open"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)
    volume = df["volume"].astype(float)
    prev_close = grouped["close"].shift(1).astype(float)
    gap = open_px / prev_close - 1.0
    intraday_return = close / open_px - 1.0
    close_location = (close - low) / (high - low).replace(0.0, np.nan)
    low_hold = low / open_px - 1.0
    ret1 = close / prev_close - 1.0
    ret5 = close / grouped["close"].shift(5).astype(float) - 1.0
    ret20 = close / grouped["close"].shift(20).astype(float) - 1.0
    ma10 = grouped["close"].transform(lambda x: x.rolling(10, min_periods=10).mean())
    ma20 = grouped["close"].transform(lambda x: x.rolling(20, min_periods=20).mean())
    ma60 = grouped["close"].transform(lambda x: x.rolling(60, min_periods=60).mean())
    vol_mean20 = grouped["volume"].transform(lambda x: x.shift(1).rolling(20, min_periods=20).mean())
    vol_multiple = volume / vol_mean20.replace(0.0, np.nan)
    out["gap"] = gap
    out["intraday_return"] = intraday_return
    out["close_location"] = close_location
    out["low_hold"] = low_hold
    out["ret1"] = ret1
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["vol_multiple"] = vol_multiple
    by_date = out.groupby("trade_date", sort=False)
    out["rank_gap"] = by_date["gap"].rank(method="average", pct=True)
    out["rank_ret5"] = by_date["ret5"].rank(method="average", pct=True)
    out["rank_ret20"] = by_date["ret20"].rank(method="average", pct=True)
    out["rank_volume"] = by_date["vol_multiple"].rank(method="average", pct=True)
    out["priority"] = (
        out["rank_gap"] * 0.22
        + out["rank_ret5"] * 0.22
        + out["rank_ret20"] * 0.22
        + out["rank_volume"] * 0.14
        + out["close_location"] * 0.20
    )
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["gap"] >= 0.002)
        & (out["gap"] <= 0.012)
        & (out["intraday_return"] >= 0.003)
        & (out["intraday_return"] <= 0.035)
        & (out["close_location"] >= 0.82)
        & (out["low_hold"] > -0.025)
        & (out["vol_multiple"] >= 0.80)
        & (out["vol_multiple"] <= 2.2)
        & (out["ret5"] > 0.05)
        & (out["ret20"] > 0.12)
        & (out["ma10"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
    ).fillna(False)
    sell = ((out["close"] < out["ma10"] * 0.975) | (out["ret20"] < -0.08)).fillna(False)
    return buy.astype(bool), sell.astype(bool), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
