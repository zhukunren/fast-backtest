from __future__ import annotations

import numpy as np
import pandas as pd

from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
)
from core.market_timing import _should_apply_timing_in_trade_func, apply_timing_filter, read_index_cached
from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails


STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_index_timing": True,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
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
    """Market filter: avoid only broad fast drawdowns."""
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
        )

    index_df = read_index_cached(
        "399006.SZ",
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "open", "high", "low"],
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")
    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ret10"] = index_df["close"].pct_change(10)
    index_df["ret20"] = index_df["close"].pct_change(20)
    index_df["time_ok"] = ((index_df["ret10"] > -0.10) & (index_df["ret20"] > -0.16)).fillna(False)
    return index_df[["trade_date", "time_ok"]]


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    """
    Sparse net-mf new-high strategy.

    Entry is led by `net_mf_amount`: a current-day net inflow must break above
    its own recent positive-flow range while short-term flow remains persistent.
    Price and volume only reject broken, illiquid or overheated setups.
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
    df["ma5"] = df["close"].rolling(5, min_periods=5).mean()
    df["ma10"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["hhv10_prev"] = df["close"].shift(1).rolling(10, min_periods=10).max()
    df["hhv20_prev"] = df["close"].shift(1).rolling(20, min_periods=20).max()

    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["amount_ma20"] = df["amount"].rolling(20, min_periods=20).mean()

    df["mf_ma3"] = df["net_mf_amount"].rolling(3, min_periods=3).mean()
    df["mf_ma5"] = df["net_mf_amount"].rolling(5, min_periods=5).mean()
    df["mf_ma10"] = df["net_mf_amount"].rolling(10, min_periods=10).mean()
    df["rate_ma3"] = df["net_mf_rate"].rolling(3, min_periods=3).mean()
    df["rate_ma5"] = df["net_mf_rate"].rolling(5, min_periods=5).mean()
    df["rate_ma10"] = df["net_mf_rate"].rolling(10, min_periods=10).mean()
    df["mf_pos5"] = (df["net_mf_amount"] > 0.0).rolling(5, min_periods=5).sum()
    df["rate_gt5_5"] = (df["net_mf_rate"] > 5.0).rolling(5, min_periods=5).sum()
    df["rate_gt8_10"] = (df["net_mf_rate"] > 8.0).rolling(10, min_periods=10).sum()
    df["mf_surge"] = (df["net_mf_rate"] - df["rate_ma5"]).replace([np.inf, -np.inf], np.nan)
    df["mf_accel"] = (df["mf_ma3"] - df["mf_ma10"]).replace([np.inf, -np.inf], np.nan)
    df["rate_accel"] = (df["rate_ma3"] - df["rate_ma10"]).replace([np.inf, -np.inf], np.nan)
    df["mf_share"] = (df["mf_ma5"] / (df["amount_ma20"] / 10.0)).replace([np.inf, -np.inf], np.nan)

    positive_mf = df["net_mf_amount"].where(df["net_mf_amount"] > 0.0)
    positive_rate = df["net_mf_rate"].where(df["net_mf_rate"] > 0.0)
    df["mf_max20_prev"] = positive_mf.shift(1).rolling(20, min_periods=20).max()
    df["rate_max20_prev"] = positive_rate.shift(1).rolling(20, min_periods=20).max()
    df["mf_vs20"] = (df["net_mf_amount"] / df["mf_max20_prev"]).replace([np.inf, -np.inf], np.nan)
    df["rate_vs20"] = (df["net_mf_rate"] / df["rate_max20_prev"]).replace([np.inf, -np.inf], np.nan)

    price_gap = ((df["close"] / df["ma20"]) - 1.0).replace([np.inf, -np.inf], np.nan)
    trend_gap = ((df["ma10"] / df["ma20"]) - 1.0).replace([np.inf, -np.inf], np.nan)
    breakout_gap = ((df["close"] / df["hhv20_prev"]) - 1.0).replace([np.inf, -np.inf], np.nan)
    moneyflow_score = (
        1.5 * df["net_mf_rate"].clip(lower=-5.0, upper=30.0)
        + 1.0 * df["mf_surge"].clip(lower=-5.0, upper=20.0)
        + 2.0 * df["mf_vs20"].clip(lower=0.0, upper=3.0)
        + 2.0 * df["rate_vs20"].clip(lower=0.0, upper=3.0)
        + 0.0012 * df["mf_accel"].clip(lower=-2000.0, upper=12000.0)
        + 0.8 * df["rate_accel"].clip(lower=-5.0, upper=12.0)
        + 0.9 * df["mf_pos5"].clip(lower=0.0, upper=5.0)
        + 0.6 * df["rate_gt5_5"].clip(lower=0.0, upper=5.0)
        + 30.0 * df["mf_share"].clip(lower=-0.04, upper=0.10)
    )
    price_quality_score = (
        20.0 * price_gap.clip(lower=-0.08, upper=0.16)
        + 25.0 * trend_gap.clip(lower=-0.04, upper=0.10)
        + 10.0 * breakout_gap.clip(lower=-0.12, upper=0.08)
        + 2.0 * df["vol_ratio"].clip(lower=0.0, upper=3.0)
        - 0.8 * df["pct_chg_used"].clip(lower=0.0, upper=8.0)
    )
    df["score"] = moneyflow_score + price_quality_score
    df["score"] = pd.to_numeric(df["score"], errors="coerce").replace([np.inf, -np.inf], np.nan)
    df["score"] = df["score"].fillna(-1e9).astype(float)

    apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=bool(STRATEGY_META.get("use_index_timing", False)),
        apply_filter=_should_apply_timing_in_trade_func(),
    )

    flow_regime = (
        (df["mf_ma5"] > 0.0)
        & (df["rate_ma5"] > 1.5)
        & (df["mf_pos5"] >= 3.0)
        & (df["rate_gt5_5"] >= 1.0)
    )
    flow_pulse = (
        (df["net_mf_amount"] > 1500.0)
        & (df["net_mf_rate"] > 8.5)
        & (df["mf_max20_prev"] > 400.0)
        & (df["rate_max20_prev"] > 3.5)
        & (df["mf_vs20"] > 1.0)
        & (df["rate_vs20"] > 1.0)
        & (df["mf_surge"] > 0.0)
    )
    price_confirm = (
        (df["close"] > df["ma20"] * 0.98)
        & (df["ma10"] >= df["ma20"] * 0.992)
        & (df["close"] >= df["hhv10_prev"] * 0.975)
        & (df["ret_10"] > -0.06)
        & (df["pct_chg_used"] < 7.5)
        & (df["pct_chg_used"] > -2.0)
    )
    liquidity_ok = (
        (df["amount_ma20"] > 12_000.0)
        & (df["vol_ratio"] > 0.75)
        & (df["vol_ratio"] < 3.80)
    )
    buy_cond = flow_regime & flow_pulse & price_confirm & liquidity_ok

    timed_exit = buy_cond.shift(4, fill_value=False).astype(bool)
    flow_decay_exit = (
        (df["rate_ma3"] < 0.6)
        | (df["rate_accel"] < -0.7)
        | ((df["net_mf_rate"] < -3.0) & (df["rate_ma3"] < 1.0))
    )
    price_exit = (
        (df["close"] < df["ma10"])
        | (df["ret_3"] <= -0.04)
        | (df["ret_1"] <= -0.032)
        | (df["ret_3"] >= 0.05)
    )
    sell_cond = (timed_exit | flow_decay_exit | price_exit).fillna(False)
    buy_cond = buy_cond.fillna(False)

    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    return df


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_time_ok=build_time_ok,
)
