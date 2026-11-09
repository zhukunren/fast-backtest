"""Long-base breakout with volume confirmation."""

from __future__ import annotations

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
    "name": "goal_2024_3x3_seed106",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_META["hypothesis"] = (
    "A close above a long, narrow trading base with moderate volume expansion may begin a durable repricing leg."
)
STRATEGY_META["universe_assumption"] = {"source": "runtime"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Trade first upward exits from long, narrow price bases, filtering for established liquidity and moderate trend extension.",
        "buy_logic": "Require a 60-session high break after a compressed 60-session range, with close strength and volume above its trailing average.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    out["prior_high60"] = grouped["high"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).max())
    out["prior_low60"] = grouped["low"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).min())
    out["range60_pct"] = (out["prior_high60"] - out["prior_low60"]) / close.replace(0, pd.NA)
    out["vol_ratio"] = volume / grouped["volume"].transform(
        lambda s: s.shift(1).rolling(20, min_periods=15).mean()
    ).replace(0, pd.NA)
    out["close_location"] = (close - low) / (high - low).replace(0, pd.NA)
    out["ma20"] = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    out["ma60"] = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    out["ma120"] = grouped["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    out["ret20"] = grouped["close"].pct_change(20)
    out["ret60"] = grouped["close"].pct_change(60)
    out["breakout_pct"] = close / out["prior_high60"] - 1.0
    breakout_event = (close > out["prior_high60"]) & (out["range60_pct"] <= 0.34)
    out["prior_breakout_event"] = breakout_event.groupby(df["stock_code"], sort=False).shift(1).fillna(False)
    out["breakout_pivot"] = out.groupby("stock_code", sort=False, observed=True)["prior_high60"].shift(1)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    base = out["range60_pct"].between(0.12, 0.48)
    breakout_retest = out["close"] > out["prior_high60"]
    trend = (out["ma20"] > out["ma60"]) & (out["ma60"] > out["ma120"] * 0.97)
    not_extended = out["ret20"].between(-0.02, 0.22)
    buy = (
        base
        & breakout_retest
        & trend
        & not_extended
        & (out["close_location"] >= 0.72)
        & out["vol_ratio"].between(1.15, 3.5)
    )
    sell = (out["close"] < out["ma20"] * 0.97) | (out["close"] < out["prior_high60"] * 0.94)
    out["candidate_priority"] = (
        out["breakout_pct"].clip(-0.05, 0.15).fillna(-0.05) * 2.0
        + out["ret60"].clip(-0.2, 0.8).fillna(-0.2) * 0.25
        + out["vol_ratio"].clip(upper=3.0).fillna(0.0) * 0.08
        + out["close_location"].fillna(0.0) * 0.1
    )
    return buy.fillna(False), sell.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
