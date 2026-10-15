from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    apply_guardrails,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "daily_trend_momentum",
    "hypothesis": "Multi-horizon positive momentum and fresh breakouts may persist when market trend breadth is supportive.",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "universe_assumption": {
        "source": "runtime",
        "locked": False,
        "notes": "Uses the configured runtime universe without selecting symbols in strategy code.",
    },
    "expected_market_regimes": ["uptrend", "broad recovery"],
    "validation": {
        "train_period": ["2024-01-01", "2025-12-31"],
        "test_period": ["2026-01-01", "2026-10-13"],
    },
    "sort_spec": ["-momentum_priority", "-momentum_60"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": True,
    "market_rank_specs": [],
    "market_aggregate_specs": [
        {"source_col": "mf_trend_ok", "output_col": "market_trend_breadth", "agg": "mean"},
        {"source_col": "mf_return_1", "output_col": "market_mean_return_1", "agg": "mean"},
    ],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {
        "enable_nv": False,
        "enable_dd": True,
        "warn_dd": -0.10,
        "danger_dd": -0.20,
        "lock_dd": -0.30,
        "dd_ratios": [1.0, 0.8, 0.5, 0.3],
    },
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "holding_period": "medium",
    "market": "A_share",
    "timeframe": "daily",
    "primary_signals": ["momentum", "trend", "breakout", "market_breadth"],
    "risk_profile": "trend_following",
}

STRATEGY_DESCRIPTION = {
    "entry": "Require positive 20-, 60-, and 120-session momentum, close above 20- and 50-session averages, a close above the prior 20-session high, market trend breadth of at least 45%, and market mean daily return of at least -1.5%.",
    "exit": "Exit intent is produced below the 20-session average, below -8% 20-session momentum, or after a 12% drawdown from the rolling 20-session highest close.",
    "ranking": "Candidates are ordered by a finite weighted combination of 20-, 60-, and 120-session momentum, then 60-session momentum.",
    "risk": "The declared drawdown overlay scales framework-managed new exposure. Signals use only current and past daily bars; execution and portfolio state remain framework-owned.",
}
STRATEGY_LIMITS: dict[str, int] = {}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()
    grouped = out.groupby("stock_code", sort=False)
    close = pd.to_numeric(out["close"], errors="coerce")
    high = pd.to_numeric(out["high"], errors="coerce")

    out["momentum_20"] = grouped["close"].pct_change(20)
    out["momentum_60"] = grouped["close"].pct_change(60)
    out["momentum_120"] = grouped["close"].pct_change(120)
    out["ma_20"] = grouped["close"].transform(
        lambda values: values.rolling(20, min_periods=20).mean()
    )
    out["ma_50"] = grouped["close"].transform(
        lambda values: values.rolling(50, min_periods=50).mean()
    )
    out["prior_high_20"] = grouped["high"].transform(
        lambda values: values.shift(1).rolling(20, min_periods=20).max()
    )
    out["rolling_high_close_20"] = grouped["close"].transform(
        lambda values: values.rolling(20, min_periods=20).max()
    )
    out["drawdown_from_high_20"] = (close / out["rolling_high_close_20"] - 1.0).replace(
        [np.inf, -np.inf], np.nan
    )
    out["mf_return_1"] = grouped["close"].pct_change(1)
    out["mf_trend_ok"] = (close > out["ma_50"]).fillna(False).astype(float)
    return out.sort_index(kind="mergesort")


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    momentum_20 = pd.to_numeric(out["momentum_20"], errors="coerce")
    momentum_60 = pd.to_numeric(out["momentum_60"], errors="coerce")
    momentum_120 = pd.to_numeric(out["momentum_120"], errors="coerce")
    ma_20 = pd.to_numeric(out["ma_20"], errors="coerce")
    ma_50 = pd.to_numeric(out["ma_50"], errors="coerce")
    prior_high_20 = pd.to_numeric(out["prior_high_20"], errors="coerce")
    drawdown = pd.to_numeric(out["drawdown_from_high_20"], errors="coerce")
    close = pd.to_numeric(out["close"], errors="coerce")
    market_breadth = pd.to_numeric(out["market_trend_breadth"], errors="coerce")
    market_return = pd.to_numeric(out["market_mean_return_1"], errors="coerce")

    history_ok = (
        momentum_20.notna()
        & momentum_60.notna()
        & momentum_120.notna()
        & ma_20.notna()
        & ma_50.notna()
        & prior_high_20.notna()
        & drawdown.notna()
        & market_breadth.notna()
        & market_return.notna()
    )
    buy_cond = (
        history_ok
        & (momentum_20 > 0.0)
        & (momentum_60 > 0.0)
        & (momentum_120 > 0.0)
        & (close > ma_20)
        & (close > ma_50)
        & (close > prior_high_20)
        & (market_breadth >= 0.45)
        & (market_return >= -0.015)
    ).fillna(False)
    sell_cond = (
        (close < ma_20)
        | (momentum_20 < -0.08)
        | (drawdown < -0.12)
    ).fillna(False)

    priority = 0.20 * momentum_20 + 0.35 * momentum_60 + 0.45 * momentum_120
    out["momentum_priority"] = (
        priority.replace([np.inf, -np.inf], np.nan).fillna(-1.0e9).astype(float)
    )
    out.loc[~buy_cond, "momentum_priority"] = -1.0e9
    return apply_guardrails(out, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel, _compute_panel_features, strategy_meta=self.STRATEGY_META
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="daily_trend_momentum",
    input_names=("high", "close"),
    output_names=(
        "momentum_20",
        "momentum_60",
        "momentum_120",
        "ma_20",
        "ma_50",
        "prior_high_20",
        "rolling_high_close_20",
        "drawdown_from_high_20",
        "mf_return_1",
        "mf_trend_ok",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
