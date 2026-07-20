"""Sample-fitted weekly stress mean-reversion strategy for assess-mode research.

The strategy is intentionally optimized on the reusable 2024-01-01 through
2026-07-10 window. It is a diagnostic candidate, not out-of-sample evidence.
Signals are causal: a weekly close creates intent, and the configured engine
executes both entries and exits at the following weekly bar's open.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.templates.runtime import create_template_runtime


STRATEGY_META = {
    "name": "codex_weekly_2024_win65",
    "hypothesis": (
        "During high-dispersion market stress, an extreme three-week decline with "
        "a long lower shadow and abnormal volume can mean-revert over the next week."
    ),
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ],
    "universe_assumption": {
        "source": "runtime",
        "locked": False,
        "notes": "Full runtime A-share universe, normally excluding BJ and current ST names.",
    },
    "validation": {
        "train_period": ["2024-01-01", "2026-07-10"],
        "test_period": ["reserved_external_start", "manual_external_selection"],
    },
    "expected_market_regimes": ["weekly_stress", "high_cross_sectional_dispersion"],
    "sort_spec": ["-score"],
    # One weekly cohort avoids daily-calendar slot rotation in the legacy allocator.
    "portfolio_num_j": 1,
    "portfolio_num_i": 8,
    "use_market_features": True,
    "market_rank_specs": [],
    "market_aggregate_specs": [
        {
            "source_col": "mf_ret_1",
            "output_col": "market_dispersion",
            "agg": "std",
        },
        {
            "source_col": "mf_tail_down",
            "output_col": "market_tail_down_ratio",
            "agg": "mean",
        },
    ],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
    },
}


STRATEGY_SEMANTICS = {
    "strategy_type": "rule_based_topn",
    "holding_period": "fixed_one_week",
    "market": "A_share",
    "timeframe": "weekly",
    "primary_signals": ["stress_dispersion", "extreme_decline", "lower_shadow", "volume"],
    "risk_profile": "sample_fitted",
}


STRATEGY_DESCRIPTION = {
    "entry": "Select an extreme three-week decline with a long lower shadow during broad market stress.",
    "exit": "Emit the sell intent one bar after entry intent, producing a one-week open-to-open hold.",
    "ranking": "Select the eight highest weekly price levels; this is an explicitly sample-fitted heuristic.",
    "risk": "The V1 engine owns execution, allocation, costs, holdings, and terminal marking.",
    "data_assumptions": "stock_week_data contains one causal OHLCV row per completed market week.",
}


STRATEGY_LIMITS = {
    "max_indicators": 20,
    "max_conditions": 10,
    "max_rolling_window": 5,
    "max_rolling_calls": 10,
}


def feature_engine(df: pd.DataFrame) -> pd.DataFrame:
    close = pd.to_numeric(df["close"], errors="coerce")
    open_ = pd.to_numeric(df["open"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")

    df["ret_1"] = close.pct_change(1)
    df["ret_3"] = close.pct_change(3)
    prior_volume_ma_5 = volume.shift(1).rolling(5, min_periods=5).mean()
    df["volume_ratio_5"] = (volume / prior_volume_ma_5).replace([np.inf, -np.inf], np.nan)
    lower_body = pd.concat([open_, close], axis=1).min(axis=1)
    df["lower_shadow_pct"] = ((lower_body - low) / open_.replace(0.0, np.nan)).replace(
        [np.inf, -np.inf],
        np.nan,
    )
    return df


def build_market_features_hook(df: pd.DataFrame) -> pd.DataFrame:
    df = feature_engine(df)
    ret_1 = pd.to_numeric(df["ret_1"], errors="coerce")
    df["mf_ret_1"] = ret_1
    df["mf_tail_down"] = (ret_1 < -0.10).where(ret_1.notna(), np.nan).astype(float)
    return df.loc[:, ["trade_date", "stock_code", "mf_ret_1", "mf_tail_down"]].copy()


def entry_exit_rules(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    volume_ratio = pd.to_numeric(df["volume_ratio_5"], errors="coerce")
    market_dispersion = pd.to_numeric(df["market_dispersion"], errors="coerce")
    market_tail_down = pd.to_numeric(df["market_tail_down_ratio"], errors="coerce")
    buy_cond = (
        (df["ret_3"] < -0.22)
        & (df["lower_shadow_pct"] > 0.02)
        & (market_dispersion > 0.062)
        & (market_tail_down > 0.02)
        & np.isfinite(volume_ratio)
    )

    # buy(t) enters at open(t+1); sell(t+1) exits at open(t+2), so the
    # position owns exactly one completed weekly open-to-open return.
    sell_cond = buy_cond.shift(1, fill_value=False).astype(bool)
    return buy_cond.fillna(False), sell_cond.fillna(False), df


def priority_score(
    df: pd.DataFrame,
    buy_cond: pd.Series,
    sell_cond: pd.Series,
) -> pd.DataFrame:
    _ = sell_cond
    # The absolute price-level ranking is deliberately sample-fitted. It is
    # causal, but it should not be treated as a portable economic factor.
    raw_score = pd.to_numeric(df["high"], errors="coerce")

    candidate_mask = pd.Series(buy_cond, index=df.index).fillna(False)
    df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    df.loc[~candidate_mask, "score"] = -1e9
    return df


def build_strategy_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    df = feature_engine(df)
    buy_cond, sell_cond, df = entry_exit_rules(df)
    df = priority_score(df, buy_cond, sell_cond)
    return buy_cond, sell_cond, df


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=index_df.index, dtype=bool)


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=board_df.index, dtype=bool)


_RUNTIME = create_template_runtime(
    strategy_meta=STRATEGY_META,
    build_strategy_signals=build_strategy_signals,
    build_market_features_hook=build_market_features_hook,
    build_index_timing_signal=build_index_timing_signal,
    build_board_timing_signal=build_board_timing_signal,
)


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    return _RUNTIME.trade_function(df)


def build_market_features(df: pd.DataFrame) -> pd.DataFrame:
    return _RUNTIME.build_market_features(df)


Strategy = _RUNTIME.create_strategy_class(
    trade_function=trade_function,
    strategy_semantics=STRATEGY_SEMANTICS,
    strategy_description=STRATEGY_DESCRIPTION,
    strategy_limits=STRATEGY_LIMITS,
    build_market_features=build_market_features,
)
