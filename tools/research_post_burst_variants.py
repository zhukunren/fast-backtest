"""Research variants for codex_post_burst_quiet_reclaim.

The script keeps the production strategy untouched while testing alternate
post-burst high-flag filters through the same panel-signal portfolio path used
by the final validation tool.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path
import sys
from time import perf_counter
from typing import Any

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from core.constants import (  # noqa: E402
    DIRECTION_BUY,
    DIRECTION_NONE,
    DIRECTION_SELL,
    RISK_COL_NEXT_UP_LIMIT_OK,
    SIGNAL_COL_BUY,
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_SELL,
    SIGNAL_COL_SELL_RAW,
)
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec  # noqa: E402
from strategy_library.generated import codex_post_burst_quiet_reclaim as strat  # noqa: E402
from tools.compare_post_burst_reclaim_paths import (  # noqa: E402
    DEFAULT_PANEL_PATH,
    _compact_date,
    _default_end_date,
    _load_panel_stock_codes,
    _read_window,
    _resolve_panel_path,
)
from trading.market_rules import infer_limit_percent_series  # noqa: E402


def _split_csv(raw: object) -> tuple[str, ...]:
    return tuple(item for item in (str(part).strip() for part in str(raw or "").split(",")) if item)


def _build_cfg(args: argparse.Namespace, *, panel_path: Path, start_date: str, end_date: str):
    from config import apply_config_overrides, get_config

    overrides: dict[str, object] = {
        "strategy.module": "strategy_library/generated/codex_post_burst_quiet_reclaim.py",
        "backtest.start_time": start_date,
        "backtest.end_time": end_date,
        "backtest.offset_days": int(args.offset_days),
        "backtest.universe_prefixes": args.prefixes,
        "run.profile_timing": False,
        "run.quiet": True,
        "run.plot_net_value": False,
        "run.compute_metrics": False,
        "run.fast_pipeline": True,
        "run.build_topn_trade_segments_report": False,
        "run.check_trade_calendar": False,
        "joblib.n_jobs": 1,
        "panel.source": "parquet",
        "panel.path": str(panel_path),
        "panel.use_signal_hook": True,
        "panel.inject_market_rank": False,
    }
    return apply_config_overrides(get_config(reload=True), overrides)


def _load_feature_panel(
    stock_codes: tuple[str, ...],
    *,
    panel_path: Path,
    start_read: str,
    end_read: str,
    cfg,
) -> pd.DataFrame:
    from data.market_panel import read_price_panel_from_parquet

    raw = read_price_panel_from_parquet(
        stock_codes,
        start_date=start_read,
        end_date=end_read,
        columns=strat.STRATEGY_META.get("price_columns"),
        path=panel_path,
        cfg=cfg,
    )
    return strat.build_panel_features(raw)


def _add_research_features(panel: pd.DataFrame) -> pd.DataFrame:
    out = panel.copy()
    grouped = out.groupby("stock_code", sort=False)
    prev_close = grouped["close"].shift(1)
    out["gap_pct"] = out["open"] / prev_close - 1.0
    out["dev_ma5"] = out["close"] / out["ma5"] - 1.0
    out["dev_ma10"] = out["close"] / out["ma10"] - 1.0
    out["dev_ma20"] = out["close"] / out["ma20"] - 1.0
    out["ma5_slope3"] = out["ma5"] / grouped["ma5"].shift(3) - 1.0
    out["ma10_slope5"] = out["ma10"] / grouped["ma10"].shift(5) - 1.0
    out["high_prox20"] = out["close"] / out["high20_prev"] - 1.0
    out["high_prox60"] = out["close"] / out["high60_prev"] - 1.0
    out["pullback20"] = out["close"] / out["high20_prev"] - 1.0
    out["pullback60"] = out["close"] / out["high60_prev"] - 1.0
    out["amount_ratio_5_20"] = (
        grouped["amount"].rolling(5, min_periods=5).mean().reset_index(level=0, drop=True) / out["amount_ma20"]
    ).replace([np.inf, -np.inf], np.nan)
    out["range_ma5"] = (
        out["range_pct"].groupby(out["stock_code"], sort=False).rolling(5, min_periods=5).mean().reset_index(level=0, drop=True)
    )
    out["quiet_ratio"] = (out["range_pct"] / out["range_ma5"]).replace([np.inf, -np.inf], np.nan)
    out["seed_power"] = (
        3.0 * out["seed_ret_1"].clip(lower=0.0, upper=0.20)
        + 1.5 * out["seed_ret_3"].clip(lower=0.0, upper=0.45)
        + 1.0 * out["seed_ret_5"].clip(lower=0.0, upper=0.70)
        + 0.6 * out["seed_close_pos"].clip(lower=0.0, upper=1.0)
        + 0.3 * np.log1p(out["seed_vol_ratio"].clip(lower=0.0, upper=8.0))
    )
    out["flag_quality"] = (
        1.4 * out["close_pos"].clip(lower=0.0, upper=1.0)
        - 1.0 * out["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
        - 2.5 * out["range_pct"].clip(lower=0.0, upper=0.12)
        - 0.25 * out["vol_ratio"].clip(lower=0.0, upper=4.0)
        + 0.9 * out["dev_ma10"].clip(lower=-0.08, upper=0.20)
        + 0.8 * out["ma5_slope3"].clip(lower=-0.08, upper=0.12)
    )
    out["regime_score"] = (
        1.0 * out["pos_ratio"].clip(lower=0.0, upper=1.0)
        + 2.2 * out["strong_ratio"].clip(lower=0.0, upper=0.25)
        + 4.0 * out["limit_ratio"].clip(lower=0.0, upper=0.12)
        + 4.0 * out["median_ret_5"].clip(lower=-0.08, upper=0.12)
        + 2.0 * out["median_ret_20"].clip(lower=-0.15, upper=0.25)
    )
    out["pbqr_score"] = (
        1.35 * out["seed_power"].fillna(0.0)
        + 1.20 * out["flag_quality"].fillna(0.0)
        + 0.85 * out["ret_20"].clip(lower=-0.10, upper=0.90).fillna(0.0)
        + 0.45 * out["ret_60"].clip(lower=-0.20, upper=1.80).fillna(0.0)
        + 0.40 * out["regime_score"].fillna(0.0)
        - 0.25 * out["amount_ratio"].clip(lower=0.0, upper=6.0).fillna(0.0)
    )
    out["pbqr_rank"] = out.groupby("trade_date", sort=False)["pbqr_score"].rank(ascending=False, method="first")
    out["pbqr_pct_rank"] = out.groupby("trade_date", sort=False)["pbqr_score"].rank(ascending=False, pct=True, method="first")
    out["burst_score"] = (
        5.0 * out["ret_1"].clip(lower=0.0, upper=0.20).fillna(0.0)
        + 2.5 * out["ret_3"].clip(lower=-0.05, upper=0.55).fillna(0.0)
        + 1.8 * out["ret_5"].clip(lower=-0.05, upper=0.80).fillna(0.0)
        + 0.9 * out["ret_20"].clip(lower=-0.10, upper=1.20).fillna(0.0)
        + 0.9 * out["close_pos"].clip(lower=0.0, upper=1.0).fillna(0.0)
        + 0.35 * np.log1p(out["vol_ratio"].clip(lower=0.0, upper=8.0)).fillna(0.0)
        + 0.55 * out["regime_score"].fillna(0.0)
        - 0.6 * out["upper_shadow_pct"].clip(lower=0.0, upper=1.0).fillna(0.0)
    )
    out["burst_rank"] = out.groupby("trade_date", sort=False)["burst_score"].rank(ascending=False, method="first")
    out["burst_pct_rank"] = out.groupby("trade_date", sort=False)["burst_score"].rank(ascending=False, pct=True, method="first")
    return out


def _common_board_breadth(df: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    code_text = df["stock_code"].astype(str)
    board = code_text.str.startswith(("300", "301", "688"))
    breadth = (
        (df["pos_ratio"] >= float(params.get("pos_min", 0.42)))
        & (df["pos_ratio"] <= float(params.get("pos_max", 1.01)))
        & (df["strong_ratio"] >= float(params.get("strong_min", 0.018)))
        & (df["strong_ratio"] <= float(params.get("strong_max", 0.22)))
        & (df["limit_ratio"] >= float(params.get("limit_min", -0.01)))
        & (df["limit_ratio"] <= float(params.get("limit_max", 0.18)))
        & (df["median_ret_5"] >= float(params.get("median5_min", -0.06)))
        & (df["median_ret_5"] <= float(params.get("median5_max", 1.0)))
        & (df["median_ret_20"] >= float(params.get("median20_min", -0.12)))
        & (df["median_ret_20"] <= float(params.get("median20_max", 1.0)))
    )
    for col, prefix in (
        ("pos_ratio", "pos"),
        ("strong_ratio", "strong"),
        ("limit_ratio", "limit"),
        ("median_ret_5", "median5"),
        ("median_ret_20", "median20"),
    ):
        exclude_min = params.get(f"{prefix}_exclude_min")
        exclude_max = params.get(f"{prefix}_exclude_max")
        if exclude_min is not None and exclude_max is not None:
            breadth = breadth & (~df[col].between(float(exclude_min), float(exclude_max)))
    return (board & breadth).fillna(False)


def _quiet_setup(df: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    common = _common_board_breadth(df, params)
    setup = (
        common
        & df["seed_lookback"].fillna(False).astype(bool)
        & df["ret_1"].between(float(params.get("ret1_min", -0.025)), float(params.get("ret1_max", 0.055)))
        & (df["range_pct"] >= float(params.get("range_min", 0.0)))
        & (df["range_pct"] <= float(params.get("range_max", 0.045)))
        & (df["close_pos"] >= float(params.get("close_pos_min", 0.55)))
        & (df["upper_shadow_pct"] <= float(params.get("upper_max", 0.34)))
        & (df["vol_ratio"] <= float(params.get("vol_max", 1.20)))
        & (df["vol_ratio"] >= float(params.get("vol_min", 0.0)))
        & (df["close"] >= df["ma10"] * float(params.get("ma10_guard", 0.97)))
        & df["ret_20"].between(float(params.get("ret20_min", 0.02)), float(params.get("ret20_max", 0.90)))
        & (df["amount_ma20"] >= float(params.get("amount_min", 4000.0)))
    )
    if "rank_max" in params:
        rank_col = str(params.get("rank_field", "pbqr_rank"))
        setup = setup & (df[rank_col] <= float(params["rank_max"]))
    if "rank_min" in params:
        rank_col = str(params.get("rank_field", "pbqr_rank"))
        setup = setup & (df[rank_col] >= float(params["rank_min"]))
    if "pct_rank_max" in params:
        pct_col = str(params.get("pct_rank_field", "pbqr_pct_rank"))
        setup = setup & (df[pct_col] <= float(params["pct_rank_max"]))
    if "score_min" in params:
        score_col = str(params.get("score_field", "pbqr_score"))
        setup = setup & (df[score_col] >= float(params["score_min"]))
    if "pullback20_min" in params:
        setup = setup & (df["pullback20"] >= float(params["pullback20_min"]))
    if "pullback20_max" in params:
        setup = setup & (df["pullback20"] <= float(params["pullback20_max"]))
    if "quiet_max" in params:
        setup = setup & (df["quiet_ratio"] <= float(params["quiet_max"]))
    if "quiet_min" in params:
        setup = setup & (df["quiet_ratio"] >= float(params["quiet_min"]))
    if "quiet_exclude_min" in params and "quiet_exclude_max" in params:
        setup = setup & (~df["quiet_ratio"].between(float(params["quiet_exclude_min"]), float(params["quiet_exclude_max"])))
    if "close_pos_max" in params:
        setup = setup & (df["close_pos"] <= float(params["close_pos_max"]))
    if "close_pos_ranges" in params:
        range_mask = pd.Series(False, index=df.index)
        for lo, hi in tuple(params.get("close_pos_ranges") or ()):
            range_mask = range_mask | df["close_pos"].between(float(lo), float(hi))
        setup = setup & range_mask
    if "close_pos_exclude_min" in params and "close_pos_exclude_max" in params:
        setup = setup & (
            ~df["close_pos"].between(float(params["close_pos_exclude_min"]), float(params["close_pos_exclude_max"]))
        )
    if "ret5_min" in params:
        setup = setup & (df["ret_5"] >= float(params["ret5_min"]))
    if "ret5_max" in params:
        setup = setup & (df["ret_5"] <= float(params["ret5_max"]))
    if "ret20_exclude_min" in params and "ret20_exclude_max" in params:
        setup = setup & (~df["ret_20"].between(float(params["ret20_exclude_min"]), float(params["ret20_exclude_max"])))
    if "ret20_ranges" in params:
        range_mask = pd.Series(False, index=df.index)
        for lo, hi in tuple(params.get("ret20_ranges") or ()):
            range_mask = range_mask | df["ret_20"].between(float(lo), float(hi))
        setup = setup & range_mask
    if "dev_ma20_min" in params:
        setup = setup & (df["dev_ma20"] >= float(params["dev_ma20_min"]))
    if "dev_ma20_max" in params:
        setup = setup & (df["dev_ma20"] <= float(params["dev_ma20_max"]))
    if "ma10_slope5_min" in params:
        setup = setup & (df["ma10_slope5"] >= float(params["ma10_slope5_min"]))
    if "high_prox60_max" in params:
        setup = setup & (df["high_prox60"] <= float(params["high_prox60_max"]))
    return setup.fillna(False)


def _burst_setup(df: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    common = _common_board_breadth(df, params)
    setup = (
        common
        & df["ret_1"].between(float(params.get("burst_ret1_min", 0.085)), float(params.get("burst_ret1_max", 0.19)))
        & (df["ret_3"] >= float(params.get("burst_ret3_min", 0.12)))
        & (df["ret_5"] >= float(params.get("burst_ret5_min", 0.16)))
        & (df["ret_5"] <= float(params.get("burst_ret5_max", 0.72)))
        & (df["prev_ret_1"] >= float(params.get("burst_prev_ret1_min", -0.03)))
        & (df["close"] > df["high20_prev"] * float(params.get("burst_high20_guard", 0.985)))
        & (df["close"] > df["ma10"] * float(params.get("burst_ma10_guard", 1.0)))
        & (df["ma5"] >= df["ma10"] * float(params.get("burst_ma5_guard", 0.995)))
        & (df["close_pos"] >= float(params.get("burst_close_pos_min", 0.72)))
        & (df["body_pct"] >= float(params.get("burst_body_min", 0.25)))
        & (df["upper_shadow_pct"] <= float(params.get("burst_upper_max", 0.28)))
        & (df["vol_ratio"] >= float(params.get("burst_vol_min", 1.0)))
        & (df["amount_ma20"] >= float(params.get("burst_amount_min", 3500.0)))
    )
    if "burst_dev_ma20_min" in params:
        setup = setup & (df["dev_ma20"] >= float(params["burst_dev_ma20_min"]))
    if "burst_range_min" in params:
        setup = setup & (df["range_pct"] >= float(params["burst_range_min"]))
    if "burst_close_pos_max" in params:
        setup = setup & (df["close_pos"] <= float(params["burst_close_pos_max"]))
    if "close_pos_ranges" in params:
        range_mask = pd.Series(False, index=df.index)
        for lo, hi in tuple(params.get("close_pos_ranges") or ()):
            range_mask = range_mask | df["close_pos"].between(float(lo), float(hi))
        setup = setup & range_mask
    if "close_pos_exclude_min" in params and "close_pos_exclude_max" in params:
        setup = setup & (
            ~df["close_pos"].between(float(params["close_pos_exclude_min"]), float(params["close_pos_exclude_max"]))
        )
    if "burst_ret20_min" in params:
        setup = setup & (df["ret_20"] >= float(params["burst_ret20_min"]))
    if "burst_ret20_max" in params:
        setup = setup & (df["ret_20"] <= float(params["burst_ret20_max"]))
    if "ret20_exclude_min" in params and "ret20_exclude_max" in params:
        setup = setup & (~df["ret_20"].between(float(params["ret20_exclude_min"]), float(params["ret20_exclude_max"])))
    if "ret20_ranges" in params:
        range_mask = pd.Series(False, index=df.index)
        for lo, hi in tuple(params.get("ret20_ranges") or ()):
            range_mask = range_mask | df["ret_20"].between(float(lo), float(hi))
        setup = setup & range_mask
    if "burst_ma10_slope5_min" in params:
        setup = setup & (df["ma10_slope5"] >= float(params["burst_ma10_slope5_min"]))
    if "burst_rank_max" in params:
        setup = setup & (df["burst_rank"] <= float(params["burst_rank_max"]))
    if "burst_rank_min" in params:
        setup = setup & (df["burst_rank"] >= float(params["burst_rank_min"]))
    if "burst_score_min" in params:
        setup = setup & (df["burst_score"] >= float(params["burst_score_min"]))
    return setup.fillna(False)


def _base_setup(df: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    family = str(params.get("family", "quiet")).strip().lower()
    if family == "burst":
        setup = _burst_setup(df, params)
    elif family == "hybrid":
        quiet_params = dict(params)
        burst_params = dict(params)
        if "quiet_rank_max" in params:
            quiet_params["rank_max"] = params["quiet_rank_max"]
        quiet = _quiet_setup(df, quiet_params)
        burst = _burst_setup(df, burst_params)
        setup = (quiet | burst).fillna(False)
    else:
        setup = _quiet_setup(df, params)
    for col, prefix in (
        ("pbqr_rank", "global_pbqr_rank"),
        ("burst_rank", "global_burst_rank"),
        ("pbqr_score", "global_pbqr_score"),
        ("burst_score", "global_burst_score"),
        ("quiet_ratio", "global_quiet_ratio"),
        ("ret_1", "global_ret1"),
        ("ret_20", "global_ret20"),
        ("pos_ratio", "global_pos"),
        ("strong_ratio", "global_strong"),
    ):
        if f"{prefix}_min" in params:
            setup = setup & (df[col] >= float(params[f"{prefix}_min"]))
        if f"{prefix}_max" in params:
            setup = setup & (df[col] <= float(params[f"{prefix}_max"]))
        if f"{prefix}_exclude_min" in params and f"{prefix}_exclude_max" in params:
            setup = setup & (
                ~df[col].between(float(params[f"{prefix}_exclude_min"]), float(params[f"{prefix}_exclude_max"]))
            )
    return setup.fillna(False)


def _dedupe_by_stock(mask: pd.Series, stock_code: pd.Series, days: int) -> pd.Series:
    recent = mask.groupby(stock_code, sort=False).shift(1, fill_value=False)
    recent = recent.groupby(stock_code, sort=False).rolling(days, min_periods=1).sum().reset_index(level=0, drop=True)
    return mask & (recent.fillna(0.0) <= 0.0)


def _score(df: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    mode = str(params.get("score_mode", "pbqr"))
    if mode == "base":
        score = (
            0.80 * df["close_pos"].clip(lower=0.0, upper=1.0)
            - 0.60 * df["range_pct"].clip(lower=0.0, upper=0.12)
            + 0.35 * df["ret_5"].clip(lower=-0.10, upper=0.40)
            - 0.25 * df["vol_ratio"].clip(lower=0.0, upper=4.0)
            + 0.25 * df["strong_ratio"].clip(lower=0.0, upper=0.25)
        )
    elif mode == "quiet":
        score = (
            1.5 * df["flag_quality"].fillna(0.0)
            + 1.0 * df["seed_power"].fillna(0.0)
            + 0.5 * df["regime_score"].fillna(0.0)
            - 0.4 * df["ret_5"].clip(lower=-0.10, upper=0.50)
        )
    elif mode == "burst":
        score = df["burst_score"]
    elif mode == "hybrid":
        score = np.maximum(df["pbqr_score"].to_numpy(dtype="float64", copy=False), df["burst_score"].to_numpy(dtype="float64", copy=False) + 1.0)
    else:
        score = df["pbqr_score"]
    return pd.Series(score, index=df.index).replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)


def _sell_condition(df: pd.DataFrame, buy: pd.Series, params: dict[str, Any]) -> pd.Series:
    hold_days = int(params.get("hold_days", 5))
    time_exit = buy.groupby(df["stock_code"], sort=False).shift(hold_days, fill_value=False)
    take = pd.Series(False, index=df.index)
    stop = pd.Series(False, index=df.index)
    if "take_ret2" in params:
        take = take | (df["ret_2"] >= float(params["take_ret2"]))
    if "take_ret3" in params:
        take = take | (df["ret_3"] >= float(params["take_ret3"]))
    if "take_ret5" in params:
        take = take | (df["ret_5"] >= float(params["take_ret5"]))
    if "stop_ret1" in params:
        stop = stop | (df["ret_1"] <= float(params["stop_ret1"]))
    if "stop_ret3" in params:
        stop = stop | (df["ret_3"] <= float(params["stop_ret3"]))
    if bool(params.get("ma_stop", False)):
        stop = stop | (df["close"] < df["ma10"] * float(params.get("ma_stop_guard", 0.98)))
    return (time_exit | take | stop).fillna(False)


def _next_open_by_stock(out: pd.DataFrame) -> np.ndarray:
    next_open = np.full(len(out), np.nan, dtype="float64")
    open_arr = out["open"].to_numpy(dtype="float64", copy=False)
    for positions in out.groupby("stock_code", sort=False).indices.values():
        idx = np.asarray(positions, dtype=np.intp)
        if len(idx) > 1:
            next_open[idx[:-1]] = open_arr[idx[1:]]
    return next_open


def _make_signal_panel(df: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, int]]:
    setup = _base_setup(df, params)
    cooldown = int(params.get("cooldown", 3))
    buy = _dedupe_by_stock(setup, df["stock_code"], cooldown)
    sell = _sell_condition(df, buy, params)
    score = _score(df, params)

    next_open = _next_open_by_stock(df)
    close_arr = df["close"].to_numpy(dtype="float64", copy=True)
    close_arr[close_arr == 0.0] = np.nan
    next_open_chg_pct = (next_open / close_arr - 1.0) * 100.0
    name_series = df["stock_name"] if "stock_name" in df.columns else None
    limit_pct = infer_limit_percent_series(df["stock_code"].astype(str), name_series=name_series).to_numpy(
        dtype="float64",
        copy=False,
    )
    buy_trade = buy.to_numpy(dtype=bool, copy=False) & (next_open_chg_pct < limit_pct)
    event = buy_trade | sell.to_numpy(dtype=bool, copy=False)
    keep_cols = [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
    ]
    if "stock_name" in df.columns:
        keep_cols.append("stock_name")
    out = df.loc[event, [col for col in keep_cols if col in df.columns]].copy()
    out["score"] = score.loc[event].to_numpy(dtype="float64", copy=False)
    out[RISK_COL_NEXT_UP_LIMIT_OK] = (next_open_chg_pct[event] < limit_pct[event])
    out[SIGNAL_COL_BUY_RAW] = buy.to_numpy(dtype=bool, copy=False)[event]
    out[SIGNAL_COL_SELL_RAW] = sell.to_numpy(dtype=bool, copy=False)[event]
    out[SIGNAL_COL_BUY] = buy_trade[event]
    out[SIGNAL_COL_SELL] = sell.to_numpy(dtype=bool, copy=False)[event]
    direction = np.full(len(out), DIRECTION_NONE, dtype=object)
    buy_event = out[SIGNAL_COL_BUY].to_numpy(dtype=bool, copy=False)
    sell_event = out[SIGNAL_COL_SELL].to_numpy(dtype=bool, copy=False)
    direction[buy_event] = DIRECTION_BUY
    direction[sell_event] = DIRECTION_SELL
    out[SIGNAL_COL_DIRECTION] = direction
    out = out.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    diag = {
        "raw_buys": int(buy.sum()),
        "tradeable_buys": int(buy_trade.sum()),
        "sell_events": int(sell.sum()),
        "event_rows": int(len(out)),
    }
    return out, diag


def _run_variant(
    *,
    name: str,
    params: dict[str, Any],
    panel_features: pd.DataFrame,
    stock_codes: tuple[str, ...],
    cfg,
    spec,
    risk_cfg,
    execution_policy,
    resolved_window,
) -> dict[str, Any]:
    from backtest.engine_batch_panel import build_panel_signal_batch_result
    from backtest.signal.processor import run_signal_pipeline
    from backtest.allocation.allocator import build_trade_segments
    from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs

    started = perf_counter()
    signal_panel, diag = _make_signal_panel(panel_features, params)
    if signal_panel.empty:
        return {"name": name, **diag, "status": "no_signal", "elapsed_sec": perf_counter() - started}

    batch_result = build_panel_signal_batch_result(
        signal_panel,
        price_frames_by_stock=None,
        price_panel=panel_features,
        stock_code_list=list(stock_codes),
        stock_industry_map=None,
        compute_metrics=False,
        execution_policy=execution_policy,
        resolved_window=resolved_window,
        spec=spec,
        cfg=cfg,
    )
    if not batch_result.signal_frames:
        return {"name": name, **diag, "status": "no_signal_after_batch", "elapsed_sec": perf_counter() - started}

    signal_result = run_signal_pipeline(
        return_data=True,
        start_time=cfg.backtest.start_time,
        end_time=cfg.backtest.end_time,
        trade_func=strat.trade_function,
        signal_frames=batch_result.signal_frames,
        price_frames=batch_result.price_frames,
        cfg=cfg,
        spec=spec,
        strategy=strat.Strategy,
    )
    if signal_result.topn_df is None or signal_result.topn_df.empty:
        return {"name": name, **diag, "status": "topn_empty", "elapsed_sec": perf_counter() - started}

    allocation_result = build_trade_segments(
        signal_df=signal_result.topn_df,
        candidate_df=signal_result.candidate_df,
        price_frames=batch_result.price_frames,
        trade_days=signal_result.trade_days,
        trade_func=strat.trade_function,
        execution_policy=execution_policy,
        cfg=cfg,
        spec=spec,
    )
    merge_result = merge_net_value_result_from_trading_dfs(
        allocation_result.trading_dfs,
        accounting_mode="close",
        trade_days=signal_result.trade_days,
        execution_policy=execution_policy,
        cfg=cfg,
        spec=spec,
        risk_cfg=risk_cfg,
    )
    net = merge_result.merged_df
    final_net_value = float(net["sum_net_value"].iloc[-1]) if net is not None and not net.empty else None
    max_dd = None
    if net is not None and not net.empty:
        from backtest.result import compute_max_drawdown

        max_dd = float(compute_max_drawdown(net["sum_net_value"]))
    summary = merge_result.trade_segments_summary_df
    trade_count = 0
    win_rate = 0.0
    avg_trade = 0.0
    if summary is not None and not summary.empty:
        trade_count = int(pd.to_numeric(summary.get("实际交易段交易笔数"), errors="coerce").fillna(0).sum())
        win_rate = float(pd.to_numeric(summary.get("实际交易段胜率"), errors="coerce").fillna(0).sum())
        avg_trade = float(pd.to_numeric(summary.get("实际交易段平均每笔收益率"), errors="coerce").fillna(0).sum())
    return {
        "name": name,
        "status": "completed",
        **diag,
        "signal_stock_count": int(len(batch_result.signal_frames)),
        "final_net_value": final_net_value,
        "cum_return_pct": None if final_net_value is None else (final_net_value - 1.0) * 100.0,
        "max_dd_pct": None if max_dd is None else max_dd * 100.0,
        "trade_count": trade_count,
        "avg_trade_return": avg_trade,
        "win_rate": win_rate,
        "topn_rows": int(len(signal_result.topn_df)),
        "elapsed_sec": perf_counter() - started,
    }


def _quiet_base() -> dict[str, Any]:
    return {
        "pos_min": 0.42,
        "strong_min": 0.018,
        "strong_max": 0.22,
        "limit_max": 0.18,
        "median5_min": -0.06,
        "median20_min": -0.12,
        "ret1_min": -0.025,
        "ret1_max": 0.055,
        "range_max": 0.045,
        "close_pos_min": 0.55,
        "upper_max": 0.34,
        "vol_min": 0.0,
        "vol_max": 1.20,
        "ma10_guard": 0.97,
        "ret20_min": 0.02,
        "ret20_max": 0.90,
        "amount_min": 4000.0,
        "cooldown": 3,
        "hold_days": 5,
        "score_mode": "pbqr",
    }


def _extend_quiet_variants(
    variants: list[tuple[str, dict[str, Any]]],
    base: dict[str, Any],
) -> None:
    variants.append(("base_pbqr_score", dict(base)))
    for rank in (4, 6, 8, 10, 15, 20):
        variants.append((f"rank{rank}", dict(base, rank_max=rank)))
    for close_position in (0.60, 0.65, 0.70, 0.75):
        for rank in (4, 8, 12):
            params = dict(base, close_pos_min=close_position, rank_max=rank)
            variants.append((f"cp{close_position:.2f}_rank{rank}", params))
    for strong_min in (0.03, 0.05, 0.07, 0.09):
        for rank in (6, 10, 15):
            params = dict(base, strong_min=strong_min, rank_max=rank)
            variants.append((f"strong{strong_min:.2f}_rank{rank}", params))
    for hold_days in (2, 3, 4, 5, 6, 7):
        for take_return in (None, 0.045, 0.065, 0.085):
            params = dict(
                base,
                rank_max=10,
                hold_days=hold_days,
                ma_stop=True,
                ma_stop_guard=0.965,
                stop_ret3=-0.055,
            )
            if take_return is not None:
                params["take_ret3"] = take_return
            variants.append((f"exit_h{hold_days}_take{take_return}", params))
    for range_max in (0.032, 0.038, 0.045, 0.055):
        for volume_max in (0.95, 1.05, 1.20, 1.45):
            params = dict(base, range_max=range_max, vol_max=volume_max, rank_max=12)
            variants.append((f"range{range_max:.3f}_vol{volume_max:.2f}", params))
    for pullback_min, pullback_max in ((-0.12, 0.03), (-0.08, 0.02), (-0.05, 0.01), (-0.03, 0.03)):
        for rank in (8, 12, 20):
            params = dict(
                base,
                pullback20_min=pullback_min,
                pullback20_max=pullback_max,
                rank_max=rank,
            )
            variants.append((f"pb{pullback_min:.2f}_{pullback_max:.2f}_rank{rank}", params))
    for score_min in (2.0, 2.4, 2.8, 3.2, 3.6):
        variants.append((f"score{score_min:.1f}", dict(base, score_min=score_min)))


def _burst_base() -> dict[str, Any]:
    return {
        "family": "burst",
        "score_mode": "burst",
        "pos_min": 0.42,
        "strong_min": 0.02,
        "strong_max": 0.24,
        "limit_max": 0.20,
        "median5_min": -0.06,
        "median20_min": -0.12,
        "burst_ret1_min": 0.085,
        "burst_ret1_max": 0.19,
        "burst_ret3_min": 0.12,
        "burst_ret5_min": 0.16,
        "burst_ret5_max": 0.72,
        "burst_prev_ret1_min": -0.03,
        "burst_close_pos_min": 0.72,
        "burst_body_min": 0.25,
        "burst_upper_max": 0.28,
        "burst_vol_min": 1.0,
        "burst_amount_min": 3500.0,
        "cooldown": 4,
        "hold_days": 3,
        "take_ret3": 0.065,
        "stop_ret3": -0.055,
        "ma_stop": True,
        "ma_stop_guard": 0.965,
    }


def _extend_burst_variants(
    variants: list[tuple[str, dict[str, Any]]],
    base: dict[str, Any],
) -> None:
    for rank in (4, 6, 8, 10, 12, 16):
        variants.append((f"burst_rank{rank}", dict(base, burst_rank_max=rank)))
    for return3 in (0.10, 0.14, 0.18):
        for return5 in (0.16, 0.22, 0.28):
            params = dict(base, burst_ret3_min=return3, burst_ret5_min=return5, burst_rank_max=12)
            variants.append((f"burst_r3{return3:.2f}_r5{return5:.2f}", params))
    for hold_days in (2, 3, 4, 5):
        for take_return in (0.045, 0.065, 0.085, 0.105):
            params = dict(base, burst_rank_max=12, hold_days=hold_days, take_ret3=take_return)
            variants.append((f"burst_exit_h{hold_days}_t{take_return:.3f}", params))
    for close_position in (0.72, 0.78, 0.84):
        for upper_max in (0.18, 0.24, 0.30):
            params = dict(
                base,
                burst_close_pos_min=close_position,
                burst_upper_max=upper_max,
                burst_rank_max=12,
            )
            variants.append((f"burst_cp{close_position:.2f}_u{upper_max:.2f}", params))


def _hybrid_base(base: dict[str, Any]) -> dict[str, Any]:
    return dict(
        base,
        family="hybrid",
        score_mode="hybrid",
        close_pos_min=0.65,
        rank_max=8,
        quiet_rank_max=8,
        burst_rank_max=12,
        burst_ret3_min=0.12,
        burst_ret5_min=0.18,
        burst_close_pos_min=0.74,
        burst_upper_max=0.26,
        hold_days=4,
        take_ret3=0.065,
        stop_ret3=-0.055,
        ma_stop=True,
        ma_stop_guard=0.965,
    )


def _extend_hybrid_variants(
    variants: list[tuple[str, dict[str, Any]]],
    base: dict[str, Any],
) -> None:
    for quiet_rank in (6, 8, 10):
        for burst_rank in (8, 12, 16, 20):
            params = dict(
                base,
                quiet_rank_max=quiet_rank,
                rank_max=quiet_rank,
                burst_rank_max=burst_rank,
            )
            variants.append((f"hybrid_q{quiet_rank}_b{burst_rank}", params))
    for hold_days in (3, 4, 5, 6):
        for take_return in (0.045, 0.065, 0.085):
            variants.append(
                (
                    f"hybrid_exit_h{hold_days}_t{take_return:.3f}",
                    dict(base, hold_days=hold_days, take_ret3=take_return),
                )
            )


def _learned_base(base: dict[str, Any]) -> dict[str, Any]:
    return dict(
        base,
        family="hybrid",
        score_mode="hybrid",
        close_pos_min=0.60,
        range_max=0.060,
        upper_max=0.36,
        vol_max=1.45,
        ret20_min=0.0,
        amount_min=3000.0,
        quiet_rank_max=12,
        rank_max=12,
        burst_rank_max=12,
        burst_ret3_min=0.10,
        burst_ret5_min=0.14,
        burst_close_pos_min=0.70,
        burst_upper_max=0.32,
        hold_days=5,
        take_ret3=0.065,
        stop_ret3=-0.055,
        ma_stop=True,
        ma_stop_guard=0.965,
    )


def _extend_learned_variants(
    variants: list[tuple[str, dict[str, Any]]],
    base: dict[str, Any],
) -> None:
    for pos_min in (0.90, 0.94, 0.947, 0.96):
        for median20_max in (0.04, 0.055, 0.08):
            params = dict(base, pos_min=pos_min, median20_max=median20_max, strong_max=0.35)
            variants.append((f"learn_pos{pos_min:.3f}_m20{median20_max:.3f}", params))
    for limit_min, limit_max in ((0.018, 0.047), (0.022, 0.047), (0.018, 0.060), (0.030, 0.070)):
        for range_min in (0.028, 0.032, 0.038):
            params = dict(
                base,
                limit_min=limit_min,
                limit_max=limit_max,
                range_min=range_min,
                pos_max=0.95,
                close_pos_min=0.58,
                strong_max=0.28,
            )
            variants.append((f"learn_lim{limit_min:.3f}_{limit_max:.3f}_r{range_min:.3f}", params))
    for deviation_min in (0.12, 0.16, 0.18, 0.22):
        for pos_max in (0.78, 0.83, 0.88):
            params = dict(
                base,
                limit_max=0.022,
                dev_ma20_min=deviation_min,
                burst_dev_ma20_min=deviation_min,
                pos_max=pos_max,
                range_min=0.030,
                close_pos_min=0.58,
            )
            variants.append((f"learn_dev{deviation_min:.2f}_posmax{pos_max:.2f}", params))
    for strong_min in (0.10, 0.12, 0.14):
        for median20_max in (0.08, 0.12, 0.15):
            params = dict(
                base,
                strong_min=strong_min,
                strong_max=0.28,
                limit_max=0.044,
                median20_max=median20_max,
                pos_min=0.50,
            )
            variants.append((f"learn_str{strong_min:.2f}_m20{median20_max:.2f}", params))


def _variant_grid() -> list[tuple[str, dict[str, Any]]]:
    variants: list[tuple[str, dict[str, Any]]] = []
    quiet_base = _quiet_base()
    _extend_quiet_variants(variants, quiet_base)
    _extend_burst_variants(variants, _burst_base())
    _extend_hybrid_variants(variants, _hybrid_base(quiet_base))
    _extend_learned_variants(variants, _learned_base(quiet_base))
    return variants


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel-path", default=DEFAULT_PANEL_PATH)
    parser.add_argument("--start-date", default="20240102")
    parser.add_argument("--end-date", default="")
    parser.add_argument("--offset-days", type=int, default=250)
    parser.add_argument("--prefixes", default="300,301,688")
    parser.add_argument("--stock-limit", type=int, default=0)
    parser.add_argument("--max-variants", type=int, default=0)
    parser.add_argument("--start-variant", type=int, default=1, help="1-based variant index to start from.")
    parser.add_argument("--portfolio", default="2x2", choices=["1x1", "2x2"])
    parser.add_argument("--json-out", default="output/tools/panel_benchmark/post_burst_research_grid.json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    panel_path = _resolve_panel_path(args.panel_path)
    start_date = _compact_date(args.start_date)
    end_date = _compact_date(args.end_date or _default_end_date(panel_path))
    args.prefixes = _split_csv(args.prefixes)
    stock_codes = _load_panel_stock_codes(panel_path, prefixes=args.prefixes, stock_limit=max(0, int(args.stock_limit)))
    if not stock_codes:
        raise SystemExit("No stock codes matched.")

    cfg = _build_cfg(args, panel_path=panel_path, start_date=start_date, end_date=end_date)
    start_read, end_read = _read_window(start_date, end_date, offset_days=int(args.offset_days), cfg=cfg)
    spec = get_strategy_spec(module=strat.Strategy)
    if args.portfolio == "1x1":
        spec = replace(spec, top_n=1, portfolio_num_j=1, portfolio_num_i=1)
    risk_cfg = get_strategy_risk_config(module=strat.Strategy)
    from core.execution_policy import get_execution_policy

    execution_policy = get_execution_policy(cfg)
    resolved_window = (
        start_read,
        end_read,
        pd.to_datetime(start_date, format="%Y%m%d", errors="raise").normalize(),
        pd.to_datetime(end_date, format="%Y%m%d", errors="raise").normalize(),
    )

    print(
        "[RESEARCH] "
        f"stocks={len(stock_codes)} portfolio={args.portfolio} eval={start_date}-{end_date} read={start_read}-{end_read}"
    )
    load_start = perf_counter()
    panel_features = _load_feature_panel(
        stock_codes,
        panel_path=panel_path,
        start_read=start_read,
        end_read=end_read,
        cfg=cfg,
    )
    panel_features = _add_research_features(panel_features)
    print(f"[RESEARCH] panel rows={len(panel_features)} load_sec={perf_counter() - load_start:.3f}")

    variants = _variant_grid()
    start_variant = max(1, int(args.start_variant))
    if start_variant > 1:
        variants = variants[start_variant - 1 :]
    if int(args.max_variants) > 0:
        variants = variants[: int(args.max_variants)]
    results: list[dict[str, Any]] = []
    for offset, (name, params) in enumerate(variants, start=0):
        idx = start_variant + offset
        payload = _run_variant(
            name=name,
            params=params,
            panel_features=panel_features,
            stock_codes=stock_codes,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
            execution_policy=execution_policy,
            resolved_window=resolved_window,
        )
        results.append(payload)
        print(
            "[VARIANT] "
            f"{idx}/{start_variant + len(variants) - 1} {name}: "
            f"ret={payload.get('cum_return_pct')} dd={payload.get('max_dd_pct')} "
            f"win={payload.get('win_rate')} trades={payload.get('trade_count')} "
            f"elapsed={payload.get('elapsed_sec'):.2f}s"
        )

    out_path = Path(args.json_out)
    if not out_path.is_absolute():
        out_path = ROOT / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    summary = {
        "generated_at": pd.Timestamp.now().isoformat(),
        "portfolio": args.portfolio,
        "start_date": start_date,
        "end_date": end_date,
        "stock_count": len(stock_codes),
        "variant_count": len(results),
        "results": results,
    }
    out_path.write_text(json.dumps(summary, ensure_ascii=True, indent=2), encoding="utf-8")
    completed = [r for r in results if r.get("status") == "completed"]
    top = sorted(completed, key=lambda r: float(r.get("cum_return_pct") or -1e18), reverse=True)[:10]
    print("[TOP]")
    for row in top:
        print(
            f"{row['name']}: ret={row.get('cum_return_pct')} dd={row.get('max_dd_pct')} "
            f"win={row.get('win_rate')} trades={row.get('trade_count')}"
        )
    print(f"[OK] wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
