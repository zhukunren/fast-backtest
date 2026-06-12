from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.templates.runtime import create_template_runtime


# 因子策略模板：通过因子值排序持续持有TopN，无需显式买卖条件

STRATEGY_META = {
    "sort_spec": ["-factor_value"],
    "use_market_rank": True,  # 因子策略必须启用全市场排序
    "market_rank_feature_col": "factor_value",
    "market_rank_ascending": False,
    "index_code": "399006.SZ",
    "use_index_timing": False,
    "use_board_timing": False,
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=index_df.index)


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=board_df.index)


def _add_factor_features(df: pd.DataFrame) -> pd.DataFrame:
    # <editable id="factor_calculation">
    # 示例：20日动量因子
    df["mom_20"] = df["close"].pct_change(20)

    # 去极值 + 标准化
    mean, std = df["mom_20"].mean(), df["mom_20"].std()
    df["factor_value"] = df["mom_20"].clip(mean - 3*std, mean + 3*std)
    df["factor_value"] = (df["factor_value"] - mean) / (std + 1e-8)
    df["factor_value"] = df["factor_value"].fillna(0)
    # </editable>
    return df


def build_market_features_hook(df: pd.DataFrame) -> pd.DataFrame:
    df = _add_factor_features(df)
    return df.loc[:, ["trade_date", "stock_code", "factor_value"]].copy()


def build_strategy_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    df = _add_factor_features(df)
    buy_cond = df["factor_value"].notna()
    sell_cond = pd.Series(False, index=df.index)
    return buy_cond, sell_cond, df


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
