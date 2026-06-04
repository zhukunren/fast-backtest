from __future__ import annotations

from data.timing_readers import (
    read_index_for_timing,
)

import numpy as np
import pandas as pd

from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
)
from core.market_timing import apply_timing_filter
from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails


STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_index_timing": True,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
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


def _require_net_mf_amount(df: pd.DataFrame) -> None:
    missing = [col for col in ("amount", "net_mf_amount") if col not in df.columns]
    if missing:
        raise ValueError(
            "策略缺少资金流字段: "
            f"{missing}. 请在 config.ini 的 [mysql] daily_fields 中配置 amount, net_mf_amount。"
        )
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    df["net_mf_amount"] = pd.to_numeric(df["net_mf_amount"], errors="coerce")
    amount_wan = (df["amount"] / 10.0).mask(df["amount"] == 0.0)
    df["net_mf_rate"] = (df["net_mf_amount"] / amount_wan * 100.0).replace([np.inf, -np.inf], np.nan)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    """Broad risk filter for net-moneyflow pullback entries."""
    from config import get_config
    from data import compute_trade_date_offset

    cfg = get_config()
    start_date = str(cfg.backtest.start_time)
    end_date = str(cfg.backtest.end_time)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    if offset_days > 0:
        start_date, end_date = compute_trade_date_offset(
            start_date,
            end_date,
            offset_days,
            exchange=cfg.tushare.exchange,
            cal_start=cfg.tushare.trade_cal_start,
            cal_end=cfg.tushare.trade_cal_end,
            allow_clamp=True,
            stock_code=stock_code,
            cfg=cfg,
        )

    index_df = read_index_for_timing(
        "399006.SZ",
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "open", "high", "low"],
        cfg=cfg,
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")
    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ret10"] = index_df["close"].pct_change(10)
    index_df["ret20"] = index_df["close"].pct_change(20)
    index_df["time_ok"] = ((index_df["ret10"] > -0.08) & (index_df["ret20"] > -0.12)).fillna(False)
    return index_df[["trade_date", "time_ok"]]


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    """
    Net moneyflow rotation strategy.

    The entry pool is deliberately broad, then TopN is dominated by
    `net_mf_amount` and its amount-normalized rate. The strategy buys current
    money-flow names in a non-extended mid-trend context and lets the flow work
    while cutting positions when the money push fails.
    """
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)

    validate_no_duplicate_dates(df)
    validate_required_columns(df)
    _require_net_mf_amount(df)

    for col in ("open", "high", "low", "close", "volume", "amount", "net_mf_amount", "net_mf_rate"):
        df[col] = pd.to_numeric(df[col], errors="coerce")

    prev_close = pd.to_numeric(df["pre_close"], errors="coerce") if "pre_close" in df.columns else df["close"].shift(1)
    if "pct_chg" in df.columns:
        df["pct_chg_used"] = pd.to_numeric(df["pct_chg"], errors="coerce")
    else:
        df["pct_chg_used"] = (df["close"] / prev_close - 1.0) * 100.0
    df["pct_chg_used"] = df["pct_chg_used"].replace([np.inf, -np.inf], np.nan)

    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_10"] = df["close"].pct_change(10)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["ma5"] = df["close"].rolling(5, min_periods=5).mean()
    df["ma10"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["ma120"] = df["close"].rolling(120, min_periods=120).mean()
    df["hhv10_prev"] = df["close"].shift(1).rolling(10, min_periods=10).max()
    df["hhv20_prev"] = df["close"].shift(1).rolling(20, min_periods=20).max()
    df["high20_prev"] = df["high"].shift(1).rolling(20, min_periods=20).max()

    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["vol_ma30"] = df["volume"].rolling(30, min_periods=30).mean()
    df["vol_ratio30"] = (df["volume"] / df["vol_ma30"]).replace([np.inf, -np.inf], np.nan)
    df["amount_ma20"] = df["amount"].rolling(20, min_periods=20).mean()
    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["range_pct"] = ((df["high"] - df["low"]) / df["close"]).replace([np.inf, -np.inf], np.nan)
    df["close_pos"] = ((df["close"] - df["low"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    df["body_pct"] = ((df["close"] - df["open"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    df["body_pct_abs"] = ((df["close"] - df["open"]).abs() / candle_range).replace([np.inf, -np.inf], np.nan)
    lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0)
    df["lower_shadow_pct"] = (lower_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)
    df["upper_shadow_pct"] = (upper_shadow / candle_range).replace([np.inf, -np.inf], np.nan)

    df["mf_abs_share"] = (df["net_mf_amount"] / (df["amount"] / 10.0)).replace([np.inf, -np.inf], np.nan)
    df["mf_ma3"] = df["net_mf_amount"].rolling(3, min_periods=3).mean()
    df["mf_ma5"] = df["net_mf_amount"].rolling(5, min_periods=5).mean()
    df["mf_ma10"] = df["net_mf_amount"].rolling(10, min_periods=10).mean()
    df["rate_ma3"] = df["net_mf_rate"].rolling(3, min_periods=3).mean()
    df["rate_ma5"] = df["net_mf_rate"].rolling(5, min_periods=5).mean()
    df["rate_ma10"] = df["net_mf_rate"].rolling(10, min_periods=10).mean()
    positive_mf = df["net_mf_amount"].where(df["net_mf_amount"] > 0.0)
    positive_rate = df["net_mf_rate"].where(df["net_mf_rate"] > 0.0)
    df["mf_max20_prev"] = positive_mf.shift(1).rolling(20, min_periods=20).max()
    df["rate_max20_prev"] = positive_rate.shift(1).rolling(20, min_periods=20).max()
    df["mf_vs20"] = (df["net_mf_amount"] / df["mf_max20_prev"]).replace([np.inf, -np.inf], np.nan)
    df["rate_vs20"] = (df["net_mf_rate"] / df["rate_max20_prev"]).replace([np.inf, -np.inf], np.nan)
    df["mf_surge"] = (df["net_mf_rate"] - df["rate_ma5"]).replace([np.inf, -np.inf], np.nan)
    df["mf_accel"] = (df["mf_ma3"] - df["mf_ma10"]).replace([np.inf, -np.inf], np.nan)

    ret5_score = df["ret_5"].clip(lower=-0.10, upper=0.25)
    trend_score = (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.08, upper=0.25)
    flow_score = (
        0.0012 * df["net_mf_amount"].clip(lower=-5_000.0, upper=35_000.0)
        + 0.25 * df["net_mf_rate"].clip(lower=-10.0, upper=35.0)
        + 0.70 * df["rate_ma3"].clip(lower=-5.0, upper=25.0)
        + 0.80 * df["mf_vs20"].clip(lower=0.0, upper=3.0)
        + 0.60 * df["rate_vs20"].clip(lower=0.0, upper=3.0)
        + 1.80 * df["mf_abs_share"].clip(lower=-0.08, upper=0.30)
    )
    df["score"] = (
        flow_score
        + 0.60 * trend_score
        + 0.40 * ret5_score
        + 0.70 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 0.35 * df["body_pct"].clip(lower=-1.0, upper=1.0)
        - 0.8 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    )
    df["score"] = pd.to_numeric(df["score"], errors="coerce").replace([np.inf, -np.inf], np.nan)
    df["score"] = df["score"].fillna(-1e9).astype(float)

    apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=bool(STRATEGY_META.get("use_index_timing", False)),
        apply_filter=False,
    )

    mid_trend = (
        (df["ma20"] > df["ma60"])
        & (df["ret_60"] > -0.05)
        & (df["ret_20"] < 0.60)
    )
    not_extended = (
        (df["ret_20"] < 0.25)
        & (df["ret_5"] < 0.18)
        & (df["ret_5"] > -0.08)
        & (df["pct_chg_used"] < 18.0)
        & (df["pct_chg_used"] > -12.0)
    )
    flow_present = (
        (df["net_mf_amount"] > 1_500.0)
        & (df["net_mf_rate"] > 4.0)
        & (df["mf_abs_share"] > 0.04)
    )
    flow_quality = (
        ((df["net_mf_amount"] >= 4_000.0) & (df["net_mf_rate"] >= 8.0))
        | ((df["mf_ma3"] > 1_000.0) & (df["rate_ma3"] > 3.0) & (df["mf_surge"] > 1.0))
    )
    price_quality = (
        (df["close"] > df["ma20"] * 0.98)
        & (df["ret_1"] > -0.012)
        & (df["ret_1"] < 0.070)
        & (df["close_pos"] >= 0.55)
        & (df["body_pct"] > -0.20)
        & (df["upper_shadow_pct"] <= 0.36)
        & (df["vol_ratio"] >= 0.50)
        & (df["vol_ratio"] <= 3.60)
    )
    liquidity_ok = df["amount_ma20"] > 8_000.0
    buy_cond = mid_trend & not_extended & flow_present & flow_quality & price_quality & liquidity_ok
    df["entry_tag"] = np.where(buy_cond, "flow_rotation", "")

    timed_exit = buy_cond.shift(15, fill_value=False).astype(bool)
    flow_exit = (
        (df["net_mf_rate"] < -12.0)
        & (df["rate_ma3"] < -3.0)
        & (df["close"] < df["ma10"])
    )
    price_exit = (
        (df["ret_1"] <= -0.070)
        | (df["ret_5"] <= -0.115)
        | (df["ret_5"] >= 0.125)
        | ((df["ret_10"] >= 0.080) & (df["close"] < df["ma10"]))
        | ((df["close"] < df["ma20"] * 0.945) & (df["ret_3"] < -0.035))
    )
    sell_cond = (timed_exit | flow_exit | price_exit).fillna(False)
    buy_cond = buy_cond.fillna(False)

    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    return df


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_time_ok=build_time_ok,
)
