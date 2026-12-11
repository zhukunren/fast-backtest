"""Neutral panel strategy scaffold generated for Codex authoring.

Registry version: 2.0
Selected capabilities: panel_features, panel_signals, time_series_rules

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
    "name": "fresh_20261028_multiday_capitulation",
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
    "family": "multiday_capitulation_first_recovery",
    "hypothesis": "After at least two prior negative sessions and a three-session loss greater than twelve percent, the first modest positive session with a positive body and upper-range close may confirm a multi-session relief move.",
    "information_roles": "Stock-local one- and three-session returns describe the prior liquidation. Two lagged daily returns require consecutive prior declines. Current gain, positive body and closing-range position confirm the first observed recovery. A causal per-stock confirmation sequence retains the known confirmation close and event age; price reaching three percent above that close defines repair, with a fifteen-session timeout. Candidate order prefers a strong close with a smaller already-realized current gain. A direct five-day capitulation entry and fixed five-session holding were tested alternatives.",
    "implementation": "All indicators, event state, age formulas and helpers are independently defined in this module. No qualified strategy source, other module, shared derived feature or result is read. No model or learned score is fitted. Framework code alone owns next-open fills, T+1, tradability, costs, holdings and NAV.",
    "iteration": "Fifteen-session event separation raised return to 20.28% while retaining 63.41% wins and 287 trades, but drawdown remained 41.88%. Test a confirmation-event failure boundary at thirteen percent below the known confirmation close, plus a new one-day loss below ten percent, active only after the confirmation day. A read-only path check around this boundary retained roughly 63% positive outcomes and improved average payoff on the observed executable sample, but it is not formal evidence. Tighter failure can reduce the left tail and holding time, or stop eventual recoveries and lower the strict win-rate margin. Entry, target, timeout, ranking, costs and five slots remain unchanged.",
    "measurement": "20240101-20261027; frozen complete local stock panel through 20261027, original configured universe, legacy engine, enabled costs, next-open entry and signal-close/T+1 execution; 1x5 slots.",
    "required_targets": "Strict cumulative return >4.0, maximum drawdown <0.30, actual-segment win rate >0.60, actual-segment trade count >150 and slot product >4.",
}


STRATEGY_LIMITS = {}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()
    stock = out["stock_code"]
    g = out.groupby("stock_code", sort=False)
    out["ret1"] = g["close"].pct_change(1, fill_method=None)
    out["ret3"] = g["close"].pct_change(3, fill_method=None)
    out["prior_ret1"] = out["ret1"].groupby(stock, sort=False).shift(1)
    out["prior_ret2"] = out["ret1"].groupby(stock, sort=False).shift(2)
    out["session_body"] = out["close"] / out["open"] - 1
    candle_range = (out["high"] - out["low"]).replace(0, np.nan)
    out["closing_strength"] = (out["close"] - out["low"]) / candle_range
    raw_confirmation = (
        out["prior_ret1"].lt(0)
        & out["prior_ret2"].lt(0)
        & out["ret3"].lt(-0.12)
        & out["ret1"].between(0.005, 0.05)
        & out["session_body"].gt(0)
        & out["closing_strength"].gt(0.65)
    ).fillna(False)
    recent_confirmation = (
        raw_confirmation.astype("float64")
        .groupby(stock, sort=False)
        .transform(lambda values: values.shift(1).rolling(15, min_periods=1).max())
        .fillna(0)
    )
    confirmation = raw_confirmation & recent_confirmation.eq(0)
    confirmation_number = confirmation.astype("int64").groupby(stock, sort=False).cumsum()
    out["recovery_confirmation"] = confirmation
    out["confirmation_number"] = confirmation_number
    out["confirmation_age"] = out.groupby([stock, confirmation_number], sort=False).cumcount()
    out["confirmation_close"] = out["close"].where(confirmation).groupby(stock, sort=False).ffill()
    return out.reindex(df.index)


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = out["recovery_confirmation"].copy()
    repaired = out["close"] >= out["confirmation_close"] * 1.03
    timed_out = (out["confirmation_number"] > 0) & (out["confirmation_age"] >= 15)
    failed = (out["confirmation_age"] > 0) & ((out["close"] < out["confirmation_close"] * 0.87) | (out["ret1"] < -0.10))
    sell = (repaired | timed_out | failed).fillna(False)
    buy &= ~sell
    score = out["closing_strength"] - out["ret1"]
    out["candidate_priority"] = score.replace([np.inf, -np.inf], np.nan).fillna(-1e9)
    return buy, sell, out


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
