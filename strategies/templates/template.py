from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.templates.runtime import create_template_runtime


# AI 策略作者主要改这里和下面几个 hook。保持函数签名/返回列即可自由写 pandas/numpy 逻辑。
STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_market_rank": False,
    "market_rank_feature_col": "score",
    "market_rank_ascending": False,
    "index_code": "399006.SZ",
    "use_index_timing": True,
    "use_board_timing": True,
    "board_index_codes": [],
    "require_board_member": True,
    "portfolio_num_j": 5,
    "portfolio_num_i": 2,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
        "nv_warn": 0.9,
        "nv_danger": 0.8,
        "nv_clear": 0.5,
        "warn_dd": -0.05,
        "danger_dd": -0.08,
        "lock_dd": -0.12,
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.8,
        "dd_ratio_danger": 0.5,
        "dd_ratio_lock": 0.3,
    },
}


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    """指数择时 hook：返回 True 表示该交易日允许买入。"""
    # <editable id="index_timing">
    index_df["ma5"] = index_df["close"].rolling(5, min_periods=5).mean()
    index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
    return (index_df["ma5"] > index_df["ma60"]).fillna(False)
    # </editable>


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    """板块择时 hook：返回 True 表示该板块该日允许买入。"""
    # <editable id="board_timing">
    board_df["ma5"] = board_df["close"].rolling(5, min_periods=5).mean()
    board_df["ma60"] = board_df["close"].rolling(60, min_periods=60).mean()
    return (board_df["ma5"] > board_df["ma60"]).fillna(False)
    # </editable>


def _add_common_features(df: pd.DataFrame) -> pd.DataFrame:
    """单票特征 hook：runtime 已完成 trade_date 排序，rolling/shift 可直接按时间使用。"""
    # <editable id="features">
    df["ma_fast"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma_mid"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma_slow"] = df["close"].rolling(60, min_periods=60).mean()
    df["ret_1"] = df["close"].pct_change(1)
    df["mom_20"] = df["close"].pct_change(20)
    df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma_20"]).replace([np.inf, -np.inf], np.nan)
    # </editable>
    return df


def _add_score_features(df: pd.DataFrame) -> pd.DataFrame:
    """排序特征 hook：sort_spec 引用的列必须在这里或信号 hook 中生成。"""
    # <editable id="score">
    market_col = str(STRATEGY_META.get("market_rank_feature_col", "score") or "score")
    if bool(STRATEGY_META.get("use_market_rank", False)) and market_col in df.columns:
        df[market_col] = pd.to_numeric(df[market_col], errors="coerce").fillna(-1e9).astype(float)
        if market_col != "score":
            df["score"] = df[market_col]
        return df

    trend = (df["ma_fast"] / df["ma_mid"] - 1.0) + (df["ma_mid"] / df["ma_slow"] - 1.0)
    mom = df["mom_20"].clip(lower=-0.5, upper=0.8)
    vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=2.0)
    vol_penalty = df["vol_20"].clip(lower=0.0, upper=0.15)
    raw_score = 1.0 * trend + 1.5 * mom + 0.5 * vol_boost - 1.0 * vol_penalty
    df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    # </editable>
    return df


def build_market_features_hook(df: pd.DataFrame) -> pd.DataFrame:
    """横截面排名 hook：仅 use_market_rank=True 时由引擎调用，返回窄表。"""
    df = _add_common_features(df)
    df = _add_score_features(df)
    feature_col = str(STRATEGY_META.get("market_rank_feature_col", "score") or "score")
    return df.loc[:, ["trade_date", "stock_code", feature_col]].copy()


def build_strategy_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """交易信号 hook：返回 buy_cond, sell_cond, df；不要直接写 direction 列。"""
    df = _add_common_features(df)
    df = _add_score_features(df)

    # <editable id="conditions">
    trend_up = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"])
    trend_turn = (df["ma_fast"] > df["ma_mid"]) & (df["ma_fast"].shift(1) <= df["ma_mid"].shift(1))
    mom_ok = df["mom_20"] > 0
    vol_ok = df["vol_ratio"] > 1.0
    buy_cond = trend_up & trend_turn & mom_ok & vol_ok

    trend_break = (df["ma_fast"] < df["ma_mid"]) & (df["ma_fast"].shift(1) >= df["ma_mid"].shift(1))
    mom_down = df["mom_20"] < -0.05
    sell_cond = trend_break | mom_down
    # </editable>

    return buy_cond.fillna(False), sell_cond.fillna(False), df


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
    build_market_features=build_market_features,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)
