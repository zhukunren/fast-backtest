"""Strong-breadth gap-up continuation confirmed by lagged net main-fund flows."""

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
    "name": "goal_2024_3x3_seed56",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "net_mf_amount",
    ],
    "price_columns": ["amount", "net_mf_amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "During broad risk-on conditions, gap-up trend leaders that close strongly and show positive or improving prior-session net main-fund flow relative to turnover have a higher chance of continuation.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Gap-up continuation gated by broad participation, rising medium-term trends, and lagged capital-flow confirmation. `net_mf_amount` is CNY ten-thousands and `amount` is CNY thousands, so the ratio converts the former by multiplying by ten; both flow and turnover observations are lagged one trading session because same-day availability time is unspecified.",
        "buy_logic": "Require strong breadth and an established rising trend, a moderate gap-up with the close holding above the open near the day's high, and positive or improving three-to-five-session net main-fund flow ratio computed only from prior sessions.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    open_ = pd.to_numeric(df["open"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    amount_thousand = pd.to_numeric(df["amount"], errors="coerce")
    net_flow_ten_thousand = pd.to_numeric(df["net_mf_amount"], errors="coerce")
    prior_close = by["close"].shift(1).astype(float)
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(20).rolling(120, min_periods=90).mean())
    ret1 = by["close"].pct_change()
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    volume_mean = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())

    # The field catalog defines net_mf_amount in CNY ten-thousands and amount in
    # CNY thousands. Convert to a common CNY-thousand basis before division.
    same_day_flow_ratio = (net_flow_ten_thousand * 10.0) / amount_thousand.where(amount_thousand > 0)
    lagged_flow_ratio = same_day_flow_ratio.groupby(df["stock_code"], sort=False).shift(1)
    flow3_sum = lagged_flow_ratio.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(3, min_periods=3).sum()
    )
    flow5_sum = lagged_flow_ratio.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(5, min_periods=5).sum()
    )
    flow5_prev_sum = flow5_sum.groupby(df["stock_code"], sort=False).shift(3)
    above20 = (close > ma20).where(ma20.notna())
    breadth20_by_date = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    breadth20 = df["trade_date"].map(breadth20_by_date)
    range_ = (high - low).replace(0, np.nan)
    out["prior_close"] = prior_close
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["ma60_lag"] = ma60_lag
    out["ma120_lag"] = ma120_lag
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["gap_return"] = open_ / prior_close.replace(0, np.nan) - 1
    out["close_vs_prior"] = close / prior_close.replace(0, np.nan) - 1
    out["close_location"] = (close - low) / range_
    out["volume_ratio"] = volume / volume_mean.replace(0, np.nan)
    out["breadth20"] = breadth20
    out["lagged_flow_ratio"] = lagged_flow_ratio
    out["flow3_sum"] = flow3_sum
    out["flow5_sum"] = flow5_sum
    out["flow5_prev_sum"] = flow5_prev_sum
    out["flow_ratio_rank"] = flow3_sum.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    out["flow_ratio_improvement"] = flow5_sum - flow5_prev_sum
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    broad = out["breadth20"] > 0.56
    trend = (
        (out["close"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.015)
        & (out["ma120"] > out["ma120_lag"])
        & (out["ret60"] > 0.08)
    )
    gap_up_strong_close = (
        out["gap_return"].between(0.01, 0.055)
        & (out["close"] > out["open"])
        & (out["close_vs_prior"] > 0.02)
        & (out["close_location"] > 0.78)
    )
    flow_positive_or_improving = (out["flow3_sum"] > 0.015) | (
        (out["flow5_sum"] > -0.025) & (out["flow_ratio_improvement"] > 0.02)
    )
    flow_confirmed = flow_positive_or_improving & (out["flow_ratio_rank"] > 0.55)
    buy = broad & trend & gap_up_strong_close & flow_confirmed & out["volume_ratio"].between(0.8, 4.0)
    sell = (out["close"] < out["ma20"] * 0.96) | ((out["close"] < out["ma60"]) & (out["ret20"] < -0.035))
    out["candidate_priority"] = (
        out["ret60"].clip(-0.2, 0.7).fillna(-1) * 0.25
        + out["ret20"].clip(-0.2, 0.4).fillna(-1) * 0.2
        + out["breadth20"].fillna(0) * 0.14
        + out["close_location"].fillna(0) * 0.12
        + out["flow3_sum"].clip(-0.2, 0.4).fillna(-1) * 0.2
        + out["flow_ratio_rank"].fillna(0) * 0.09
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
