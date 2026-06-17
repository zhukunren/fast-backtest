"""Cross-sectional market-rank example for AI strategy authors."""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails
from trading.signal_guardrails import preprocess_ohlcv


STRATEGY_META = {
    "sort_spec": ["+market_rank", "-cross_section_score"],
    "use_market_features": True,
    "market_feature_source_col": "cross_section_score",
    "market_feature_passthrough_cols": ["mom_20", "vol_ratio"],
    "market_rank_ascending": False,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {
    "strategy_type": "factor",
    "holding_period": "medium",
    "market": "A_share",
    "timeframe": "daily",
    "primary_signals": ["cross_section_momentum", "volume"],
    "risk_profile": "balanced",
}

STRATEGY_DESCRIPTION = {
    "entry": "横截面动量分数有效、20 日动量为正且量能不过弱时进入候选池。",
    "exit": "20 日动量转弱或横截面分数无效时退出候选。",
    "ranking": "先按 market_rank 升序，再按 cross_section_score 降序参与 TopN 轮动。",
    "market_features": "build_market_features 生成 cross_section_score，并透传 mom_20 和 vol_ratio 给 trade_function。",
    "risk": "成交、T+1、涨跌停/停牌/无量过滤、交易成本和风控由回测引擎处理。",
}

STRATEGY_LIMITS = {
    "max_indicators": 25,
    "max_conditions": 8,
    "max_rolling_window": 250,
    "max_rolling_calls": 30,
}


def _add_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True).copy()
    grouped = df.groupby("stock_code", sort=False)
    df["mom_20"] = grouped["close"].pct_change(20)
    df["mom_60"] = grouped["close"].pct_change(60)
    df["ret_1"] = grouped["close"].pct_change(1)
    df["vol_20"] = grouped["ret_1"].transform(lambda s: s.rolling(20, min_periods=20).std())
    df["vol_ma20"] = grouped["volume"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    raw = 0.6 * df["mom_20"] + 0.4 * df["mom_60"] + 0.2 * (df["vol_ratio"] - 1.0) - 0.5 * df["vol_20"]
    df["cross_section_score"] = raw.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    return df


def build_market_features(df: pd.DataFrame) -> pd.DataFrame:
    df = preprocess_ohlcv(df.copy())
    features = _add_features(df)
    return features.loc[:, ["trade_date", "stock_code", "cross_section_score", "mom_20", "vol_ratio"]].copy()


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    df = preprocess_ohlcv(df.copy())
    df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    if "cross_section_score" not in df.columns:
        df = _add_features(df)
    df["cross_section_score"] = pd.to_numeric(df["cross_section_score"], errors="coerce").fillna(-1e9).astype(float)
    df["score"] = df["cross_section_score"]

    buy_cond = (df["score"] > -1e8) & (df["mom_20"] > 0.02) & (df["vol_ratio"] > 0.8)
    sell_cond = (df["mom_20"] < -0.05) | (df["score"] < -1e8)
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)

    return apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    strategy_semantics=STRATEGY_SEMANTICS,
    strategy_description=STRATEGY_DESCRIPTION,
    strategy_limits=STRATEGY_LIMITS,
    build_market_features=build_market_features,
)
