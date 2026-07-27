"""Cross-sectional market-rank example for AI strategy authors."""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails
from trading.signal_guardrails import preprocess_ohlcv


STRATEGY_META = {
    "sort_spec": ["-composite_score", "+mom_rank", "+low_vol_rank", "+volume_rank"],
    "use_market_features": True,
    "market_rank_specs": [
        {
            "feature_col": "mom_factor",
            "rank_col": "mom_rank",
            "pct_col": "mom_pct_rank",
            "count_col": "mom_rank_count",
            "ascending": False,
        },
        {
            "feature_col": "low_vol_factor",
            "rank_col": "low_vol_rank",
            "pct_col": "low_vol_pct_rank",
            "count_col": "low_vol_rank_count",
            "ascending": True,
        },
        {
            "feature_col": "volume_factor",
            "rank_col": "volume_rank",
            "pct_col": "volume_pct_rank",
            "count_col": "volume_rank_count",
            "ascending": False,
        },
    ],
    "market_feature_passthrough_cols": ["mom_20", "vol_20", "vol_ratio"],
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
    "entry": "动量、低波和量能三组横截面排名同时靠前时进入候选池。",
    "exit": "任一核心横截面排名显著转弱或动量转负时退出候选。",
    "ranking": "按 composite_score 降序，并以三组 rank 升序作为稳定次级排序参与 TopN 轮动。",
    "market_features": "build_market_features 生成 mom_factor/low_vol_factor/volume_factor，框架按 market_rank_specs 注入三组 rank。",
    "risk": "成交、T+1、涨跌停/停牌/无量过滤、交易成本和风控由回测引擎处理。",
}

# Optional research notes only. Codex-authored strategies have no default
# indicator, condition, rolling-call, code-size, or complexity ceiling.
STRATEGY_LIMITS = {}


def _add_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True).copy()
    grouped = df.groupby("stock_code", sort=False)
    df["mom_20"] = grouped["close"].pct_change(20)
    df["mom_60"] = grouped["close"].pct_change(60)
    df["ret_1"] = grouped["close"].pct_change(1)
    df["vol_20"] = grouped["ret_1"].transform(lambda s: s.rolling(20, min_periods=20).std())
    df["vol_ma20"] = grouped["volume"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["mom_factor"] = (0.6 * df["mom_20"] + 0.4 * df["mom_60"]).replace([np.inf, -np.inf], np.nan)
    df["low_vol_factor"] = df["vol_20"].replace([np.inf, -np.inf], np.nan)
    df["volume_factor"] = df["vol_ratio"].replace([np.inf, -np.inf], np.nan)
    return df


def build_market_features(df: pd.DataFrame) -> pd.DataFrame:
    df = preprocess_ohlcv(df.copy())
    features = _add_features(df)
    return features.loc[
        :,
        [
            "trade_date",
            "stock_code",
            "mom_factor",
            "low_vol_factor",
            "volume_factor",
            "mom_20",
            "vol_20",
            "vol_ratio",
        ],
    ].copy()


def _pct_rank(df: pd.DataFrame, column: str) -> pd.Series:
    if column not in df.columns:
        return pd.Series(1.0, index=df.index)
    return pd.to_numeric(df[column], errors="coerce").fillna(1.0).clip(lower=0.0, upper=1.0)


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    df = preprocess_ohlcv(df.copy())
    df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    if "mom_factor" not in df.columns:
        df = _add_features(df)
    for col in ("mom_rank", "low_vol_rank", "volume_rank"):
        if col not in df.columns:
            df[col] = np.inf

    mom_pct = _pct_rank(df, "mom_pct_rank")
    low_vol_pct = _pct_rank(df, "low_vol_pct_rank")
    volume_pct = _pct_rank(df, "volume_pct_rank")
    df["composite_score"] = (
        0.45 * (1.0 - mom_pct)
        + 0.35 * (1.0 - low_vol_pct)
        + 0.20 * (1.0 - volume_pct)
    ).astype(float)

    buy_cond = (
        (mom_pct <= 0.25)
        & (low_vol_pct <= 0.40)
        & (volume_pct <= 0.45)
        & (df["mom_20"] > 0.02)
    )
    sell_cond = (
        (mom_pct > 0.60)
        | (low_vol_pct > 0.75)
        | (volume_pct > 0.80)
        | (df["mom_20"] < -0.05)
    )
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
