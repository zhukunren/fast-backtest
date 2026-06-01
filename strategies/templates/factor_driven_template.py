from __future__ import annotations

from strategies.factory import create_strategy_class

import numpy as np
import pandas as pd

from projects.factor_research.factorlab.bridge import attach_factor_modules, attach_registered_factors
from strategies.builtin.common import finalize_signals, preprocess_ohlcv
from strategies.validation import validate_sort_spec_columns

STRATEGY_META = {
    "top_n": 10,
    "sort_spec": ["-score"],
    "use_market_rank": False,  # True=先全市场计算每日排名，再注入 market_rank 给 trade_function/TopN 使用
    "market_rank_feature_col": "score",
    "market_rank_ascending": False,
    "portfolio_num_j": 5,
    "portfolio_num_i": 2,
    "use_registered_factors": True,
    "registered_factor_limit": 3,
    # 优先级更高：显式指定要接入的批准因子（alias, factor_ref）
    "factor_specs": [
        ("factor_pvt", "projects.factor_research.factors.builtin.price_volume_trend"),
    ],
}


def _attach_strategy_factors(df: pd.DataFrame) -> pd.DataFrame:
    specs = STRATEGY_META.get("factor_specs") or []
    if specs:
        normalized_specs: list[tuple[str, str]] = []
        for item in specs:
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                continue
            alias = str(item[0]).strip()
            ref = str(item[1]).strip()
            if alias and ref:
                normalized_specs.append((alias, ref))
        if normalized_specs:
            return attach_factor_modules(df, normalized_specs)

    if bool(STRATEGY_META.get("use_registered_factors", False)):
        limit = int(STRATEGY_META.get("registered_factor_limit", 3) or 0)
        return attach_registered_factors(df, limit=limit, prefix="approved_factor_")

    return df


def build_market_features(df: pd.DataFrame) -> pd.DataFrame:
    df = preprocess_ohlcv(df)
    feature_col = str(STRATEGY_META.get("market_rank_feature_col", "score") or "score")

    # <editable id="market_features">
    df = _attach_strategy_factors(df)
    factor_cols = [
        col
        for col in df.columns
        if col.startswith("factor_") or col.startswith("approved_factor_")
    ]
    if factor_cols:
        factor_panel = df.loc[:, factor_cols].apply(pd.to_numeric, errors="coerce")
        factor_blend = factor_panel.mean(axis=1, skipna=True)
    else:
        factor_blend = pd.Series(0.0, index=df.index)

    ret_1 = df["close"].pct_change(1)
    ma_20 = df["close"].rolling(20, min_periods=20).mean()
    vol_20 = ret_1.rolling(20, min_periods=20).std()
    raw_score = (
        1.5 * factor_blend.fillna(0.0)
        + 0.4 * (df["close"] / ma_20 - 1.0).replace([np.inf, -np.inf], np.nan).fillna(0.0)
        - 0.8 * vol_20.fillna(0.0)
    )
    df[feature_col] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    # </editable>

    return df.loc[:, ["trade_date", "stock_code", feature_col]].copy()


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    df = preprocess_ohlcv(df).sort_values("trade_date", kind="mergesort").copy()

    # <editable id="factor_attach">
    df = _attach_strategy_factors(df)
    # </editable>

    # <editable id="indicators">
    factor_cols = [
        col
        for col in df.columns
        if col.startswith("factor_") or col.startswith("approved_factor_")
    ]
    if factor_cols:
        factor_panel = df.loc[:, factor_cols].apply(pd.to_numeric, errors="coerce")
        df["factor_blend"] = factor_panel.mean(axis=1, skipna=True)
    else:
        df["factor_blend"] = 0.0

    df["ret_1"] = df["close"].pct_change(1)
    df["ma_20"] = df["close"].rolling(20, min_periods=20).mean()
    df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()
    # </editable>

    # <editable id="topn_features">
    market_feature_col = str(STRATEGY_META.get("market_rank_feature_col", "score") or "score")
    if bool(STRATEGY_META.get("use_market_rank", False)) and market_feature_col in df.columns:
        df[market_feature_col] = pd.to_numeric(df[market_feature_col], errors="coerce").fillna(-1e9).astype(float)
        if market_feature_col != "score":
            df["score"] = df[market_feature_col]
    else:
        raw_score = (
            1.5 * df["factor_blend"].fillna(0.0)
            + 0.4 * (df["close"] / df["ma_20"] - 1.0).replace([np.inf, -np.inf], np.nan).fillna(0.0)
            - 0.8 * df["vol_20"].fillna(0.0)
        )
        df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    # </editable>

    # <editable id="conditions">
    buy_cond = (df["factor_blend"] > 0.0) & (df["close"] > df["ma_20"])
    sell_cond = (df["factor_blend"] < 0.0) | (df["close"] < df["ma_20"])
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    # </editable>

    df = finalize_signals(df, buy_cond, sell_cond)
    validate_sort_spec_columns(df, STRATEGY_META.get("sort_spec"))
    return df

Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_market_features=build_market_features,
)
