from __future__ import annotations

from strategies.api import (
    resolve_backtest_window,
)
from data.timing_readers import read_index_for_timing


import numpy as np
import pandas as pd

from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_required_columns,
)
from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import BaseStrategy
from strategies.api import compute_feature_batch, compute_signal_batch
from strategies.api import validate_sort_spec_columns
from web.strategy_features.profiles import (
    make_shock_feature_graph,
)


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "sort_spec": ["-score"],
    "use_index_timing": True,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 1,
    "portfolio_num_i": 3,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": True,
        "nv_warn": 0.9,
        "nv_danger": 0.8,
        "nv_clear": 0.5,
        "warn_dd": -0.065,
        "danger_dd": -0.12,
        "lock_dd": -0.18,
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.72,
        "dd_ratio_danger": 0.48,
        "dd_ratio_lock": 0.22,
    },
}

FEATURE_GRAPH = make_shock_feature_graph(
    kernel_id="codex_2024_shock_reclaim_native_features",
)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    cfg, start_date, end_date = resolve_backtest_window(stock_code)

    index_df = read_index_for_timing(
        "399006.SZ",
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "high", "low", "open"],
        cfg=cfg,
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")
    if "trade_date" not in index_df.columns or "close" not in index_df.columns:
        raise ValueError(f"index data missing columns: {index_df.columns.tolist()}")

    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ma13"] = index_df["close"].rolling(13, min_periods=13).mean()
    index_df["ma55"] = index_df["close"].rolling(55, min_periods=55).mean()
    index_df["ret3"] = index_df["close"].pct_change(3)
    index_df["ret8"] = index_df["close"].pct_change(8)
    index_df["ma55_slope"] = index_df["ma55"] - index_df["ma55"].shift(5)
    idx_signal = (
        ((index_df["close"] > index_df["ma55"]) & (index_df["ma13"] > index_df["ma55"] * 0.995))
        | ((index_df["ret3"] > 0.035) & (index_df["ret8"] > 0.0))
    )
    index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
    return index_df


def _compute_panel_frame(
    df: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df["stock_code"] = df["stock_code"].astype(str).str.strip().str.upper()
    df = df.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    if bool(df.duplicated(["stock_code", "trade_date"], keep=False).any()):
        raise ValueError("duplicate stock_code/trade_date rows")
    validate_required_columns(df)
    grouped = df.groupby("stock_code", sort=False)

    df["prev_close"] = grouped["close"].shift(1)
    df["ma10"] = grouped["close"].rolling(10, min_periods=10).mean().reset_index(level=0, drop=True)
    df["ma20"] = grouped["close"].rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
    df["ma60"] = grouped["close"].rolling(60, min_periods=60).mean().reset_index(level=0, drop=True)
    df["ma120"] = grouped["close"].rolling(120, min_periods=120).mean().reset_index(level=0, drop=True)
    df["ret_1"] = grouped["close"].pct_change(1)
    df["ret_2"] = grouped["close"].pct_change(2)
    df["ret_3"] = grouped["close"].pct_change(3)
    df["ret_5"] = grouped["close"].pct_change(5)
    df["ret_20"] = grouped["close"].pct_change(20)
    df["ret_60"] = grouped["close"].pct_change(60)
    df["gap_pct"] = df["open"] / df["prev_close"] - 1.0
    df["intraday_ret"] = df["close"] / df["open"] - 1.0
    df["dev20"] = df["close"] / df["ma20"] - 1.0
    df["low_dev20"] = df["low"] / df["ma20"] - 1.0
    df["vol_ma20"] = grouped["volume"].rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]

    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["close_pos"] = (df["close"] - df["low"]) / candle_range
    df["upper_shadow_pct"] = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0) / candle_range
    df["body_pct"] = (df["close"] - df["open"]).abs() / candle_range

    df["shock_ret"] = df["ret_1"].groupby(df["stock_code"], sort=False).shift(1)
    df["shock_range"] = df["range_pct"].groupby(df["stock_code"], sort=False).shift(1)
    df["shock_vol"] = df["vol_ratio"].groupby(df["stock_code"], sort=False).shift(1)
    df["shock_low_dev"] = df["low_dev20"].groupby(df["stock_code"], sort=False).shift(1)
    df["shock_close_pos"] = df["close_pos"].groupby(df["stock_code"], sort=False).shift(1)
    df["shock_high"] = df["high"].groupby(df["stock_code"], sort=False).shift(1)
    df["shock_low"] = df["low"].groupby(df["stock_code"], sort=False).shift(1)

    reclaim_strength = (df["close"] / df["shock_high"] - 1.0).clip(lower=-0.08, upper=0.10)
    shock_depth = (-df["shock_ret"]).clip(lower=0.0, upper=0.08)
    trend_score = (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.08, upper=0.25)
    rebound_body = df["intraday_ret"].clip(lower=-0.04, upper=0.12)
    close_quality = df["close_pos"].clip(lower=0.0, upper=1.0)
    vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=3.0)
    anti_extension = (-df["ret_5"].clip(lower=0.0, upper=0.22))
    raw_score = (
        1.0 * reclaim_strength
        + 0.9 * shock_depth
        + 0.9 * trend_score
        + 0.8 * rebound_body
        + 0.7 * close_quality
        + 0.35 * vol_score
        + 0.35 * anti_extension
    )
    df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    trend_ok = (
        (df["ma20"] > df["ma60"] * 0.995)
        & (df["ma60"] > df["ma120"] * 0.94)
        & (df["ret_60"] > -0.02)
    )
    prior_shock = (
        (df["shock_ret"] <= -0.026)
        & (df["shock_ret"] >= -0.075)
        & (df["shock_range"] >= 0.052)
        & (df["shock_vol"] >= 1.25)
        & (df["shock_low_dev"] >= -0.13)
    )
    reclaim_ok = (
        (df["close"] >= df["shock_high"] * 0.985)
        | ((df["close"] > df["prev_close"] * 1.012) & (df["close_pos"] >= 0.72))
    )
    candle_ok = (
        (df["close"] > df["open"])
        & (df["intraday_ret"] >= 0.008)
        & (df["close_pos"] >= 0.62)
        & (df["upper_shadow_pct"] <= 0.42)
    )
    volume_ok = (df["vol_ratio"] >= 0.85) & (df["vol_ratio"] <= 3.5)
    extension_ok = (df["ret_5"] <= 0.18) & (df["ret_20"] <= 0.60)
    # 入场: 前一日放量冲击下跌后，次日收阳并接近或收复冲击日高点，同时保持中期趋势、成交量和涨幅扩张约束
    buy_cond = trend_ok & prior_shock & reclaim_ok & candle_ok & volume_ok & extension_ok

    time_exit = buy_cond.groupby(df["stock_code"], sort=False).shift(4)
    take_profit = (df["ret_1"] >= 0.018) | (df["ret_3"] >= 0.044)
    stop_loss = (df["ret_1"] <= -0.044) | ((df["close"] < df["ma20"] * 0.965) & (df["ret_2"] < -0.030))
    fail_reclaim = (df["close"] < df["shock_low"] * 0.995) & (df["ret_3"] < -0.02)
    # 出场: 持有满 4 天，或短线止盈、单日/均线止损、修复失败跌破冲击低点
    sell_cond = time_exit | take_profit | stop_loss | fail_reclaim

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    validate_sort_spec_columns(df, STRATEGY_META["sort_spec"])
    return df, buy_cond, sell_cond


def _compute_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    frame, _buy_raw, _sell_raw = _compute_panel_frame(panel)
    return frame


def _compute_panel_signals(
    panel: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    required = {
        "ma20",
        "ma60",
        "ma120",
        "ret_1",
        "ret_2",
        "ret_3",
        "ret_5",
        "ret_20",
        "ret_60",
        "prev_close",
        "intraday_ret",
        "close_pos",
        "upper_shadow_pct",
        "vol_ratio",
        "shock_ret",
        "shock_range",
        "shock_vol",
        "shock_low_dev",
        "shock_high",
        "shock_low",
        "score",
    }
    missing = sorted(required - set(panel.columns), key=str.casefold)
    if missing:
        raise ValueError(f"shock signal stage is missing columns: {missing}")

    frame = panel.copy(deep=False)
    trend_ok = (
        (frame["ma20"] > frame["ma60"] * 0.995)
        & (frame["ma60"] > frame["ma120"] * 0.94)
        & (frame["ret_60"] > -0.02)
    )
    prior_shock = (
        (frame["shock_ret"] <= -0.026)
        & (frame["shock_ret"] >= -0.075)
        & (frame["shock_range"] >= 0.052)
        & (frame["shock_vol"] >= 1.25)
        & (frame["shock_low_dev"] >= -0.13)
    )
    reclaim_ok = (
        (frame["close"] >= frame["shock_high"] * 0.985)
        | ((frame["close"] > frame["prev_close"] * 1.012) & (frame["close_pos"] >= 0.72))
    )
    candle_ok = (
        (frame["close"] > frame["open"])
        & (frame["intraday_ret"] >= 0.008)
        & (frame["close_pos"] >= 0.62)
        & (frame["upper_shadow_pct"] <= 0.42)
    )
    volume_ok = (frame["vol_ratio"] >= 0.85) & (frame["vol_ratio"] <= 3.5)
    extension_ok = (frame["ret_5"] <= 0.18) & (frame["ret_20"] <= 0.60)
    buy_raw = (trend_ok & prior_shock & reclaim_ok & candle_ok & volume_ok & extension_ok).fillna(False)

    time_exit = buy_raw.groupby(frame["stock_code"], sort=False).shift(4)
    take_profit = (frame["ret_1"] >= 0.018) | (frame["ret_3"] >= 0.044)
    stop_loss = (frame["ret_1"] <= -0.044) | (
        (frame["close"] < frame["ma20"] * 0.965) & (frame["ret_2"] < -0.030)
    )
    fail_reclaim = (frame["close"] < frame["shock_low"] * 0.995) & (frame["ret_3"] < -0.02)
    sell_raw = (time_exit | take_profit | stop_loss | fail_reclaim).fillna(False)
    validate_sort_spec_columns(frame, STRATEGY_META["sort_spec"], candidate_mask=buy_raw)
    return buy_raw.astype(bool), sell_raw.astype(bool), frame


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    FEATURE_GRAPH = FEATURE_GRAPH
    USE_SHARED_FEATURE_PLAN = True
    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel,
            _compute_panel_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
    build_time_ok = staticmethod(build_time_ok)
