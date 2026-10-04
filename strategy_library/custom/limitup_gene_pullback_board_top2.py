from __future__ import annotations

import numpy as np
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from core.dataframe_utils import normalize_columns, parse_trade_date, validate_required_columns
from data.timing_readers import read_index_for_timing
from strategies.api import (
    BaseStrategy,
    apply_guardrails,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
    resolve_backtest_window,
    resolve_main_limit_percent_for_strategy,
)
from trading.market_rules import infer_limit_percent_series

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "sort_spec": ["-score"],
    "use_index_timing": True,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": True,
    "portfolio_num_j": 2,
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


# 日线近似版参数：
# - t 日识别“强势股回踩”
# - t+1 日收盘确认个股企稳
# - 订单在 t+2 日开盘成交
PARAMS = {
    "index_code": "000001.SH",
    "index_ret20_min": -0.02,
    "index_ret60_min": -0.05,
    "limitup_lookback": 30,
    "limitup_min_count": 1,
    "limitup_tol": 0.004,
    "trend_ret20_min": 0.10,
    "trend_ret60_min": 0.20,
    "pullback_from_high_min": -0.16,
    "pullback_from_high_max": -0.02,
    "near_ma5_tol": 0.028,
    "near_ma10_tol": 0.032,
    "ma20_guard_min": -0.03,
    "confirm_strength_min": 0.01,
    "confirm_close_pos_min": 0.60,
    "confirm_ret1_min": 0.0,
    "hold_days": 2,
    "take_profit_ret3": 0.06,
    "take_profit_ma5_dev": 0.06,
    "stop_loss_ret2": -0.05,
    "stop_loss_ma10_dev": -0.05,
}


def _resolve_window(stock_code: str) -> tuple[object, str, str]:
    return resolve_backtest_window(stock_code)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    cfg, start_date, end_date = _resolve_window(stock_code)
    index_df = read_index_for_timing(
        str(PARAMS["index_code"]),
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "amount", "high", "low", "open"],
        cfg=cfg,
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")

    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
    index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
    index_df["ret20"] = index_df["close"].pct_change(20)
    index_df["ret60"] = index_df["close"].pct_change(60)
    index_df["time_ok"] = (
        (
            (index_df["close"] > index_df["ma60"])
            & (index_df["ma20"] > index_df["ma60"])
            & (index_df["ret20"] > float(PARAMS["index_ret20_min"]))
            & (index_df["ret60"] > float(PARAMS["index_ret60_min"]))
        )
        .fillna(False)
        .astype(bool)
    )
    return index_df


def _build_panel_frame(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df["stock_code"] = df["stock_code"].astype(str).str.strip().str.upper()
    df = df.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    duplicate_mask = df.duplicated(["stock_code", "trade_date"], keep=False)
    if bool(duplicate_mask.any()):
        raise ValueError("duplicate stock_code/trade_date rows")
    validate_required_columns(df)
    grouped = df.groupby("stock_code", sort=False)

    base_main_pct = resolve_main_limit_percent_for_strategy()
    name_series = df["stock_name"] if "stock_name" in df.columns else None
    limit_pct_percent = infer_limit_percent_series(
        df["stock_code"].astype(str), base_main_pct=base_main_pct, name_series=name_series
    )
    limit_pct = limit_pct_percent / 100.0

    df["ma5"] = grouped["close"].rolling(5, min_periods=5).mean().reset_index(level=0, drop=True)
    df["ma10"] = grouped["close"].rolling(10, min_periods=10).mean().reset_index(level=0, drop=True)
    df["ma20"] = grouped["close"].rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
    df["ma60"] = grouped["close"].rolling(60, min_periods=60).mean().reset_index(level=0, drop=True)
    df["ret_1"] = grouped["close"].pct_change(1)
    df["ret_2"] = grouped["close"].pct_change(2)
    df["ret_3"] = grouped["close"].pct_change(3)
    df["ret_5"] = grouped["close"].pct_change(5)
    df["ret_20"] = grouped["close"].pct_change(20)
    df["ret_60"] = grouped["close"].pct_change(60)
    df["rolling_high_20"] = grouped["high"].rolling(20, min_periods=20).max().reset_index(level=0, drop=True)
    df["pullback_from_high_20"] = df["close"] / df["rolling_high_20"] - 1.0
    df["dist_ma5"] = df["close"] / df["ma5"] - 1.0
    df["dist_ma10"] = df["close"] / df["ma10"] - 1.0
    df["dist_ma20"] = df["close"] / df["ma20"] - 1.0
    df["trend_spread"] = df["ma10"] / df["ma20"] - 1.0
    df["vol_ma20"] = grouped["volume"].rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)

    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["close_pos"] = ((df["close"] - df["low"]) / candle_range).clip(lower=0.0, upper=1.0)
    df["confirm_strength"] = df["close"] / df["open"] - 1.0

    prev_close = grouped["close"].shift(1)
    df["limit_touch"] = (df["high"] / prev_close - 1.0 >= (limit_pct - float(PARAMS["limitup_tol"]))).fillna(False)
    df["limitup_gene_count"] = (
        df["limit_touch"]
        .groupby(df["stock_code"], sort=False)
        .shift(1)
        .groupby(df["stock_code"], sort=False)
        .rolling(int(PARAMS["limitup_lookback"]), min_periods=1)
        .sum()
        .reset_index(level=0, drop=True)
    )

    near_ma = (df["dist_ma5"].abs() <= float(PARAMS["near_ma5_tol"])) | (
        df["dist_ma10"].abs() <= float(PARAMS["near_ma10_tol"])
    )
    trend_ok = (
        (df["ma10"] > df["ma20"])
        & (df["ma20"] > df["ma60"])
        & (df["ret_20"] >= float(PARAMS["trend_ret20_min"]))
        & (df["ret_60"] >= float(PARAMS["trend_ret60_min"]))
        & (df["trend_spread"] > 0.0)
    )
    pullback_ok = (
        (df["pullback_from_high_20"] >= float(PARAMS["pullback_from_high_min"]))
        & (df["pullback_from_high_20"] <= float(PARAMS["pullback_from_high_max"]))
        & (df["dist_ma20"] >= float(PARAMS["ma20_guard_min"]))
    )
    setup_raw = trend_ok & near_ma & pullback_ok & (df["limitup_gene_count"] >= float(PARAMS["limitup_min_count"]))

    setup_prev = setup_raw.groupby(df["stock_code"], sort=False).shift(1)
    setup_prev = setup_prev.where(setup_prev.notna(), False).astype(bool)
    confirm_ok = (
        (df["confirm_strength"] >= float(PARAMS["confirm_strength_min"]))
        & (df["close_pos"] >= float(PARAMS["confirm_close_pos_min"]))
        & (df["ret_1"] >= float(PARAMS["confirm_ret1_min"]))
        & (~df["limit_touch"])
    )
    buy_cond = (setup_prev & confirm_ok).fillna(False)

    setup_pullback = (-df["pullback_from_high_20"].groupby(df["stock_code"], sort=False).shift(1)).clip(
        lower=0.0, upper=0.20
    )
    setup_limitup = df["limitup_gene_count"].clip(lower=0.0, upper=3.0)
    trend_score = df["ret_60"].clip(lower=-0.2, upper=1.0)
    confirm_score = df["confirm_strength"].clip(lower=-0.03, upper=0.08)
    close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
    near_score = (
        1.0
        - np.minimum(
            df["dist_ma5"].groupby(df["stock_code"], sort=False).shift(1).abs(),
            df["dist_ma10"].groupby(df["stock_code"], sort=False).shift(1).abs(),
        ).clip(lower=0.0, upper=0.08)
        / 0.08
    ).clip(lower=0.0, upper=1.0)
    raw_score = (
        0.8 * setup_limitup
        + 1.0 * trend_score
        + 0.8 * setup_pullback
        + 0.7 * confirm_score
        + 0.5 * close_score
        + 0.4 * near_score
    )
    df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    time_exit = buy_cond.groupby(df["stock_code"], sort=False).shift(int(PARAMS["hold_days"]))
    time_exit = time_exit.where(time_exit.notna(), False).astype(bool)
    take_profit = (df["ret_3"] >= float(PARAMS["take_profit_ret3"])) | (
        df["close"] / df["ma5"] - 1.0 >= float(PARAMS["take_profit_ma5_dev"])
    )
    stop_loss = (
        (df["ret_2"] <= float(PARAMS["stop_loss_ret2"]))
        | (df["close"] / df["ma10"] - 1.0 <= float(PARAMS["stop_loss_ma10_dev"]))
        | (df["close"] < df["ma20"])
    )
    sell_cond = (time_exit | take_profit | stop_loss).fillna(False)

    return apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


def _compute_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    return _build_panel_frame(panel)[2]


def _compute_panel_signals(panel: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    return _build_panel_frame(panel)


class Strategy(BaseStrategy):
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_META = STRATEGY_META

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)

    build_time_ok = staticmethod(build_time_ok)


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.custom.limitup_gene_pullback_board_top2",
    input_names=("open", "high", "low", "close", "volume"),
    output_names=(
        "ma5",
        "ma10",
        "ma20",
        "ma60",
        "ret_1",
        "ret_2",
        "ret_3",
        "ret_5",
        "ret_20",
        "ret_60",
        "rolling_high_20",
        "pullback_from_high_20",
        "dist_ma5",
        "dist_ma10",
        "dist_ma20",
        "trend_spread",
        "vol_ma20",
        "vol_ratio",
        "close_pos",
        "confirm_strength",
        "limit_touch",
        "limitup_gene_count",
        "score",
    ),
    output_dtypes={"limit_touch": "bool"},
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
