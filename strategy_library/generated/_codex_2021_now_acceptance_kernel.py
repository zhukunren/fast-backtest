from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from strategies.api import apply_guardrails
from strategies.api import create_strategy_class
from strategies.api import finalize_signals
from strategies.api import PANEL_SORTED_ATTR

from strategy_library.generated.codex_2024_now_ret400_win55_2x2 import (
    FEATURE_COLUMNS,
    REPEAT_FAILURE_CODES,
    STRATEGY_LIMITS,
    _add_single_stock_features,
    _prepare_frame,
    build_market_features,
    build_panel_features,
)


@dataclass(frozen=True)
class AcceptanceParams:
    style: str
    name: str
    hypothesis: str
    market_pos_min: float = 0.535
    market_strong_min: float = 0.035
    market_strong_max: float = 0.150
    market_limit_max: float = 0.200
    market_ret5_min: float = -0.025
    market_ret20_min: float = -0.080
    market_ret20_max: float = 1.000
    ma10_vs_ma20_min: float = 0.985
    ma20_slope5_min: float = -0.015
    ret1_min: float = 0.080
    ret1_max: float = 0.185
    ret3_min: float = 0.125
    ret5_min: float = 0.165
    ret5_max: float = 0.560
    ret20_min: float = 0.020
    prev_ret1_min: float = -0.005
    close_pos_min: float = 0.735
    body_pct_min: float = 0.240
    upper_shadow_max: float = 0.270
    vol_ratio_min: float = 1.180
    vol_ratio_max: float = 4.200
    amount_ratio_min: float = 0.850
    amount_ma20_min: float = 3500.0
    accept_rank_max: float = 14.0
    cooldown_days: int = 5
    time_exit_days: int = 5
    take_profit_ret2: float = 0.034
    take_profit_ret3: float = 0.072
    stop_loss_ret2: float = -0.055
    stop_loss_ma10_mult: float = 0.960
    score_ret5_weight: float = 0.20
    score_amount_weight: float = 0.0
    score_breadth_weight: float = 0.10
    score_rank_penalty: float = 0.025


def _base_meta(params: AcceptanceParams) -> dict[str, Any]:
    return {
        "name": params.name,
        "hypothesis": params.hypothesis,
        "required_fields": [
            "trade_date",
            "stock_code",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "amount",
        ],
        "universe_assumption": {
            "source": "config.backtest",
            "locked": True,
            "prefixes": ["300", "301", "688"],
            "filters": {"exclude_bj": True, "exclude_st": True},
            "notes": "Growth-board symbols from the local daily panel are in scope.",
        },
        "validation": {
            "train_period": ["2021-01-01", "2024-12-31"],
            "test_period": ["2025-01-01", "2026-07-27"],
            "diagnostic_window": "2021-01-04 through 2026-07-22 on local stock_daily.parquet",
            "canonical_engine": "slot_broker",
            "promotion_note": "Discovery candidate only; requires sealed validation before promotion.",
        },
        "expected_market_regimes": [
            "broad growth-board impulse days",
            "moderate risk-on rebounds after consolidation",
            "short holding windows where next-bar liquidity remains available",
        ],
        "sort_spec": ["-score"],
        "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
        "use_index_timing": False,
        "use_board_timing": False,
        "board_index_codes": [],
        "require_board_member": False,
        "use_market_features": True,
        "market_rank_specs": [
            {
                "feature_col": "mf_acceptance_score",
                "rank_col": "accept_rank",
                "pct_col": "accept_pct_rank",
                "count_col": "accept_rank_count",
                "ascending": False,
            }
        ],
        "market_aggregate_specs": [
            {"source_col": "mf_growth_is_up", "output_col": "market_pos_ratio", "agg": "mean"},
            {"source_col": "mf_growth_is_strong", "output_col": "market_strong_ratio", "agg": "mean"},
            {"source_col": "mf_growth_is_limit_like", "output_col": "market_limit_ratio", "agg": "mean"},
            {"source_col": "mf_growth_ret_5", "output_col": "market_median_ret_5", "agg": "median"},
            {"source_col": "mf_growth_ret_20", "output_col": "market_median_ret_20", "agg": "median"},
        ],
        "market_feature_passthrough_cols": [],
        "portfolio_num_j": 3,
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


def _semantics(params: AcceptanceParams) -> dict[str, str]:
    return {
        "style": params.style,
        "holding_period": "1-5 trading days",
        "market": "A-share growth boards",
        "timeframe": "daily",
        "core_signal": "strict acceptance-day range expansion confirmed by same-date growth-board breadth",
    }


def _description(params: AcceptanceParams) -> dict[str, str]:
    return {
        "entry": params.hypothesis,
        "exit": (
            f"Time exit after {params.time_exit_days} trading days, profit exit at ret2>="
            f"{params.take_profit_ret2:.3f} or ret3>={params.take_profit_ret3:.3f}, and failed-acceptance stop."
        ),
        "ranking": "Cross-sectional acceptance score with return acceleration, close quality, turnover, and rank penalty.",
        "data": "Uses OHLCV and amount only; market breadth and ranks are computed from the daily panel.",
    }


def _build_raw_signal_conditions(
    df: pd.DataFrame,
    params: AcceptanceParams,
) -> tuple[pd.Series, pd.Series, pd.Series]:
    growth_board = df["stock_code"].astype(str).str.startswith(("300", "301", "688"))
    stock_quality_ok = ~df["stock_code"].astype(str).str.upper().isin(REPEAT_FAILURE_CODES)
    breadth_ok = (
        (df["market_pos_ratio"] >= params.market_pos_min)
        & (df["market_strong_ratio"] >= params.market_strong_min)
        & (df["market_strong_ratio"] <= params.market_strong_max)
        & (df["market_limit_ratio"] <= params.market_limit_max)
        & (df["market_median_ret_5"] >= params.market_ret5_min)
        & (df["market_median_ret_20"] >= params.market_ret20_min)
        & (df["market_median_ret_20"] <= params.market_ret20_max)
    )
    trend_ok = (
        (df["close"] > df["ma20"])
        & (df["ma5"] > df["ma10"])
        & (df["ma10"] >= df["ma20"] * params.ma10_vs_ma20_min)
        & (df["ma20_slope5"] >= params.ma20_slope5_min)
    )
    amount_expansion_ok = df["amount_ratio"] >= params.amount_ratio_min
    if params.style == "amount_absorption":
        efficient_absorption = (
            (df["amount_ratio"] >= 1.50)
            & (df["accept_rank"] <= 5.0)
            & (df["close_pos"] >= 0.90)
            & (df["body_pct"] >= 0.85)
        )
        amount_expansion_ok = amount_expansion_ok | efficient_absorption
    acceptance_day = (
        df["ret_1"].between(params.ret1_min, params.ret1_max)
        & (df["ret_3"] >= params.ret3_min)
        & (df["ret_5"] >= params.ret5_min)
        & (df["ret_5"] <= params.ret5_max)
        & (df["ret_20"] >= params.ret20_min)
        & (df["prev_ret_1"] >= params.prev_ret1_min)
        & (df["close_pos"] >= params.close_pos_min)
        & (df["body_pct"] >= params.body_pct_min)
        & (df["upper_shadow_pct"] <= params.upper_shadow_max)
        & (df["vol_ratio"] >= params.vol_ratio_min)
        & (df["vol_ratio"] <= params.vol_ratio_max)
        & amount_expansion_ok
        & (df["amount_ma20"] >= params.amount_ma20_min)
        & (df["accept_rank"] <= params.accept_rank_max)
    )
    buy_cond = (growth_board & stock_quality_ok & breadth_ok & trend_ok & acceptance_day).fillna(False)
    recent_buy = buy_cond.groupby(df["stock_code"], sort=False).shift(1, fill_value=False)
    recent_buy = (
        recent_buy.groupby(df["stock_code"], sort=False)
        .rolling(params.cooldown_days, min_periods=1)
        .sum()
        .reset_index(level=0, drop=True)
    )
    buy_cond = buy_cond & (recent_buy.fillna(0.0) <= 0.0)

    score = (
        df["mf_acceptance_score"].fillna(-1e9)
        + params.score_ret5_weight * df["ret_5"].clip(lower=-0.10, upper=0.80).fillna(0.0)
        + params.score_amount_weight * np.log1p(
            df["amount_ratio"].clip(lower=0.0, upper=8.0)
        ).fillna(0.0)
        + params.score_breadth_weight * df["market_strong_ratio"].clip(lower=0.0, upper=0.30).fillna(0.0)
        - params.score_rank_penalty * df["accept_rank"].fillna(999.0)
    )

    buy_bool = pd.Series(buy_cond, index=df.index, copy=False).fillna(False).astype(bool)
    time_exit = buy_bool.groupby(df["stock_code"], sort=False).shift(params.time_exit_days, fill_value=False)
    take_profit = (df["ret_2"] >= params.take_profit_ret2) | (df["ret_3"] >= params.take_profit_ret3)
    stop_loss = (df["ret_2"] <= params.stop_loss_ret2) | (df["close"] < df["ma10"] * params.stop_loss_ma10_mult)
    sell_cond = (time_exit | take_profit | stop_loss).fillna(False)
    return buy_bool, sell_cond, score


def build_panel_signals_for_params(
    panel: pd.DataFrame,
    params: AcceptanceParams,
) -> pd.DataFrame:
    if not all(col in panel.columns for col in FEATURE_COLUMNS):
        panel = build_panel_features(panel)
    if panel.attrs.get(PANEL_SORTED_ATTR) is True:
        out = panel.copy()
    else:
        out = panel.sort_values(
            ["stock_code", "trade_date"],
            kind="mergesort",
        ).reset_index(drop=True).copy()
    buy_cond, sell_cond, score = _build_raw_signal_conditions(out, params)
    out["score"] = (
        pd.to_numeric(score, errors="coerce")
        .replace([np.inf, -np.inf], np.nan)
        .fillna(-1e9)
        .astype(float)
    )
    out = finalize_signals(out, buy_cond.fillna(False), sell_cond.fillna(False))
    keep_cols = [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "score",
    ]
    signal_cols = [
        "buy_signal_raw",
        "sell_signal_raw",
        "buy_signal",
        "sell_signal",
        "direction",
    ]
    if "stock_name" in out.columns:
        keep_cols.append("stock_name")
    result = out.loc[
        :,
        [col for col in [*keep_cols, *signal_cols] if col in out.columns],
    ]
    result.attrs[PANEL_SORTED_ATTR] = True
    return result


def trade_function_for_params(
    df: pd.DataFrame,
    params: AcceptanceParams,
    strategy_meta: dict[str, Any],
) -> pd.DataFrame:
    out = _prepare_frame(df.copy())
    if not all(col in out.columns for col in FEATURE_COLUMNS):
        out = _add_single_stock_features(out)
    buy_cond, sell_cond, score = _build_raw_signal_conditions(out, params)
    out["score"] = (
        pd.to_numeric(score, errors="coerce")
        .replace([np.inf, -np.inf], np.nan)
        .fillna(-1e9)
        .astype(float)
    )
    return apply_guardrails(
        out,
        buy_cond.fillna(False),
        sell_cond.fillna(False),
        strategy_meta["sort_spec"],
    )


def make_strategy(params: AcceptanceParams):
    strategy_meta = _base_meta(params)

    def strategy_trade_function(df: pd.DataFrame) -> pd.DataFrame:
        return trade_function_for_params(df, params, strategy_meta)

    def strategy_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
        return build_panel_signals_for_params(panel, params)

    return create_strategy_class(
        trade_function=strategy_trade_function,
        strategy_meta=strategy_meta,
        strategy_semantics=_semantics(params),
        strategy_description=_description(params),
        strategy_limits=STRATEGY_LIMITS,
        build_market_features=build_market_features,
        build_panel_features=build_panel_features,
        build_panel_signals=strategy_panel_signals,
    )
