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
    "name": "daily_multi_horizon_momentum",
    "hypothesis": "Stocks with positive multi-horizon momentum, an aligned moving-average trend, and prices near recent highs may sustain relative strength.",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": False,
    "market_rank_specs": [],
    "market_aggregate_specs": [],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {
    "strategy_type": "multi_horizon_momentum",
    "holding_period": "medium",
    "market": "A_share",
    "timeframe": "daily",
    "primary_signals": ["20_day_momentum", "60_day_momentum", "120_day_momentum", "trend"],
    "risk_profile": "trend_following",
}

STRATEGY_DESCRIPTION = {
    "entry": "Positive 20-, 60-, and 120-day returns, aligned 20/60-day moving averages, and a close near the prior 55-day high.",
    "exit": "Exit intent on a close below the 20-day average, a 20-day return below -10%, or a weakening medium-term trend.",
    "ranking": "Finite candidate priority combines 20-, 60-, and 120-day momentum with a 20-day volatility penalty.",
    "data_assumptions": "Uses daily OHLCV only. All rolling and lagged calculations are stock-local and causal; the prior-high window excludes the current session.",
    "portfolio": "The framework owns six-slot selection, execution, holdings, costs, and NAV under the configured slot_broker curve run.",
}

STRATEGY_LIMITS: dict[str, int] = {}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True).copy()
    grouped = out.groupby("stock_code", sort=False)
    close = pd.to_numeric(out["close"], errors="coerce")
    high = pd.to_numeric(out["high"], errors="coerce")
    ret_1 = grouped["close"].pct_change(1)

    out["momentum_20"] = grouped["close"].pct_change(20)
    out["momentum_60"] = grouped["close"].pct_change(60)
    out["momentum_120"] = grouped["close"].pct_change(120)
    out["ma_20"] = grouped["close"].transform(lambda values: values.rolling(20, min_periods=20).mean())
    out["ma_60"] = grouped["close"].transform(lambda values: values.rolling(60, min_periods=60).mean())
    out["volatility_20"] = ret_1.groupby(out["stock_code"], sort=False).transform(
        lambda values: values.rolling(20, min_periods=20).std(ddof=0)
    )
    out["prior_high_55"] = high.groupby(out["stock_code"], sort=False).transform(
        lambda values: values.shift(1).rolling(55, min_periods=55).max()
    )
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True).copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    mom20 = pd.to_numeric(out["momentum_20"], errors="coerce")
    mom60 = pd.to_numeric(out["momentum_60"], errors="coerce")
    mom120 = pd.to_numeric(out["momentum_120"], errors="coerce")
    ma20 = pd.to_numeric(out["ma_20"], errors="coerce")
    ma60 = pd.to_numeric(out["ma_60"], errors="coerce")
    prior_high = pd.to_numeric(out["prior_high_55"], errors="coerce")
    volatility = pd.to_numeric(out["volatility_20"], errors="coerce")

    history_ok = mom20.notna() & mom60.notna() & mom120.notna() & ma20.notna() & ma60.notna() & prior_high.notna()
    buy_cond = (
        history_ok
        & (mom20 > 0.0)
        & (mom60 >= 0.12)
        & (mom120 >= 0.20)
        & (close > ma20)
        & (ma20 > ma60)
        & (close >= prior_high * 0.90)
    ).fillna(False)

    sell_cond = (
        (close < ma20)
        | (mom20 < -0.10)
        | ((ma20 < ma60) & (mom60 < 0.0))
    ).fillna(False)

    priority = 0.20 * mom20 + 0.45 * mom60 + 0.35 * mom120 - 0.35 * volatility * np.sqrt(20.0)
    out["candidate_priority"] = priority.replace([np.inf, -np.inf], np.nan).fillna(-1.0e9).astype(float)
    out.loc[~buy_cond, "candidate_priority"] = -1.0e9
    return buy_cond.astype(bool), sell_cond.astype(bool), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
