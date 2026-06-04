from __future__ import annotations

from data.timing_readers import (
    read_index_for_timing,
)

import os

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


_NET_AMOUNT_ALIASES = ("net_amount", "net_mf_amount")


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return float(default)
    try:
        return float(raw)
    except Exception:
        return float(default)


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return int(default)
    try:
        return int(raw)
    except Exception:
        return int(default)


def _first_present_column(df: pd.DataFrame, names: tuple[str, ...]) -> str | None:
    for name in names:
        if name in df.columns:
            return name
    return None


def _prepare_moneyflow_columns(df: pd.DataFrame) -> None:
    missing: list[str] = []
    if "amount" not in df.columns:
        missing.append("amount")

    net_col = _first_present_column(df, _NET_AMOUNT_ALIASES)
    if net_col is None:
        missing.append("net_amount/net_mf_amount")

    if missing:
        raise ValueError(
            "策略缺少资金流字段: "
            f"{missing}. 请在 config.ini 的 [mysql] daily_fields 中配置 "
            "amount, net_mf_amount；如库内已有 net_amount/net_amount_rate 也可直接配置对应字段。"
        )

    if net_col != "net_amount":
        df["net_amount"] = df[net_col]

    if "net_amount_rate" not in df.columns:
        amount_wan = pd.to_numeric(df["amount"], errors="coerce") / 10.0
        amount_wan = amount_wan.mask(amount_wan == 0.0)
        net_amount = pd.to_numeric(df["net_amount"], errors="coerce")
        df["net_amount_rate"] = (net_amount / amount_wan) * 100.0


def build_time_ok(stock_code: str) -> pd.DataFrame:
    """Broad market filter for moneyflow-following entries."""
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
        columns=["trade_date", "close", "high", "low", "open", "volume"],
        cfg=cfg,
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")

    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
    index_df["ret10"] = index_df["close"].pct_change(10)
    index_df["ret20"] = index_df["close"].pct_change(20)
    index_df["time_ok"] = (
        (index_df["close"] >= index_df["ma20"] * 0.97)
        & (index_df["ret10"] > -0.10)
        & (index_df["ret20"] > -0.16)
    ).fillna(False)
    return index_df[["trade_date", "time_ok"]]


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    """
    Main-moneyflow regime strategy.

    This strategy is built around capital inflow intensity, persistence and
    acceleration. Price is used as confirmation, not as the primary driver.
    """
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)

    validate_no_duplicate_dates(df)
    validate_required_columns(df)
    _prepare_moneyflow_columns(df)

    for col in ("open", "high", "low", "close", "volume", "amount", "net_amount", "net_amount_rate"):
        df[col] = pd.to_numeric(df[col], errors="coerce")

    prev_close = pd.to_numeric(df["pre_close"], errors="coerce") if "pre_close" in df.columns else df["close"].shift(1)
    if "pct_chg" in df.columns:
        df["pct_chg_used"] = pd.to_numeric(df["pct_chg"], errors="coerce")
    else:
        df["pct_chg_used"] = (df["close"] / prev_close - 1.0) * 100.0
    df["pct_chg_used"] = df["pct_chg_used"].replace([np.inf, -np.inf], np.nan)

    pulse_rate_min = _env_float("MF_PULSE_RATE_MIN", 10.0)
    pulse_rate_ma5_min = _env_float("MF_PULSE_RATE_MA5_MIN", 2.0)
    pulse_amount_min = _env_float("MF_PULSE_AMOUNT_MIN", 1800.0)
    prev_amount_floor = _env_float("MF_PREV_AMOUNT_FLOOR", 500.0)
    prev_rate_floor = _env_float("MF_PREV_RATE_FLOOR", 4.0)
    pulse_amount_vs20_min = _env_float("MF_PULSE_AMOUNT_VS20_MIN", 1.1)
    pulse_rate_vs20_min = _env_float("MF_PULSE_RATE_VS20_MIN", 1.05)
    persist_pos5 = _env_int("MF_PERSIST_POS5", 3)
    persist_gt5_5 = _env_int("MF_PERSIST_GT5_5", 1)
    breakout_buffer = _env_float("MF_BREAKOUT_BUFFER", 0.985)
    trend_gap20 = _env_float("MF_TREND_GAP20", -0.01)
    max_daily_gain = _env_float("MF_MAX_DAILY_GAIN", 7.0)
    min_daily_gain = _env_float("MF_MIN_DAILY_GAIN", -1.5)
    hold_days = _env_int("MF_HOLD_DAYS", 4)
    exit_rate3 = _env_float("MF_EXIT_RATE3", 0.8)
    exit_accel = _env_float("MF_EXIT_ACCEL", -0.8)
    exit_today_rate = _env_float("MF_EXIT_TODAY_RATE", -3.0)
    take_profit_3 = _env_float("MF_TAKE_PROFIT_3", 0.05)
    stop_loss_3 = _env_float("MF_STOP_LOSS_3", -0.04)
    stop_loss_1 = _env_float("MF_STOP_LOSS_1", -0.032)

    df["ma5"] = df["close"].rolling(5, min_periods=5).mean()
    df["ma10"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["hhv_close_10"] = df["close"].shift(1).rolling(10, min_periods=10).max()
    df["hhv_close_20"] = df["close"].shift(1).rolling(20, min_periods=20).max()

    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_10"] = df["close"].pct_change(10)
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["amount_ma20"] = df["amount"].rolling(20, min_periods=20).mean()

    df["net_amount_ma3"] = df["net_amount"].rolling(3, min_periods=3).mean()
    df["net_amount_ma5"] = df["net_amount"].rolling(5, min_periods=5).mean()
    df["net_amount_ma10"] = df["net_amount"].rolling(10, min_periods=10).mean()
    df["net_rate_ma3"] = df["net_amount_rate"].rolling(3, min_periods=3).mean()
    df["net_rate_ma5"] = df["net_amount_rate"].rolling(5, min_periods=5).mean()
    df["net_rate_ma10"] = df["net_amount_rate"].rolling(10, min_periods=10).mean()

    df["net_pos_count_5"] = (df["net_amount"] > 0.0).rolling(5, min_periods=5).sum()
    df["net_pos_count_10"] = (df["net_amount"] > 0.0).rolling(10, min_periods=10).sum()
    df["net_rate_gt5_count_5"] = (df["net_amount_rate"] > 5.0).rolling(5, min_periods=5).sum()
    df["net_rate_gt8_count_10"] = (df["net_amount_rate"] > 8.0).rolling(10, min_periods=10).sum()
    df["net_amount_pos"] = df["net_amount"].where(df["net_amount"] > 0.0)
    df["net_rate_pos"] = df["net_amount_rate"].where(df["net_amount_rate"] > 0.0)
    df["net_amount_max20_prev"] = df["net_amount_pos"].shift(1).rolling(20, min_periods=20).max()
    df["net_rate_max20_prev"] = df["net_rate_pos"].shift(1).rolling(20, min_periods=20).max()

    df["flow_accel"] = (df["net_amount_ma3"] - df["net_amount_ma10"]).replace([np.inf, -np.inf], np.nan)
    df["flow_rate_accel"] = (df["net_rate_ma3"] - df["net_rate_ma10"]).replace([np.inf, -np.inf], np.nan)
    df["flow_impulse"] = (df["net_amount"] / df["net_amount_ma5"]).replace([np.inf, -np.inf], np.nan)
    df["flow_share"] = (df["net_amount_ma5"] / (df["amount_ma20"] / 10.0)).replace([np.inf, -np.inf], np.nan)
    df["pulse_jump"] = (df["net_amount_rate"] - df["net_rate_ma5"]).replace([np.inf, -np.inf], np.nan)
    df["pulse_amount_ratio"] = (df["net_amount"] / df["net_amount_ma10"]).replace([np.inf, -np.inf], np.nan)
    df["pulse_amount_vs20"] = (df["net_amount"] / df["net_amount_max20_prev"]).replace([np.inf, -np.inf], np.nan)
    df["pulse_rate_vs20"] = (df["net_amount_rate"] / df["net_rate_max20_prev"]).replace([np.inf, -np.inf], np.nan)

    df["price_confirm"] = ((df["close"] / df["ma20"]) - 1.0).replace([np.inf, -np.inf], np.nan)
    df["trend_confirm"] = ((df["ma10"] / df["ma20"]) - 1.0).replace([np.inf, -np.inf], np.nan)

    flow_strength_score = (
        1.6 * df["net_amount_rate"].clip(lower=-5.0, upper=30.0)
        + 1.0 * df["pulse_jump"].clip(lower=-5.0, upper=20.0)
        + 2.5 * df["pulse_amount_vs20"].clip(lower=0.0, upper=3.0)
        + 2.5 * df["pulse_rate_vs20"].clip(lower=0.0, upper=3.0)
    )
    flow_persist_score = (
        1.2 * df["net_pos_count_5"].clip(lower=0.0, upper=5.0)
        + 0.8 * df["net_rate_gt5_count_5"].clip(lower=0.0, upper=5.0)
        + 0.6 * df["net_rate_gt8_count_10"].clip(lower=0.0, upper=10.0)
    )
    flow_accel_score = (
        0.0015 * df["flow_accel"].clip(lower=-2000.0, upper=12000.0)
        + 1.0 * df["flow_rate_accel"].clip(lower=-5.0, upper=12.0)
        + 3.0 * df["flow_impulse"].clip(lower=0.0, upper=5.0)
        + 40.0 * df["flow_share"].clip(lower=-0.05, upper=0.10)
    )
    breakout_score = 20.0 * ((df["close"] / df["hhv_close_20"]) - 1.0).clip(lower=-0.12, upper=0.10)
    confirm_score = (
        35.0 * df["price_confirm"].clip(lower=-0.08, upper=0.18)
        + 30.0 * df["trend_confirm"].clip(lower=-0.05, upper=0.10)
        + 5.0 * df["vol_ratio"].clip(lower=0.0, upper=3.0)
        + breakout_score
        - 1.0 * df["pct_chg_used"].clip(lower=0.0, upper=8.0)
    )
    df["score"] = flow_strength_score + flow_persist_score + flow_accel_score + confirm_score
    df["score"] = pd.to_numeric(df["score"], errors="coerce").replace([np.inf, -np.inf], np.nan)
    df["score"] = df["score"].fillna(-1e9).astype(float)

    _ = apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=bool(STRATEGY_META.get("use_index_timing", False)),
        apply_filter=False,
    )

    inflow_regime = (
        (df["net_amount_ma5"] > 0.0)
        & (df["net_rate_ma5"] > pulse_rate_ma5_min)
        & (df["net_pos_count_5"] >= float(persist_pos5))
        & (df["net_rate_gt5_count_5"] >= float(persist_gt5_5))
    )
    inflow_accel = (
        (df["net_amount"] > pulse_amount_min)
        & (df["net_amount_rate"] > pulse_rate_min)
        & (df["net_amount_max20_prev"] > prev_amount_floor)
        & (df["net_rate_max20_prev"] > prev_rate_floor)
        & (df["pulse_amount_vs20"] > pulse_amount_vs20_min)
        & (df["pulse_rate_vs20"] > pulse_rate_vs20_min)
        & (df["pulse_jump"] > 0.0)
    )
    price_confirm = (
        (df["close"] > df["ma20"] * (1.0 + trend_gap20))
        & (df["ma10"] >= df["ma20"] * 0.995)
        & (df["close"] >= df["hhv_close_10"] * breakout_buffer)
        & (df["ret_10"] > -0.05)
        & (df["pct_chg_used"] < max_daily_gain)
        & (df["pct_chg_used"] > min_daily_gain)
    )
    liquidity_ok = (
        (df["amount_ma20"] > 15_000.0)
        & (df["vol_ratio"] > 0.8)
        & (df["vol_ratio"] < 3.5)
    )

    buy_cond = inflow_regime & inflow_accel & price_confirm & liquidity_ok

    timed_exit = buy_cond.shift(hold_days, fill_value=False).astype(bool)
    flow_decay_exit = (
        (df["net_rate_ma3"] < exit_rate3)
        | (df["flow_rate_accel"] < exit_accel)
        | ((df["net_amount_rate"] < exit_today_rate) & (df["net_rate_ma3"] < 1.0))
    )
    price_exit = (
        (df["close"] < df["ma10"])
        | (df["ret_3"] <= stop_loss_3)
        | (df["ret_1"] <= stop_loss_1)
        | (df["ret_3"] >= take_profit_3)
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
