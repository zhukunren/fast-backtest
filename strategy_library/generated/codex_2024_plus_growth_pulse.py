from __future__ import annotations

import numpy as np
import pandas as pd

from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
)
from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails


STRATEGY_SEMANTICS = {
    "strategy_type": "mean_reversion",
    "holding_period": "short",
    "market": "A_share",
    "timeframe": "daily",
    "primary_signals": ["washout_reversal", "cross_sectional_rank", "liquidity", "risk_filter"],
    "risk_profile": "aggressive_controlled",
}

STRATEGY_DESCRIPTION = {
    "entry": "在创业板/科创板股票池中，组合深度急跌低位反转与收紧后的高弹性急跌分支。",
    "exit": "深度低位分支约10个信号日退出，高弹性分支约5个信号日退出，并在单日反弹满足阈值时止盈。",
    "ranking": "按日内组合 score 的横截面 alpha_rank 升序、score 降序参与 TopN 轮动。",
    "market_features": "build_market_features/build_panel_features 只生成无未来数据的单票时序因子，框架按 trade_date 计算横截面排名并注入 trade_function。",
    "risk": "策略用波动、流动性、极端单日涨跌和趋势破位过滤风险；成交、T+1、涨跌停/停牌/无量过滤和交易成本由引擎处理。",
    "data_assumptions": "仅使用 trade_date 当日及历史 open/high/low/close/volume/amount，信号在收盘后形成，次日开盘尝试买入。",
}

STRATEGY_LIMITS = {
    "max_indicators": 80,
    "max_conditions": 40,
    "max_rolling_window": 250,
    "max_rolling_calls": 80,
}

STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_market_features": True,
    "market_rank_specs": [
        {
            "feature_col": "alpha_score",
            "rank_col": "alpha_rank",
            "pct_col": "alpha_pct_rank",
            "count_col": "alpha_rank_count",
            "ascending": False,
        },
        {
            "feature_col": "hi_score",
            "rank_col": "hi_rank",
            "pct_col": "hi_pct_rank",
            "count_col": "hi_rank_count",
            "ascending": False,
        },
    ],
    "market_feature_passthrough_cols": [
        "ret_1",
        "ret_3",
        "ret_5",
        "ret_10",
        "ret_20",
        "ret_60",
        "ma_5",
        "ma_10",
        "ma_20",
        "ma_60",
        "high_20",
        "high_60",
        "low_20",
        "vol_20",
        "amount_ma20",
        "volume_ratio_5",
        "close_pos_20",
        "close_pos_60",
        "trend_quality",
        "breakout_quality",
        "liquidity_score",
        "risk_score",
        "hi_score",
        "market_breadth_20",
        "market_breadth_60",
        "market_ret20_median",
        "market_strength",
    ],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 2,
    "portfolio_num_i": 1,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
        "warn_dd": -0.10,
        "danger_dd": -0.16,
        "lock_dd": -0.24,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.75,
        "dd_ratio_danger": 0.45,
        "dd_ratio_lock": 0.0,
    },
}


def _safe_div(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    out = numerator.astype(float) / denominator.replace(0.0, np.nan).astype(float)
    return out.replace([np.inf, -np.inf], np.nan)


def _add_time_series_features(df: pd.DataFrame) -> pd.DataFrame:
    group = df.groupby("stock_code", sort=False, group_keys=False)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    amount = pd.to_numeric(df["amount"], errors="coerce") if "amount" in df.columns else close * volume / 1000.0

    df["ret_1"] = group["close"].pct_change(1)
    df["ret_3"] = group["close"].pct_change(3)
    df["ret_5"] = group["close"].pct_change(5)
    df["ret_10"] = group["close"].pct_change(10)
    df["ret_20"] = group["close"].pct_change(20)
    df["ret_60"] = group["close"].pct_change(60)

    df["ma_5"] = group["close"].transform(lambda s: s.rolling(5, min_periods=5).mean())
    df["ma_10"] = group["close"].transform(lambda s: s.rolling(10, min_periods=10).mean())
    df["ma_20"] = group["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    df["ma_60"] = group["close"].transform(lambda s: s.rolling(60, min_periods=60).mean())
    df["high_20"] = group["high"].transform(lambda s: s.rolling(20, min_periods=20).max())
    df["high_60"] = group["high"].transform(lambda s: s.rolling(60, min_periods=60).max())
    df["low_20"] = group["low"].transform(lambda s: s.rolling(20, min_periods=20).min())
    df["low_60"] = group["low"].transform(lambda s: s.rolling(60, min_periods=60).min())
    df["vol_20"] = group["ret_1"].transform(lambda s: s.rolling(20, min_periods=20).std())
    df["amount_ma20"] = amount.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=20).mean()
    )
    df["volume_ma5"] = group["volume"].transform(lambda s: s.rolling(5, min_periods=5).mean())
    df["volume_ma20"] = group["volume"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    df["volume_ratio_5"] = _safe_div(df["volume_ma5"], df["volume_ma20"])

    range_20 = (df["high_20"] - df["low_20"]).replace(0.0, np.nan)
    range_60 = (df["high_60"] - df["low_60"]).replace(0.0, np.nan)
    df["close_pos_20"] = ((close - df["low_20"]) / range_20).replace([np.inf, -np.inf], np.nan)
    df["close_pos_60"] = ((close - df["low_60"]) / range_60).replace([np.inf, -np.inf], np.nan)

    trend_a = (_safe_div(df["ma_5"], df["ma_20"]) - 1.0).clip(-0.18, 0.28)
    trend_b = (_safe_div(df["ma_20"], df["ma_60"]) - 1.0).clip(-0.22, 0.35)
    df["trend_quality"] = (1.7 * trend_a + 1.1 * trend_b).replace([np.inf, -np.inf], np.nan)

    breakout_20 = (_safe_div(close, df["high_20"]) - 1.0).clip(-0.18, 0.04)
    breakout_60 = (_safe_div(close, df["high_60"]) - 1.0).clip(-0.22, 0.03)
    df["breakout_quality"] = (1.2 * breakout_20 + 0.8 * breakout_60 + df["close_pos_20"].clip(0.0, 1.0) * 0.12)

    turnover_pulse = (df["volume_ratio_5"] - 1.0).clip(-0.6, 2.5)
    mom_stack = (
        0.9 * df["ret_5"].clip(-0.18, 0.30)
        + 1.2 * df["ret_10"].clip(-0.22, 0.45)
        + 1.4 * df["ret_20"].clip(-0.35, 0.90)
        + 0.6 * df["ret_60"].clip(-0.45, 1.60)
    )
    df["liquidity_score"] = np.log1p(df["amount_ma20"].clip(lower=0.0)) / 12.0
    df["risk_score"] = (
        df["vol_20"].clip(0.0, 0.18) * 2.4
        + df["ret_1"].abs().clip(0.0, 0.18) * 0.45
        + (1.0 - df["close_pos_60"].clip(0.0, 1.0)) * 0.10
    )
    washout_depth = (-df["ret_1"]).clip(0.0, 0.18)
    pullback_depth = (-df["ret_5"]).clip(-0.04, 0.22)
    low_position = (1.0 - df["close_pos_20"].clip(0.0, 1.0)).clip(0.0, 1.0)
    volume_balance = (1.0 - (df["volume_ratio_5"] - 1.15).abs().clip(0.0, 1.8) / 1.8).clip(0.0, 1.0)
    df["alpha_score"] = (
        2.00 * washout_depth
        + 0.80 * pullback_depth
        + 0.80 * low_position
        + 0.20 * volume_balance
        + 0.15 * df["liquidity_score"]
        - 0.80 * df["vol_20"].fillna(9.0).clip(0.0, 0.25)
    )
    df["alpha_score"] = df["alpha_score"].replace([np.inf, -np.inf], np.nan)
    df["hi_score"] = (
        2.40 * washout_depth
        + 0.60 * (-df["ret_3"]).clip(-0.03, 0.25)
        + 0.45 * low_position
        + 0.20 * df["liquidity_score"]
        - 0.55 * df["vol_20"].fillna(9.0).clip(0.0, 0.25)
    )
    df["hi_score"] = df["hi_score"].replace([np.inf, -np.inf], np.nan)
    df["market_breadth_20"] = 0.50
    df["market_breadth_60"] = 0.50
    df["market_ret20_median"] = 0.0
    df["market_strength"] = 0.50
    return df


def _prepare_single_stock(df: pd.DataFrame) -> pd.DataFrame:
    out = normalize_columns(df.copy())
    out = parse_trade_date(out)
    out = out.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    validate_no_duplicate_dates(out)
    validate_required_columns(out)
    if "amount" not in out.columns:
        out["amount"] = out["close"].astype(float) * out["volume"].astype(float) / 1000.0
    return out


def build_market_features(df: pd.DataFrame) -> pd.DataFrame:
    out = _prepare_single_stock(df)
    out = _add_time_series_features(out)
    cols = ["trade_date", "stock_code", "alpha_score", *STRATEGY_META["market_feature_passthrough_cols"]]
    return out.loc[:, cols].copy()


def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    out = normalize_columns(panel.copy())
    out = parse_trade_date(out)
    out = out.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    if "amount" not in out.columns:
        out["amount"] = out["close"].astype(float) * out["volume"].astype(float) / 1000.0
    out = _add_time_series_features(out)
    day_group = out.groupby("trade_date", sort=False)
    out["market_breadth_20"] = (out["close"] > out["ma_20"]).groupby(out["trade_date"], sort=False).transform("mean")
    out["market_breadth_60"] = (out["close"] > out["ma_60"]).groupby(out["trade_date"], sort=False).transform("mean")
    out["market_ret20_median"] = day_group["ret_20"].transform("median").fillna(0.0)
    ret_component = ((out["market_ret20_median"].clip(-0.08, 0.14) + 0.08) / 0.22).clip(0.0, 1.0)
    out["market_strength"] = (
        0.42 * out["market_breadth_20"].fillna(0.0).clip(0.0, 1.0)
        + 0.38 * out["market_breadth_60"].fillna(0.0).clip(0.0, 1.0)
        + 0.20 * ret_component
    ).clip(0.0, 1.0)
    return out


def _signal_conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    for col in (
        "alpha_score",
        "alpha_rank",
        "alpha_pct_rank",
        "alpha_rank_count",
        "ret_1",
        "ret_3",
        "ret_5",
        "ret_10",
        "ret_20",
        "ret_60",
        "ma_5",
        "ma_10",
        "ma_20",
        "ma_60",
        "high_20",
        "high_60",
        "low_20",
        "vol_20",
        "amount_ma20",
        "volume_ratio_5",
        "close_pos_20",
        "close_pos_60",
        "trend_quality",
        "breakout_quality",
        "liquidity_score",
        "risk_score",
        "hi_score",
        "hi_rank",
        "hi_pct_rank",
        "hi_rank_count",
        "market_breadth_20",
        "market_breadth_60",
        "market_ret20_median",
        "market_strength",
    ):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    rank_count = df["alpha_rank_count"].fillna(0.0).clip(lower=1.0)
    core_rank_limit = np.maximum(15.0, np.minimum(120.0, rank_count * 0.100))
    hi_rank_count = df.get("hi_rank_count", rank_count)
    hi_rank_count = pd.to_numeric(hi_rank_count, errors="coerce").fillna(0.0).clip(lower=1.0)
    hi_rank_limit = np.maximum(12.0, np.minimum(70.0, hi_rank_count * 0.060))

    enough_history = df["ma_60"].notna() & df["vol_20"].notna()
    core_liquidity_ok = df["amount_ma20"].fillna(0.0) >= 15000.0
    core_rank_ok = df["alpha_rank"].fillna(1e9) <= core_rank_limit
    core_trend_ok = df["close"] > df["ma_60"] * 0.55
    core_momentum_ok = (
        (df["ret_1"] <= -0.085)
        & (df["ret_5"] >= -0.300)
        & (df["ret_20"] > -0.350)
    )
    core_structure_ok = df["close_pos_20"] <= 0.60
    core_risk_ok = (
        df["vol_20"].between(0.003, 0.120)
        & (df["ret_1"] >= -0.180)
    )
    core_volume_ok = df["volume_ratio_5"].between(0.20, 5.00)

    core_buy = (
        enough_history
        & core_liquidity_ok
        & core_rank_ok
        & core_trend_ok
        & core_momentum_ok
        & core_structure_ok
        & core_risk_ok
        & core_volume_ok
    )

    hi_buy = (
        enough_history
        & (df["amount_ma20"].fillna(0.0) >= 10000.0)
        & (df["hi_rank"].fillna(1e9) <= hi_rank_limit)
        & (df["close"] > df["ma_60"] * 0.52)
        & (df["ret_1"] <= -0.060)
        & (df["ret_5"] >= -0.250)
        & (df["ret_20"] > -0.400)
        & (df["close_pos_20"] <= 0.140)
        & df["vol_20"].between(0.003, 0.100)
    )

    buy_cond = core_buy | hi_buy
    df["score"] = np.where(
        hi_buy,
        df["hi_score"].fillna(-1e9) + 0.25,
        df["alpha_score"].fillna(-1e9),
    )
    df["score"] = pd.to_numeric(df["score"], errors="coerce").fillna(-1e9).astype(float)

    take_profit = (df["ret_1"].fillna(0.0) > 0.030) & (df["close_pos_20"].fillna(0.0) > 0.25)
    if "stock_code" in df.columns:
        core_time_exit = core_buy.groupby(df["stock_code"], sort=False).shift(10, fill_value=False).astype(bool)
        hi_time_exit = hi_buy.groupby(df["stock_code"], sort=False).shift(5, fill_value=False).astype(bool)
    else:
        core_time_exit = core_buy.shift(10, fill_value=False).astype(bool)
        hi_time_exit = hi_buy.shift(5, fill_value=False).astype(bool)
    sell_cond = take_profit | core_time_exit | hi_time_exit
    sell_cond = sell_cond & ~buy_cond

    return buy_cond.fillna(False), sell_cond.fillna(False), df


def _finalize_panel_signals(df: pd.DataFrame, buy_cond: pd.Series, sell_cond: pd.Series) -> pd.DataFrame:
    out = df.copy()
    buy_raw = pd.Series(buy_cond, index=out.index).fillna(False).astype(bool)
    sell_raw = pd.Series(sell_cond, index=out.index).fillna(False).astype(bool)
    out["buy_signal_raw"] = buy_raw
    out["sell_signal_raw"] = sell_raw
    out["buy_signal"] = buy_raw
    out["sell_signal"] = sell_raw
    direction = np.full(len(out), "", dtype=object)
    direction[buy_raw.to_numpy(dtype=bool, copy=False)] = "buy"
    direction[sell_raw.to_numpy(dtype=bool, copy=False)] = "sell"
    out["direction"] = direction
    return out


def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    out = normalize_columns(panel.copy())
    out = parse_trade_date(out)
    out = out.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    if "alpha_score" not in out.columns or "hi_score" not in out.columns:
        out = build_panel_features(out)
    for score_col, rank_col, pct_col, count_col in (
        ("alpha_score", "alpha_rank", "alpha_pct_rank", "alpha_rank_count"),
        ("hi_score", "hi_rank", "hi_pct_rank", "hi_rank_count"),
    ):
        ranked = out.sort_values(
            ["trade_date", score_col, "stock_code"],
            ascending=[True, False, True],
            kind="mergesort",
        )
        ranked[rank_col] = ranked.groupby("trade_date", sort=False).cumcount().astype("int64") + 1
        ranked[count_col] = ranked.groupby("trade_date", sort=False)["stock_code"].transform("size").astype("int64")
        ranked[pct_col] = ranked[rank_col].astype(float) / ranked[count_col].replace(0, np.nan).astype(float)
        rank_cols = ["trade_date", "stock_code", rank_col, pct_col, count_col]
        out = out.drop(columns=[col for col in (rank_col, pct_col, count_col) if col in out.columns])
        out = out.merge(ranked.loc[:, rank_cols], on=["trade_date", "stock_code"], how="left", sort=False)
    out = out.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    buy_cond, sell_cond, out = _signal_conditions(out)
    out = _finalize_panel_signals(out, buy_cond, sell_cond)
    return out


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    df = _prepare_single_stock(df.copy())
    df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    missing_feature_cols = [
        col
        for col in ("alpha_score", "alpha_rank", "alpha_pct_rank", "alpha_rank_count", "hi_rank", "hi_pct_rank", "hi_rank_count")
        if col not in df.columns
    ]
    if missing_feature_cols:
        feature_df = build_market_features(df)
        df = df.merge(feature_df, on=["trade_date", "stock_code"], how="left", sort=False)
        df["alpha_rank"] = 1.0
        df["alpha_pct_rank"] = 0.0
        df["alpha_rank_count"] = 1.0
        df["hi_rank"] = 1.0
        df["hi_pct_rank"] = 0.0
        df["hi_rank_count"] = 1.0

    buy_cond, sell_cond, df = _signal_conditions(df)
    return apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    strategy_semantics=STRATEGY_SEMANTICS,
    strategy_description=STRATEGY_DESCRIPTION,
    strategy_limits=STRATEGY_LIMITS,
    build_market_features=build_market_features,
    build_panel_features=build_panel_features,
    build_panel_signals=build_panel_signals,
)
