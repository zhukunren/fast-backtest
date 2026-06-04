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


STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_index_timing": False,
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
_AMOUNT_10Y_THRESHOLD_THOUSAND_YUAN = 1_000_000.0
_NET_AMOUNT_THRESHOLD_WAN_YUAN = 1_000.0
_NET_AMOUNT_RATE_THRESHOLD = 10.0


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


def _numeric(df: pd.DataFrame, column: str) -> pd.Series:
    return pd.to_numeric(df[column], errors="coerce")


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    """
    Main-moneyflow breakout strategy.

    Assumptions:
    - amount follows the project update script / TuShare convention: thousand yuan.
    - net_amount is in ten-thousand yuan. The project updater writes it as
      net_mf_amount, which is normalized here when net_amount is absent.
    - net_amount_rate is a percent value, so 10 means 10%; it is derived from
      net_amount / amount when the database omits the ratio column.
    """
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)

    validate_no_duplicate_dates(df)
    validate_required_columns(df)
    _prepare_moneyflow_columns(df)

    for col in ("open", "high", "low", "close", "volume", "amount", "net_amount", "net_amount_rate"):
        df[col] = _numeric(df, col)

    prev_close = _numeric(df, "pre_close") if "pre_close" in df.columns else df["close"].shift(1)
    prev_volume = df["volume"].shift(1)
    if "pct_chg" in df.columns:
        df["pct_chg_used"] = _numeric(df, "pct_chg")
    else:
        df["pct_chg_used"] = (df["close"] / prev_close - 1.0) * 100.0
    df["pct_chg_used"] = df["pct_chg_used"].replace([np.inf, -np.inf], np.nan)

    df["ma5"] = df["close"].rolling(5, min_periods=5).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["ma120"] = df["close"].rolling(120, min_periods=120).mean()
    df["ma250"] = df["close"].rolling(250, min_periods=250).mean()
    df["hhv_close_5"] = df["close"].rolling(5, min_periods=5).max()

    df["amount_5d_max"] = df["amount"].rolling(5, min_periods=5).max()
    df["net_rate_gt10"] = df["net_amount_rate"] > _NET_AMOUNT_RATE_THRESHOLD
    df["net_rate_gt10_count_5d"] = df["net_rate_gt10"].rolling(5, min_periods=5).sum()
    df["is_high_open"] = df["open"] > prev_close
    df["volume_gt_ref1"] = df["volume"] > prev_volume
    df["close_is_5d_high"] = df["close"] >= df["hhv_close_5"]

    close_above_long_ma = (
        (df["close"] > df["ma60"])
        & (df["close"] > df["ma120"])
        & (df["close"] > df["ma250"])
    )
    amount_5d_ok = df["amount_5d_max"] < _AMOUNT_10Y_THRESHOLD_THOUSAND_YUAN
    net_flow_5d_ok = df["net_rate_gt10_count_5d"] >= 2
    today_net_rate_ok = df["net_amount_rate"] > _NET_AMOUNT_RATE_THRESHOLD
    today_gain_ok = df["pct_chg_used"] < 8.0
    today_net_amount_ok = df["net_amount"] > _NET_AMOUNT_THRESHOLD_WAN_YUAN

    buy_cond = (
        amount_5d_ok
        & net_flow_5d_ok
        & today_net_rate_ok
        & today_gain_ok
        & today_net_amount_ok
        & close_above_long_ma
        & df["is_high_open"]
        & df["volume_gt_ref1"]
        & df["close_is_5d_high"]
    )

    volume_ratio = (df["volume"] / prev_volume).replace([np.inf, -np.inf], np.nan)
    trend_buffer = ((df["close"] / df["ma60"]) - 1.0).replace([np.inf, -np.inf], np.nan)
    df["score"] = (
        2.0 * df["net_amount_rate"].clip(lower=0.0, upper=40.0)
        + 0.01 * df["net_amount"].clip(lower=0.0, upper=20_000.0)
        + 10.0 * volume_ratio.sub(1.0).clip(lower=0.0, upper=5.0)
        + 30.0 * trend_buffer.clip(lower=0.0, upper=0.5)
        - 1.5 * df["pct_chg_used"].clip(lower=0.0, upper=8.0)
    )
    df["score"] = pd.to_numeric(df["score"], errors="coerce").replace([np.inf, -np.inf], np.nan)
    df["score"] = df["score"].fillna(-1e9).astype(float)

    timed_exit = buy_cond.shift(5, fill_value=False).astype(bool)
    trend_exit = df["close"] < df["ma60"]
    flow_exit = (df["net_amount_rate"] < 0.0) & (df["close"] < df["ma5"])
    sell_cond = ((timed_exit & ~buy_cond) | trend_exit | flow_exit).fillna(False)
    buy_cond = buy_cond.fillna(False)

    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    return df


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
)
