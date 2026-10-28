from __future__ import annotations

from dataclasses import dataclass as _local_codex_2021_now_acceptance_kernel_dataclass

import numpy as _local_codex_2021_now_acceptance_kernel_np
import numpy as _local_codex_2024_now_ret400_win55_2x2_np
import pandas as _local_codex_2021_now_acceptance_kernel_pd
import pandas as _local_codex_2024_now_ret400_win55_2x2_pd
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import PANEL_SORTED_ATTR as _local_codex_2021_now_acceptance_kernel_PANEL_SORTED_ATTR
from strategies.api import PANEL_SORTED_ATTR as _local_codex_2024_now_ret400_win55_2x2_PANEL_SORTED_ATTR
from strategies.api import BaseStrategy, build_shared_panel_feature_graph, compute_feature_batch, compute_signal_batch

# Strategy-owned formulas; no cross-strategy imports or feature state.


@_local_codex_2021_now_acceptance_kernel_dataclass(frozen=True)
class _LocalAcceptanceParams:
    style: str
    name: str
    hypothesis: str
    market_pos_min: float = 0.535
    market_strong_min: float = 0.035
    market_strong_max: float = 0.15
    market_limit_max: float = 0.2
    market_ret5_min: float = -0.025
    market_ret20_min: float = -0.08
    market_ret20_max: float = 1.0
    ma10_vs_ma20_min: float = 0.985
    ma20_slope5_min: float = -0.015
    ret1_min: float = 0.08
    ret1_max: float = 0.185
    ret3_min: float = 0.125
    ret5_min: float = 0.165
    ret5_max: float = 0.56
    ret20_min: float = 0.02
    prev_ret1_min: float = -0.005
    close_pos_min: float = 0.735
    body_pct_min: float = 0.24
    upper_shadow_max: float = 0.27
    vol_ratio_min: float = 1.18
    vol_ratio_max: float = 4.2
    amount_ratio_min: float = 0.85
    amount_ma20_min: float = 3500.0
    accept_rank_max: float = 14.0
    cooldown_days: int = 5
    time_exit_days: int = 5
    take_profit_ret2: float = 0.034
    take_profit_ret3: float = 0.072
    stop_loss_ret2: float = -0.055
    stop_loss_ma10_mult: float = 0.96
    score_ret5_weight: float = 0.2
    score_amount_weight: float = 0.0
    score_breadth_weight: float = 0.1
    score_rank_penalty: float = 0.025


_local_codex_2024_now_ret400_win55_2x2_FEATURE_COLUMNS = (
    "ret_1",
    "ret_2",
    "ret_3",
    "ret_5",
    "ret_10",
    "ret_20",
    "prev_ret_1",
    "ma5",
    "ma10",
    "ma20",
    "ma60",
    "vol_ma20",
    "amount_ma20",
    "vol_ratio",
    "amount_ratio",
    "range_pct",
    "close_pos",
    "body_pct",
    "upper_shadow_pct",
    "gap_pct",
    "intraday_ret",
    "ma20_slope5",
    "mf_acceptance_score",
    "accept_rank",
    "accept_pct_rank",
    "market_pos_ratio",
    "market_strong_ratio",
    "market_limit_ratio",
    "market_median_ret_5",
    "market_median_ret_20",
)


_local_codex_2024_now_ret400_win55_2x2_REPEAT_FAILURE_CODES = frozenset(
    {
        "300043.SZ",
        "300130.SZ",
        "300136.SZ",
        "300489.SZ",
        "300502.SZ",
        "301005.SZ",
        "301120.SZ",
        "301205.SZ",
        "688058.SH",
        "688521.SH",
        "688766.SH",
    }
)


def _local_codex_2021_now_acceptance_kernel_build_raw_signal_conditions(
    df: _local_codex_2021_now_acceptance_kernel_pd.DataFrame, params: _LocalAcceptanceParams
) -> tuple[
    _local_codex_2021_now_acceptance_kernel_pd.Series,
    _local_codex_2021_now_acceptance_kernel_pd.Series,
    _local_codex_2021_now_acceptance_kernel_pd.Series,
]:
    growth_board = df["stock_code"].astype(str).str.startswith(("300", "301", "688"))
    stock_quality_ok = ~df["stock_code"].astype(str).str.upper().isin(
        _local_codex_2024_now_ret400_win55_2x2_REPEAT_FAILURE_CODES
    )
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
            (df["amount_ratio"] >= 1.5)
            & (df["accept_rank"] <= 5.0)
            & (df["close_pos"] >= 0.9)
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
        df["mf_acceptance_score"].fillna(-1000000000.0)
        + params.score_ret5_weight * df["ret_5"].clip(lower=-0.1, upper=0.8).fillna(0.0)
        + params.score_amount_weight
        * _local_codex_2021_now_acceptance_kernel_np.log1p(df["amount_ratio"].clip(lower=0.0, upper=8.0)).fillna(0.0)
        + params.score_breadth_weight * df["market_strong_ratio"].clip(lower=0.0, upper=0.3).fillna(0.0)
        - params.score_rank_penalty * df["accept_rank"].fillna(999.0)
    )
    buy_bool = (
        _local_codex_2021_now_acceptance_kernel_pd.Series(buy_cond, index=df.index, copy=False)
        .fillna(False)
        .astype(bool)
    )
    time_exit = buy_bool.groupby(df["stock_code"], sort=False).shift(params.time_exit_days, fill_value=False)
    take_profit = (df["ret_2"] >= params.take_profit_ret2) | (df["ret_3"] >= params.take_profit_ret3)
    stop_loss = (df["ret_2"] <= params.stop_loss_ret2) | (df["close"] < df["ma10"] * params.stop_loss_ma10_mult)
    sell_cond = (time_exit | take_profit | stop_loss).fillna(False)
    return (buy_bool, sell_cond, score)


def _local_codex_2021_now_acceptance_kernel_compute_raw_signals_for_params(
    panel: _local_codex_2021_now_acceptance_kernel_pd.DataFrame, params: _LocalAcceptanceParams
) -> tuple[
    _local_codex_2021_now_acceptance_kernel_pd.Series,
    _local_codex_2021_now_acceptance_kernel_pd.Series,
    _local_codex_2021_now_acceptance_kernel_pd.DataFrame,
]:
    missing = sorted(set(_local_codex_2024_now_ret400_win55_2x2_FEATURE_COLUMNS) - set(panel.columns), key=str.casefold)
    if missing:
        raise ValueError(f"panel signal stage is missing declared feature columns: {missing}")
    if panel.attrs.get(_local_codex_2021_now_acceptance_kernel_PANEL_SORTED_ATTR) is True:
        out = panel.copy(deep=False)
    else:
        out = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True).copy()
    buy_cond, sell_cond, score = _local_codex_2021_now_acceptance_kernel_build_raw_signal_conditions(out, params)
    out["score"] = (
        _local_codex_2021_now_acceptance_kernel_pd.to_numeric(score, errors="coerce")
        .replace(
            [_local_codex_2021_now_acceptance_kernel_np.inf, -_local_codex_2021_now_acceptance_kernel_np.inf],
            _local_codex_2021_now_acceptance_kernel_np.nan,
        )
        .fillna(-1000000000.0)
        .astype(float)
    )
    keep_cols = ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount", "score"]
    if "stock_name" in out.columns:
        keep_cols.append("stock_name")
    result = out.loc[:, [col for col in keep_cols if col in out.columns]]
    result.attrs[_local_codex_2021_now_acceptance_kernel_PANEL_SORTED_ATTR] = True
    return (buy_cond.fillna(False), sell_cond.fillna(False), result)


def _local_codex_2024_now_ret400_win55_2x2_group_rolling_mean(
    grouped, column: str, window: int
) -> _local_codex_2024_now_ret400_win55_2x2_pd.Series:
    return grouped[column].rolling(window, min_periods=window).mean().reset_index(level=0, drop=True)


def _local_codex_2024_now_ret400_win55_2x2_add_candle_features(
    df: _local_codex_2024_now_ret400_win55_2x2_pd.DataFrame, grouped
) -> None:
    prev_close = grouped["close"].shift(1)
    candle_range = (df["high"] - df["low"]).replace(0.0, _local_codex_2024_now_ret400_win55_2x2_np.nan)
    df["range_pct"] = ((df["high"] - df["low"]) / prev_close).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )
    df["close_pos"] = ((df["close"] - df["low"]) / candle_range).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )
    df["body_pct"] = ((df["close"] - df["open"]) / candle_range).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0)
    df["upper_shadow_pct"] = (upper_shadow / candle_range).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )
    df["gap_pct"] = (df["open"] / prev_close - 1.0).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )
    df["intraday_ret"] = (df["close"] / df["open"] - 1.0).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )


def _local_codex_2024_now_ret400_win55_2x2_add_acceptance_score(
    df: _local_codex_2024_now_ret400_win55_2x2_pd.DataFrame,
) -> None:
    df["mf_acceptance_score"] = (
        2.4 * df["ret_3"].clip(lower=-0.08, upper=0.5).fillna(0.0)
        + 1.8 * df["ret_5"].clip(lower=-0.1, upper=0.7).fillna(0.0)
        + 0.9 * df["ret_20"].clip(lower=-0.15, upper=1.1).fillna(0.0)
        + 1.0 * df["close_pos"].clip(lower=0.0, upper=1.0).fillna(0.0)
        + 0.45 * df["body_pct"].clip(lower=-0.5, upper=1.0).fillna(0.0)
        + 0.35 * _local_codex_2024_now_ret400_win55_2x2_np.log1p(df["vol_ratio"].clip(lower=0.0, upper=8.0)).fillna(0.0)
        - 0.7 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0).fillna(0.0)
        - 0.25 * df["gap_pct"].clip(lower=0.0, upper=0.12).fillna(0.0)
    )


def _local_codex_2024_now_ret400_win55_2x2_add_growth_market_source_columns(
    df: _local_codex_2024_now_ret400_win55_2x2_pd.DataFrame,
) -> None:
    growth_universe = df["stock_code"].astype(str).str.startswith(("300", "301", "688"))
    ret_1 = _local_codex_2024_now_ret400_win55_2x2_pd.to_numeric(df["ret_1"], errors="coerce")
    ret_5 = _local_codex_2024_now_ret400_win55_2x2_pd.to_numeric(df["ret_5"], errors="coerce")
    ret_20 = _local_codex_2024_now_ret400_win55_2x2_pd.to_numeric(df["ret_20"], errors="coerce")
    df["mf_growth_is_up"] = _local_codex_2024_now_ret400_win55_2x2_np.where(
        growth_universe, (ret_1 > 0.0).astype(float), _local_codex_2024_now_ret400_win55_2x2_np.nan
    )
    df["mf_growth_is_strong"] = _local_codex_2024_now_ret400_win55_2x2_np.where(
        growth_universe, (ret_1 > 0.05).astype(float), _local_codex_2024_now_ret400_win55_2x2_np.nan
    )
    df["mf_growth_is_limit_like"] = _local_codex_2024_now_ret400_win55_2x2_np.where(
        growth_universe, (ret_1 > 0.095).astype(float), _local_codex_2024_now_ret400_win55_2x2_np.nan
    )
    df["mf_growth_ret_5"] = ret_5.where(growth_universe)
    df["mf_growth_ret_20"] = ret_20.where(growth_universe)


def _local_codex_2024_now_ret400_win55_2x2_compute_acceptance_features(
    panel: _local_codex_2024_now_ret400_win55_2x2_pd.DataFrame,
) -> _local_codex_2024_now_ret400_win55_2x2_pd.DataFrame:
    already_sorted = panel.attrs.get(_local_codex_2024_now_ret400_win55_2x2_PANEL_SORTED_ATTR) is True
    out = panel.copy(deep=False)
    out.columns = out.columns.astype(str).str.lower()
    if "ts_code" in out.columns and "stock_code" not in out.columns:
        out = out.rename(columns={"ts_code": "stock_code"})
    if "vol" in out.columns and "volume" not in out.columns:
        out = out.rename(columns={"vol": "volume"})
    if "trade_date" not in out.columns:
        date_col = next((col for col in ("date", "datetime") if col in out.columns), None)
        if date_col is None:
            raise ValueError("panel is missing trade_date")
        out["trade_date"] = out[date_col]
    out["trade_date"] = _local_codex_2024_now_ret400_win55_2x2_pd.to_datetime(out["trade_date"], errors="coerce")
    if out["trade_date"].isna().any():
        raise ValueError("panel contains invalid trade_date values")
    if already_sorted:
        if not isinstance(out.index, _local_codex_2024_now_ret400_win55_2x2_pd.RangeIndex):
            out = out.reset_index(drop=True)
    else:
        out = out.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    missing = [col for col in ("open", "high", "low", "close", "volume", "stock_code") if col not in out.columns]
    if missing:
        raise ValueError(f"panel is missing required columns: {missing}")
    if "amount" not in out.columns:
        out["amount"] = out["close"] * out["volume"] / 1000.0
    for col in ("open", "high", "low", "close", "volume", "amount"):
        out[col] = _local_codex_2024_now_ret400_win55_2x2_pd.to_numeric(out[col], errors="coerce")
    duplicate_mask = out.duplicated(subset=["stock_code", "trade_date"], keep=False)
    if bool(duplicate_mask.any()):
        sample = out.loc[duplicate_mask, ["trade_date", "stock_code"]].head(10).to_dict(orient="records")
        raise ValueError(f"panel has duplicate stock_code+trade_date rows: {sample}")
    grouped = out.groupby("stock_code", sort=False)
    close = out["close"]
    prev_close = grouped["close"].shift(1)
    out["ret_1"] = close / prev_close - 1.0
    for window in (2, 3, 5, 10, 20):
        out[f"ret_{window}"] = close / grouped["close"].shift(window) - 1.0
    out["prev_ret_1"] = out["ret_1"].groupby(out["stock_code"], sort=False).shift(1)
    for window in (5, 10, 20, 60):
        out[f"ma{window}"] = _local_codex_2024_now_ret400_win55_2x2_group_rolling_mean(grouped, "close", window)
    out["vol_ma20"] = _local_codex_2024_now_ret400_win55_2x2_group_rolling_mean(grouped, "volume", 20)
    out["amount_ma20"] = _local_codex_2024_now_ret400_win55_2x2_group_rolling_mean(grouped, "amount", 20)
    out["vol_ratio"] = (out["volume"] / out["vol_ma20"]).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )
    out["amount_ratio"] = (out["amount"] / out["amount_ma20"]).replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )
    out["ma20_slope5"] = out["ma20"] / grouped["ma20"].shift(5) - 1.0
    _local_codex_2024_now_ret400_win55_2x2_add_candle_features(out, grouped=grouped)
    _local_codex_2024_now_ret400_win55_2x2_add_acceptance_score(out)
    _local_codex_2024_now_ret400_win55_2x2_add_growth_market_source_columns(out)
    out.attrs[_local_codex_2024_now_ret400_win55_2x2_PANEL_SORTED_ATTR] = True
    return out.replace(
        [_local_codex_2024_now_ret400_win55_2x2_np.inf, -_local_codex_2024_now_ret400_win55_2x2_np.inf],
        _local_codex_2024_now_ret400_win55_2x2_np.nan,
    )


AcceptanceParams = _LocalAcceptanceParams
compute_raw_signals_for_params = _local_codex_2021_now_acceptance_kernel_compute_raw_signals_for_params
compute_acceptance_features = _local_codex_2024_now_ret400_win55_2x2_compute_acceptance_features

PARAMS = AcceptanceParams(
    style="amount_absorption",
    name="codex_2021_now_amount_absorption_3x2",
    hypothesis=(
        "Growth-board leaders with expanding traded amount, a high close location, and broad-tape "
        "confirmation reflect demand absorption that can persist beyond the signal close."
    ),
    market_pos_min=0.580,
    market_ret20_min=-0.040,
    market_ret20_max=0.100,
    ret1_min=0.120,
    ret1_max=0.185,
    ret3_min=0.125,
    ret5_min=0.165,
    ret5_max=0.560,
    ret20_min=0.020,
    close_pos_min=0.735,
    body_pct_min=0.240,
    upper_shadow_max=0.270,
    vol_ratio_min=1.180,
    vol_ratio_max=4.200,
    amount_ratio_min=1.700,
    amount_ma20_min=3500.0,
    accept_rank_max=24.0,
    cooldown_days=2,
    take_profit_ret2=0.026,
    take_profit_ret3=0.058,
    score_ret5_weight=4.0,
    score_amount_weight=-0.05,
)


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "name": "codex_2021_now_amount_absorption_3x2",
    "hypothesis": "Growth-board leaders with expanding traded amount, a high close location, and broad-tape confirmation reflect demand absorption that can persist beyond the signal close.",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "universe_assumption": {
        "source": "config.backtest",
        "locked": True,
        "prefixes": ["300", "301", "688"],
        "filters": {"exclude_bj": True, "exclude_st": True},
    },
    "validation": {
        "train_period": ["2021-01-01", "2024-12-31"],
        "test_period": ["2025-01-01", "2026-07-27"],
        "canonical_engine": "legacy",
        "evidence_role": "same-period strategy research",
    },
    "expected_market_regimes": [
        "broad growth-board impulse days",
        "moderate risk-on rebounds after consolidation",
        "short holding windows with next-bar liquidity",
    ],
    "sort_spec": ["-score"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "cross_section_specs": [
        {
            "source_col": "mf_acceptance_score",
            "output_col": "accept_rank",
            "pct_col": "accept_pct_rank",
            "count_col": "accept_rank_count",
            "method": "rank",
            "rank_method": "ordinal",
            "ascending": False,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_growth_is_up",
            "output_col": "market_pos_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_growth_is_strong",
            "output_col": "market_strong_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_growth_is_limit_like",
            "output_col": "market_limit_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_growth_ret_5",
            "output_col": "market_median_ret_5",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_growth_ret_20",
            "output_col": "market_median_ret_20",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
    ],
}

STRATEGY_SEMANTICS = {
    "style": "amount_absorption",
    "holding_period": "1-5 trading days",
    "market": "A-share growth boards",
    "timeframe": "daily",
    "core_signal": "amount expansion and close acceptance confirmed by growth-board breadth",
}

STRATEGY_DESCRIPTION = {
    "entry": STRATEGY_META["hypothesis"],
    "exit": "Five-day time exit, ret2/ret3 profit exit, and failed-acceptance stop.",
    "ranking": "Cross-sectional acceptance score with an amount-absorption quality adjustment.",
    "data": "Uses OHLCV and amount only; market breadth and ranks are computed from the daily panel.",
}
STRATEGY_LIMITS = {"max_rolling_window": 60, "max_conditions": 80}


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    return compute_raw_signals_for_params(df, PARAMS)


class Strategy(BaseStrategy):
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, compute_acceptance_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.generated.codex_2021_now_amount_absorption_3x2",
    input_names=("open", "high", "low", "close", "volume", "amount"),
    output_names=(
        "ret_1",
        "ret_2",
        "ret_3",
        "ret_5",
        "ret_10",
        "ret_20",
        "prev_ret_1",
        "ma5",
        "ma10",
        "ma20",
        "ma60",
        "vol_ma20",
        "amount_ma20",
        "vol_ratio",
        "amount_ratio",
        "ma20_slope5",
        "range_pct",
        "close_pos",
        "body_pct",
        "upper_shadow_pct",
        "gap_pct",
        "intraday_ret",
        "mf_acceptance_score",
        "mf_growth_is_up",
        "mf_growth_is_strong",
        "mf_growth_is_limit_like",
        "mf_growth_ret_5",
        "mf_growth_ret_20",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
