"""Two-event growth-board strategy with capital-efficient causal exits."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    apply_guardrails,
    build_index_time_ok,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
)
from strategies.api import build_board_time_ok as _build_board_time_ok

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "web_a81dcf905af94c89b472c146e056f4c9",
    "hypothesis": "Controlled STAR breakouts and 301 low-base turns can compound across complementary market "
    "states when each event family keeps its empirically strongest finite exit horizon.",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "universe_assumption": {
        "source": "runtime",
        "locked": False,
        "notes": "The fixed runtime universe contains 300, 301, and 688 growth-board stocks.",
    },
    "validation": {"research_period": ["2024-01-01", "2026-10-29"]},
    "expected_market_regimes": ["broad_risk_on", "growth_momentum", "early_recovery"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {
        "enable_nv": False,
        "enable_dd": True,
        "warn_dd": -0.15,
        "danger_dd": -0.22,
        "lock_dd": -0.28,
        "dd_ratios": [1.0, 0.8, 0.4, 0.0],
    },
    "cross_section_specs": [
        {
            "source_col": "positive_day_source",
            "output_col": "market_positive_day_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "positive_20_source",
            "output_col": "market_positive_20_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "market_return_source",
            "output_col": "market_average_return_1",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
    ],
}

STRATEGY_SEMANTICS = {
    "strategy_type": "multi_event_cross_sectional",
    "holding_period": "adaptive_two_to_ten_signal_days",
    "market": "A_share_growth_boards",
    "timeframe": "daily",
    "primary_signals": ["controlled_breakout", "low_base_turn", "market_breadth"],
    "risk_profile": "aggressive_adaptive_horizon",
}

STRATEGY_DESCRIPTION = {
    "entry": (
        "Prioritize controlled sub-20-CNY STAR breakouts, then fill unused capacity with 301 low-base turns when "
        "their corresponding market-state gates pass."
    ),
    "exit": "Each event family has its own causal profit checkpoints and a finite final holding horizon.",
    "ranking": "A branch bonus preserves event priority, followed by a finite branch-specific momentum score.",
    "risk": "The engine progressively scales new exposure at 15%, 22%, and 28% portfolio drawdown states.",
}

STRATEGY_LIMITS: dict[str, int] = {}


def _event_lag(event: pd.Series, stock_code: pd.Series, periods: int) -> pd.Series:
    return event.groupby(stock_code, sort=False).shift(periods).fillna(False).astype(bool)


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    """Build compact event, exit, priority, and market-source features."""
    grouped = df.groupby("stock_code", sort=False)
    ret_1 = grouped["close"].pct_change(1, fill_method=None)
    ret_3 = grouped["close"].pct_change(3, fill_method=None)
    ret_4 = grouped["close"].pct_change(4, fill_method=None)
    ret_5 = grouped["close"].pct_change(5, fill_method=None)
    ret_6 = grouped["close"].pct_change(6, fill_method=None)
    ret_10 = grouped["close"].pct_change(10, fill_method=None)
    ret_20 = grouped["close"].pct_change(20, fill_method=None)
    ret_60 = grouped["close"].pct_change(60, fill_method=None)

    high_20 = grouped["high"].rolling(20, min_periods=20).max().reset_index(level=0, drop=True)
    high_position_20 = (df["close"] / high_20 - 1.0).replace([np.inf, -np.inf], np.nan)
    del high_20
    volume_ma_10 = grouped["volume"].rolling(10, min_periods=10).mean().reset_index(level=0, drop=True)
    volume_ratio_10 = (df["volume"] / volume_ma_10).replace([np.inf, -np.inf], np.nan)
    del volume_ma_10
    daily_span = (df["high"] - df["low"]).replace(0.0, np.nan)
    close_location = ((df["close"] - df["low"]) / daily_span).replace([np.inf, -np.inf], np.nan)
    intraday_range = (daily_span / df["close"]).replace([np.inf, -np.inf], np.nan)
    del daily_span

    moderate_raw_event = (
        df["stock_code"].str.startswith("688", na=False)
        & df["close"].lt(20.0)
        & ret_20.gt(0.04)
        & ret_60.gt(0.05)
        & ret_1.between(0.01, 0.065)
        & close_location.gt(0.72)
        & high_position_20.gt(-0.025)
    ).fillna(False)
    moderate_event = moderate_raw_event
    low_base_event = (
        df["stock_code"].str.startswith("301", na=False)
        & df["close"].lt(15.0)
        & ret_20.between(-0.12, 0.05)
        & ret_60.lt(0.10)
        & ret_3.gt(0.04)
        & ret_1.gt(0.015)
        & close_location.gt(0.70)
        & volume_ratio_10.gt(1.10)
    ).fillna(False)
    normalized_r1 = (ret_1.clip(0.01, 0.065) - 0.01) / 0.055
    normalized_r3 = (ret_3.clip(-0.10, 0.30) + 0.10) / 0.40
    normalized_r5 = (ret_5.clip(-0.15, 0.45) + 0.15) / 0.60
    normalized_r10 = (ret_10.clip(-0.20, 0.70) + 0.20) / 0.90
    normalized_r60 = (ret_60.clip(0.05, 2.00) - 0.05) / 1.95
    normalized_high_position = (high_position_20.clip(-0.025, 0.0) + 0.025) / 0.025
    normalized_close_location = (close_location.clip(0.72, 1.0) - 0.72) / 0.28
    moderate_score = (
        0.032 * normalized_r1
        + 0.261 * normalized_r3
        + 0.051 * normalized_r5
        + 0.196 * normalized_r10
        + 0.325 * normalized_r60
        + 0.045 * normalized_high_position
        + 0.090 * normalized_close_location
    )
    del (
        normalized_r1,
        normalized_r3,
        normalized_r5,
        normalized_r10,
        normalized_r60,
        normalized_high_position,
        normalized_close_location,
    )
    ret_2 = grouped["close"].pct_change(2, fill_method=None)
    moderate_exit = _event_lag(moderate_event, df["stock_code"], 4) & ret_4.ge(0.0)
    moderate_exit |= _event_lag(moderate_event, df["stock_code"], 6) & ret_6.ge(0.005)
    moderate_exit |= _event_lag(moderate_event, df["stock_code"], 8)
    low_base_exit = _event_lag(low_base_event, df["stock_code"], 2) & ret_2.ge(0.0)
    low_base_exit |= _event_lag(low_base_event, df["stock_code"], 6) & ret_6.ge(0.0)
    low_base_exit |= _event_lag(low_base_event, df["stock_code"], 10)
    del ret_2
    event_exit = (moderate_exit | low_base_exit).fillna(False)

    recovery_r5 = (ret_5.clip(-0.15, 0.50) + 0.15) / 0.65
    recovery_r10 = (ret_10.clip(-0.25, 0.80) + 0.25) / 1.05
    recovery_r20 = (ret_20.clip(-0.12, 0.05) + 0.12) / 0.17
    recovery_r60 = (ret_60.clip(-0.50, 0.10) + 0.50) / 0.60
    recovery_volume = (volume_ratio_10.clip(1.10, 5.0) - 1.10) / 3.90
    recovery_tightness = 1.0 - intraday_range.clip(0.0, 0.25) / 0.25
    recovery_score = (
        0.348 * recovery_r5
        + 0.073 * recovery_r10
        + 0.100 * recovery_r20
        + 0.201 * recovery_r60
        + 0.188 * recovery_volume
        + 0.090 * recovery_tightness
    )
    base_priority = pd.Series(-1e9, index=df.index, dtype=float)
    base_priority.loc[low_base_event] = 200.0 + 100.0 * recovery_score.loc[low_base_event]
    base_priority.loc[moderate_event] = 250.0 + 100.0 * moderate_score.loc[moderate_event]
    base_priority = base_priority.replace([np.inf, -np.inf], np.nan).fillna(-1e9)

    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    out["positive_day_source"] = ret_1.gt(0.0).where(ret_1.notna(), False).astype(float)
    out["positive_20_source"] = ret_20.gt(0.0).where(ret_20.notna(), False).astype(float)
    out["market_return_source"] = ret_1.clip(-0.20, 0.20)
    out["moderate_event"] = moderate_event.astype(float)
    out["low_base_event"] = low_base_event.astype(float)
    out["event_exit"] = event_exit.astype(float)
    out["base_priority"] = base_priority.astype(float)
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """Apply family-specific market gates to compact materialized events."""
    out = df.copy(deep=False)
    moderate_buy = (
        out["moderate_event"].gt(0.5)
        & out["market_positive_20_ratio"].ge(0.45)
        & out["market_positive_day_ratio"].ge(0.55)
        & out["market_average_return_1"].ge(0.0)
    )
    low_base_buy = out["low_base_event"].gt(0.5) & out["market_average_return_1"].ge(0.005)
    sell_cond = out["event_exit"].gt(0.5).fillna(False)
    buy_cond = ((moderate_buy | low_base_buy) & ~sell_cond).fillna(False)
    out["candidate_priority"] = pd.to_numeric(out["base_priority"], errors="coerce").fillna(-1e9).astype(float)
    out.loc[~buy_cond, "candidate_priority"] = -1e9
    return apply_guardrails(out, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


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


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="web_a81dcf905af94c89b472c146e056f4c9",
    input_names=("open", "high", "low", "close", "volume"),
    output_names=(
        "positive_day_source",
        "positive_20_source",
        "market_return_source",
        "moderate_event",
        "low_base_event",
        "event_exit",
        "base_priority",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH

Strategy.PLAN_OUTPUT_BOUNDARIES = {
    "feature": tuple(node.output.name for node in FEATURE_GRAPH.nodes),
    "market": ("market_positive_day_ratio", "market_positive_20_ratio", "market_average_return_1"),
    "raw_signal": ("buy_signal_raw", "sell_signal_raw"),
    "selection": ("selected_rows",),
}
