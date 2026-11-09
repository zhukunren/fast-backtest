"""成交额吸收后确认延续：窄幅承接后，以短期相对强度选择再启动个股。"""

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
    "feature_scope": "stock",
    "name": "amount_absorption_confirmed_continuation_seed02",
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
        "buy_logic": "筛选成交额高于自身均值但振幅受控的吸收日，等待随后价格重新站上短期趋势并出现量价确认；以多周期收益、吸收质量和成交额相对强度排序。相较直接突破，延后一天确认以减少冲高回落，但可能错过快速主升。"
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    groups = df.groupby("stock_code", sort=False)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    amount = df["amount"].astype(float)
    prev_close = groups["close"].shift(1).astype(float)
    ret1 = close / prev_close - 1.0
    ret5 = close / groups["close"].shift(5).astype(float) - 1.0
    ret20 = close / groups["close"].shift(20).astype(float) - 1.0
    ma10 = groups["close"].transform(lambda x: x.rolling(10, min_periods=10).mean())
    ma20 = groups["close"].transform(lambda x: x.rolling(20, min_periods=20).mean())
    amt_mean20 = groups["amount"].transform(lambda x: x.rolling(20, min_periods=20).mean())
    amt_ratio = amount / amt_mean20.replace(0.0, np.nan)
    range_pct = (high - low) / prev_close.replace(0.0, np.nan)
    close_location = (close - low) / (high - low).replace(0.0, np.nan)
    # 前一日吸收：相对成交额放大、下跌幅度有限、收盘处于日内区间上部。
    absorb = groups["amount"].shift(1).astype(float) / groups["amount"].transform(
        lambda x: x.shift(1).rolling(20, min_periods=20).mean()
    ).replace(0.0, np.nan)
    prev_ret = groups["close"].shift(1).astype(float) / groups["close"].shift(2).astype(float) - 1.0
    prev_range = (groups["high"].shift(1).astype(float) - groups["low"].shift(1).astype(float)) / groups["close"].shift(
        2
    ).astype(float)
    prev_loc = (groups["close"].shift(1).astype(float) - groups["low"].shift(1).astype(float)) / (
        groups["high"].shift(1).astype(float) - groups["low"].shift(1).astype(float)
    ).replace(0.0, np.nan)
    prev_high = groups["high"].shift(1).astype(float)
    out["ret1"] = ret1
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["amt_ratio"] = amt_ratio
    out["range_pct"] = range_pct
    out["close_location"] = close_location
    out["absorb_ratio"] = absorb
    out["prev_ret"] = prev_ret
    out["prev_range"] = prev_range
    out["prev_loc"] = prev_loc
    out["prev_high"] = prev_high
    out["priority"] = (
        ret5 * 0.40
        + ret20 * 0.25
        + np.log(amt_ratio.clip(lower=0.01)) * 0.08
        + np.log(absorb.clip(lower=0.01)) * 0.12
        + close_location * 0.10
        - range_pct.clip(lower=0.0) * 0.05
    )
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["absorb_ratio"] >= 1.5)
        & (out["prev_ret"] > 0.005)
        & (out["prev_range"] < 0.075)
        & (out["prev_loc"] >= 0.65)
        & (out["amt_ratio"] >= 1.0)
        & (out["ret1"] > 0.015)
        & (out["close"] > out["prev_high"])
        & (out["close"] > out["ma10"])
        & (out["ma10"] > out["ma20"])
        & (out["ret5"] > 0.025)
        & (out["ret20"] > 0.04)
    ).fillna(False)
    sell = ((out["close"] < out["ma20"] * 0.96) | (out["ret20"] < -0.16)).fillna(False)
    return buy.astype(bool), sell.astype(bool), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
