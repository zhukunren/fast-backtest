"""Independent causal growth-board pullback strategy; no qualified-strategy source used."""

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
    "name": "cloud_growth_reversion_3x3",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-priority", "-tie_momentum"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "Quiet-volume pauses in established growth-board trends, confirmed by broad participation or improving market breadth, may precede further appreciation. Cross-sectional prior momentum ranks avoid extreme raw-factor scale dominance.",
    "alternative": "A stock-local episode gate is an alternative for limiting repeated entry intentions; tested variants did not meet all objectives. No portfolio-slot labels or future returns are used in selection.",
    "data": "Raw OHLCV from official TuShare, historical delisted symbols included where supplied; no trained model or future data.",
}


def _features(df):
    out = df[["trade_date", "stock_code"]].copy()
    g = df.groupby("stock_code", sort=False)
    c = df["close"]
    v = df["volume"]
    for n in [1, 3, 5, 10, 20, 60]:
        out[f"r{n}"] = g["close"].pct_change(n, fill_method=None)
    for n in [5, 10, 20, 60, 120]:
        out[f"m{n}"] = g["close"].transform(lambda s: s.rolling(n, min_periods=n).mean())
    out["v20"] = g["volume"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    out["h20"] = g["close"].transform(lambda x: x.shift(1).rolling(20, min_periods=20).max())
    delta = g["close"].diff()
    gain = (
        delta.clip(lower=0)
        .groupby(df.stock_code, sort=False)
        .transform(lambda x: x.ewm(alpha=0.5, adjust=False, min_periods=3).mean())
    )
    loss = (
        (-delta.clip(upper=0))
        .groupby(df.stock_code, sort=False)
        .transform(lambda x: x.ewm(alpha=0.5, adjust=False, min_periods=3).mean())
    )
    out["rsi2"] = 100 * gain / (gain + loss).replace(0, np.nan)
    out["age"] = g.cumcount() + 1
    out["breadth"] = (c > out["m20"]).groupby(df.trade_date, sort=False).transform("mean")
    out["market_r1"] = out["r1"].groupby(df.trade_date, sort=False).transform("median")
    out["breadth60"] = (c > out["m60"]).groupby(df.trade_date, sort=False).transform("mean")
    breadth_delta = out.groupby("trade_date", sort=True)[["breadth", "breadth60"]].first().diff(5)
    out["breadth_change5"] = out.trade_date.map(breadth_delta.breadth)
    out["breadth60_change5"] = out.trade_date.map(breadth_delta.breadth60)
    out["mom7rank"] = ((1 + out.r10) / (1 + out.r3) - 1).groupby(df.trade_date, sort=False).rank(pct=True)
    out["r60rank"] = out.r60.groupby(df.trade_date, sort=False).rank(pct=True)
    out["vrank"] = (v / out.v20).groupby(df.trade_date, sort=False).rank(pct=True)
    out["r20rank"] = out["r20"].groupby(df.trade_date, sort=False).rank(pct=True)
    out["position"] = (c - df.low) / (df.high - df.low).replace(0, np.nan)
    return out


def _signals(df):
    out = df.copy()
    c = out.close
    buy = (
        (out.age >= 120)
        & (c > out.m20)
        & (c > out.m120)
        & (out.m20 > out.m60)
        & (out.r10 > 0.10)
        & (out.r1 > -0.02)
        & (out.r1 < 0.02)
        & (out.r3 > -0.025)
        & (
            (out.breadth > 0.60)
            | ((out.breadth > 0.45) & (out.breadth_change5 > 0.15) & (out.breadth60_change5 > 0) & (out.market_r1 > 0))
        )
        & (out.volume < out.v20 * 0.9)
        & (out.volume > out.v20 * 0.20)
        & (c < out.m20 * 1.3)
    )
    sell = (out.r1 > 0.05) | (c < out.m20 * 0.96)
    out["tie_momentum"] = ((1 + out.r10) / (1 + out.r3) - 1).fillna(0)
    out["priority"] = (out.mom7rank * 0.5 + out.r60rank * 0.5).fillna(0)
    return buy.fillna(False), sell.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
