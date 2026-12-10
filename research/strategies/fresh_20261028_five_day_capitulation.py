"""Neutral rule strategy scaffold generated for Codex authoring.

Registry version: 2.0
Selected capabilities: time_series_rules

Implement the strategy hooks, then use draft backtests for framework feedback.
Complete promotion metadata only before formal validation. Framework execution,
allocation, costs, tradability, portfolio state, and NAV remain outside this module.
Keep every indicator formula and strategy helper in this module. The loader
compiles ordinary panel hooks without extra graph wiring; feature results are
never reused across strategy owners.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    build_index_time_ok,
    compute_feature_batch,
    compute_signal_batch,
)
from strategies.api import build_board_time_ok as _build_board_time_ok

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "fresh_20261028_five_day_capitulation",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 5,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}


STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}


STRATEGY_DESCRIPTION = {
    "family": "five_day_capitulation_repair",
    "hypothesis": "A stock losing more than twenty-five percent over five sessions and still closing weakly may reflect multi-session liquidation. A bounded five-session response can capture relief after next-open entry without requiring a same-day bullish confirmation.",
    "information_roles": "Stock-local one/five-session returns describe current and accumulated liquidation. Closing-range position identifies continued pressure, while volume relative to its strictly prior twenty-session average excludes both absent trading and extreme activity. A causal event sequence counts five following observed sessions. Candidate priority prefers the stronger close per unit of relative activity among already-qualified capitulations. The first-positive confirmation alternative is a separate tested family.",
    "implementation": "Every indicator, event, age formula and helper is independently implemented in this module. No qualified strategy, other module, formula package, shared feature result or learned model is referenced. Framework code owns next-open fills, tradability, T+1, positions, costs and NAV.",
    "iteration": "The authoring retirement gate identified feature_engine being called in the signal stage. Move the unchanged stock formulas into the feature hook, preserve the actual input index, and let signals consume prepared values only. Earlier diagnostic event-screen returns are not qualification evidence, and results from the incorrect stage wiring are not retained as qualified. Recheck the real target with the unique global input, unchanged rule conditions, next-open/T+1 execution, costs and five slots.",
    "measurement": "20240101-20261028; project-global data/panel_cache/stock_daily.parquet only; original configured universe, legacy execution and enabled costs; next-open entry, signal-close/T+1 exit; 1x5 slots.",
    "required_targets": "Strict cumulative return >4.0, maximum drawdown <0.30, actual-segment win rate >0.60, actual-segment trade count >150 and slot product >4.",
}


STRATEGY_LIMITS = {}


def feature_engine(df: pd.DataFrame) -> pd.DataFrame:
    original_index = df.index
    df = df.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()
    grouped = df.groupby("stock_code", sort=False)
    stock = df["stock_code"]
    df["ret1"] = grouped["close"].pct_change(1, fill_method=None)
    df["ret5"] = grouped["close"].pct_change(5, fill_method=None)
    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["closing_strength"] = (df["close"] - df["low"]) / candle_range
    prior_volume = grouped["volume"].transform(lambda values: values.shift(1).rolling(20).mean())
    df["relative_volume"] = df["volume"] / prior_volume.replace(0, np.nan)
    event = (
        (df["ret5"] < -0.25)
        & df["ret1"].between(-0.15, -0.005)
        & (df["closing_strength"] < 0.35)
        & df["relative_volume"].between(0.5, 3.0)
    ).fillna(False)
    event_number = event.astype("int64").groupby(stock, sort=False).cumsum()
    df["capitulation_event"] = event
    df["event_number"] = event_number
    df["event_age"] = df.groupby([stock, event_number], sort=False).cumcount()
    return df.reindex(original_index)


def entry_exit_rules(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    buy = df["capitulation_event"].copy()
    sell = ((df["event_number"] > 0) & (df["event_age"] >= 5)).fillna(False)
    return buy & ~sell, sell


def priority_score(df: pd.DataFrame) -> pd.Series:
    score = df["closing_strength"] / df["relative_volume"].clip(lower=0.1)
    return score.replace([np.inf, -np.inf], np.nan).fillna(-1e9)


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy_cond, sell_cond = entry_exit_rules(out)
    out["candidate_priority"] = pd.to_numeric(priority_score(out), errors="coerce")
    return buy_cond, sell_cond, out


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    return feature_engine(df)


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=index_df.index, dtype=bool)


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=board_df.index, dtype=bool)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        strategy_meta=STRATEGY_META, build_index_timing_signal=build_index_timing_signal, stock_code=stock_code
    )


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _build_board_time_ok(
        strategy_meta=STRATEGY_META, build_board_timing_signal=build_board_timing_signal, board_code=board_code
    )


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)

    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)
