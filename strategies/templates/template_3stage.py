"""Legacy three-stage AI strategy template.

External contract: strategies/templates/AI_STRATEGY_CONTRACT.md
AI_EDITABLE_LAYOUT: factor_engine, ranking, signal

Default strategy generation should start from strategies/templates/template.py,
which uses rule-first hooks. This file is retained only for A/B comparison with
the previous factor/ranking/signal shape.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.templates.runtime import create_template_runtime


STRATEGY_META = {
    "name": "template_3stage_hybrid_topn",
    "hypothesis": "A three-stage factor, ranking, and signal pipeline can produce auditable TopN candidates.",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "universe_assumption": {
        "source": "runtime",
        "locked": False,
        "notes": "No hard-coded symbols; the runner supplies the actual UniverseSpec.",
    },
    "validation": {
        "train_period": ["2020-01-01", "2023-12-31"],
        "test_period": ["2024-01-01", "2025-12-31"],
    },
    "expected_market_regimes": ["trend", "risk_on"],
    "sort_spec": ["-score"],
    "use_market_features": False,
    "market_rank_specs": [],
    "market_aggregate_specs": [],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "portfolio_num_j": 5,
    "portfolio_num_i": 2,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {
    "strategy_type": "hybrid",
    "holding_period": "medium",
    "market": "A_share",
    "timeframe": "daily",
    "primary_signals": ["momentum", "volatility", "liquidity"],
    "risk_profile": "balanced",
}

STRATEGY_DESCRIPTION = {
    "entry": "Candidates pass factor gates and a normalized signal-strength threshold.",
    "exit": "Positions exit when normalized signal strength weakens.",
    "ranking": "TopN ranking uses score; score is a sortable final ranking value.",
    "market_features": "Optional market features use mf_* columns and framework-injected rank columns.",
    "risk": "Execution, T+1, tradability filters, costs, TopN allocation, risk control, and NAV are handled by the engine.",
    "data_assumptions": "Signals are formed after the t-day close and must not use future data.",
}

STRATEGY_LIMITS = {
    "max_indicators": 30,
    "max_conditions": 10,
    "max_rolling_window": 250,
    "max_rolling_calls": 40,
}


def factor_engine(df: pd.DataFrame) -> pd.DataFrame:
    """Generate strategy factors and optional mf_* market-feature sources."""
    # AI_EDIT_TASK: factor_engine
    # Generate all factors/intermediate columns. Do not create buy_cond/sell_cond or final standard signal columns.
    # If market features are enabled, use mf_* columns as market_rank_specs feature_col or market_aggregate_specs source_col sources.
    # <editable id="factor_engine">
    df["ret_1"] = df["close"].pct_change(1)
    df["momentum_20"] = df["close"].pct_change(20)
    df["momentum_60"] = df["close"].pct_change(60)
    df["volatility_20"] = df["ret_1"].rolling(20, min_periods=20).std()
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["volume_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["volume_ratio"] = (df["volume"] / df["volume_ma20"]).replace([np.inf, -np.inf], np.nan)

    trend = (df["ma20"] / df["ma60"] - 1.0).replace([np.inf, -np.inf], np.nan)
    low_vol = (-df["volatility_20"]).replace([np.inf, -np.inf], np.nan)
    liquidity = (df["volume_ratio"] - 1.0).clip(lower=-0.5, upper=2.0)
    df["quality"] = (trend + 0.25 * liquidity).replace([np.inf, -np.inf], np.nan)
    df["mf_rank_score"] = (
        0.55 * df["momentum_20"].clip(lower=-0.5, upper=0.8)
        + 0.25 * df["quality"]
        + 0.20 * low_vol
    ).replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    ret_1_for_breadth = pd.to_numeric(df["ret_1"], errors="coerce")
    df["mf_is_up"] = (ret_1_for_breadth > 0).where(ret_1_for_breadth.notna(), np.nan).astype(float)
    df["mf_is_strong"] = (ret_1_for_breadth >= 0.03).where(ret_1_for_breadth.notna(), np.nan).astype(float)
    # </editable>
    return df


def build_market_features_hook(df: pd.DataFrame) -> pd.DataFrame:
    df = factor_engine(df)

    rank_specs = STRATEGY_META.get("market_rank_specs", []) or []
    feature_cols = [
        str(item.get("feature_col", "")).strip()
        for item in rank_specs
        if isinstance(item, dict) and str(item.get("feature_col", "")).strip()
    ]
    aggregate_specs = STRATEGY_META.get("market_aggregate_specs", []) or []
    aggregate_source_cols = [
        str(item.get("source_col", "")).strip()
        for item in aggregate_specs
        if isinstance(item, dict) and str(item.get("source_col", "")).strip()
    ]
    raw_passthrough = STRATEGY_META.get("market_feature_passthrough_cols", []) or []
    if isinstance(raw_passthrough, str):
        passthrough_cols = [col.strip() for col in raw_passthrough.split(",") if col.strip()]
    else:
        passthrough_cols = [str(col).strip() for col in raw_passthrough if str(col).strip()]

    return_cols = ["trade_date", "stock_code"]
    return_cols.extend(col for col in feature_cols if col not in return_cols)
    return_cols.extend(col for col in aggregate_source_cols if col not in return_cols)
    return_cols.extend(col for col in passthrough_cols if col not in return_cols)
    return df.loc[:, return_cols].copy()


def build_strategy_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    df = factor_engine(df)

    # AI_EDIT_TASK: ranking
    # Generate STRATEGY_META["sort_spec"] columns. score is final TopN ranking and can use any numeric scale.
    # Thresholds should use a declared-scale signal such as signal_strength, not arbitrary score.
    # <editable id="ranking">
    local_raw = (
        0.55 * df["momentum_20"].clip(lower=-0.5, upper=0.8)
        + 0.25 * df["quality"]
        - 0.20 * df["volatility_20"].clip(lower=0.0, upper=0.15)
    )
    local_strength = 0.5 + 0.5 * np.tanh(pd.to_numeric(local_raw, errors="coerce").astype(float) * 3.0)
    local_strength = local_strength.replace([np.inf, -np.inf], np.nan).fillna(0.0).clip(0.0, 1.0)

    pct_cols = [
        str(item.get("pct_col", "")).strip()
        for item in (STRATEGY_META.get("market_rank_specs", []) or [])
        if isinstance(item, dict) and str(item.get("pct_col", "")).strip()
    ]
    if bool(STRATEGY_META.get("use_market_features", False)) and pct_cols and pct_cols[0] in df.columns:
        market_strength = 1.0 - pd.to_numeric(df[pct_cols[0]], errors="coerce").fillna(1.0)
        market_strength = market_strength.clip(0.0, 1.0)
        df["signal_strength"] = (0.75 * local_strength + 0.25 * market_strength).clip(0.0, 1.0)
    else:
        df["signal_strength"] = local_strength

    df["score"] = df["signal_strength"].fillna(0.0).astype(float)
    # </editable>

    # AI_EDIT_TASK: signal
    # Generate bool Series buy_cond and sell_cond, aligned to df.index, then fillna(False).
    # <editable id="signal">
    buy_threshold = 0.70
    sell_threshold = 0.35
    enough_history = df["ma60"].notna()
    liquidity_ok = pd.to_numeric(df["volume"], errors="coerce").fillna(0.0) > 0
    volatility_ok = pd.to_numeric(df["volatility_20"], errors="coerce").fillna(np.inf) < 0.12
    trend_ok = df["ma20"] >= df["ma60"]

    buy_cond = enough_history & liquidity_ok & volatility_ok & trend_ok & (df["signal_strength"] >= buy_threshold)
    sell_cond = (df["signal_strength"] <= sell_threshold) | (df["ma20"] < df["ma60"])
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    # </editable>

    return buy_cond, sell_cond, df


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=index_df.index)


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=board_df.index)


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


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return _RUNTIME.build_time_ok(stock_code)


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _RUNTIME.build_board_time_ok(board_code)


Strategy = _RUNTIME.create_strategy_class(
    trade_function=trade_function,
    strategy_semantics=STRATEGY_SEMANTICS,
    strategy_description=STRATEGY_DESCRIPTION,
    strategy_limits=STRATEGY_LIMITS,
    build_market_features=build_market_features,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)
