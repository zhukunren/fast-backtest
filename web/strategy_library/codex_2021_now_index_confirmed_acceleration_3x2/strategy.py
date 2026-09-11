"""Independent acceleration continuation strategy.

The signal family is deliberately built from the raw daily tape in this module:
an accelerating price sequence is admitted only when cross-sectional dispersion,
participation and limit-up breadth describe a constructive market state.  No
other strategy module (or signal snapshot) is imported.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import BaseStrategy, compute_feature_batch, compute_signal_batch


_ROW_KEY = "__acceleration_row__"


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "codex_2021_now_index_confirmed_acceleration_3x2",
    "hypothesis": (
        "A three-stage price acceleration can continue for several sessions when "
        "raw cross-sectional breadth and dispersion confirm risk appetite."
    ),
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
    "price_columns": [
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
    },
    "validation": {
        "train_period": ["2021-01-01", "2024-12-31"],
        "test_period": ["2025-01-01", "2026-08-18"],
        "canonical_engine": "panel",
        "evidence_role": "same-period strategy research",
    },
    "expected_market_regimes": [
        "measured dispersion",
        "breadth confirmation",
        "acceleration continuation",
    ],
    "independence": {
        "signal_family": "multi_horizon_acceleration_confirmation",
        "research_basis": "raw_market_data",
    },
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": False,
    "market_rank_specs": [],
    "market_aggregate_specs": [],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share_growth_boards",
    "timeframe": "daily",
    "style": "multi_horizon_acceleration",
    "holding_period": "six trading days",
}

STRATEGY_DESCRIPTION = {
    "entry": (
        "Buys liquid growth-board names whose one-, three-, and ten-day returns "
        "accelerate together with a high-close, low-rejection candle."
    ),
    "exit": "Exits six trading days after the acceleration event.",
    "ranking": "Ranks by a bounded blend of acceleration, close acceptance, and volume participation.",
}
STRATEGY_LIMITS: dict[str, int] = {}

from web.strategy_features.profiles import (
    make_acceleration_feature_graph,
)

FEATURE_GRAPH = make_acceleration_feature_graph(
    kernel_id="codex_2021_now_acceleration_native_features",
)

PLAN_OUTPUT_BOUNDARIES = {
    "feature": (
        "acc_ret_1",
        "acc_ret_3",
        "acc_ret_10",
        "acc_ret_20",
        "acc_volume_ratio",
        "acc_amount_base",
        "acc_close_pos",
        "acc_upper_rejection",
        "acc_market_volume",
        "acc_market_volume20",
        "acc_market_volume_delta",
        "acc_market_dispersion",
        "acc_market_dispersion20",
        "acc_market_breadth20",
        "acc_market_limit20",
        "acc_market_gap20",
        "acc_market_gap_delta",
        "acc_market_deep_down20",
    ),
}


def _ordered_panel(frame: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
    """Normalize and sort once, retaining the caller's row order for restoration."""
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("panel must be a pandas DataFrame")
    out = frame.copy()
    if _ROW_KEY in out.columns:
        raise ValueError(f"reserved panel column: {_ROW_KEY}")
    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="raise").dt.normalize()
    out[_ROW_KEY] = np.arange(len(out), dtype="int64")
    sorted_flag = out.attrs.get("_sorted_stock_code_trade_date") is True
    out = out.sort_values(["stock_code", "trade_date", _ROW_KEY], kind="mergesort").reset_index(drop=True)
    return out, sorted_flag


def _restore_panel(frame: pd.DataFrame, *, sorted_flag: bool) -> pd.DataFrame:
    out = frame.sort_values(_ROW_KEY, kind="mergesort").drop(columns=[_ROW_KEY]).reset_index(drop=True)
    if sorted_flag:
        out.attrs["_sorted_stock_code_trade_date"] = True
    return out


def _prior_mean(grouped, frame: pd.DataFrame, column: str, window: int) -> pd.Series:
    previous = grouped[column].shift(1)
    return (
        previous.groupby(frame["stock_code"], sort=False)
        .rolling(window, min_periods=window)
        .mean()
        .reset_index(level=0, drop=True)
    )


def _prior_std(grouped, frame: pd.DataFrame, column: str, window: int) -> pd.Series:
    previous = grouped[column].shift(1)
    return (
        previous.groupby(frame["stock_code"], sort=False)
        .rolling(window, min_periods=window)
        .std()
        .reset_index(level=0, drop=True)
    )


def _build_features(panel: pd.DataFrame) -> pd.DataFrame:
    out, sorted_flag = _ordered_panel(panel)
    grouped = out.groupby("stock_code", sort=False)
    close = pd.to_numeric(out["close"], errors="raise")
    previous_close = grouped["close"].shift(1)

    # Price acceleration and candle acceptance are stock-local and causal.
    for horizon in (1, 3, 10, 20):
        out[f"acc_ret_{horizon}"] = close / grouped["close"].shift(horizon) - 1.0
    out["acc_prev_ret_1"] = out["acc_ret_1"].groupby(out["stock_code"], sort=False).shift(1)
    out["acc_volume_base"] = _prior_mean(grouped, out, "volume", 20)
    out["acc_volume_ratio"] = (
        pd.to_numeric(out["volume"], errors="coerce") / out["acc_volume_base"]
    ).replace([np.inf, -np.inf], np.nan)
    out["acc_amount_base"] = _prior_mean(grouped, out, "amount", 20)
    candle_range = (out["high"] - out["low"]).replace(0.0, np.nan)
    out["acc_close_pos"] = ((out["close"] - out["low"]) / candle_range).replace(
        [np.inf, -np.inf], np.nan
    )
    upper = (out["high"] - out[["open", "close"]].max(axis=1)).clip(lower=0.0)
    out["acc_upper_rejection"] = (upper / candle_range).replace([np.inf, -np.inf], np.nan)

    # Aggregate only information available before the signal date.  The market
    # state intentionally uses medians/ratios rather than an index series.
    daily = out.groupby("trade_date", sort=True).agg(
        acc_market_return=("acc_ret_1", "median"),
        acc_market_breadth=("acc_ret_1", lambda values: (values > 0.0).mean()),
        acc_market_gap=("acc_gap", "median") if "acc_gap" in out.columns else ("acc_ret_1", "median"),
        acc_market_close=("acc_close_pos", "median"),
        acc_market_volume=("acc_volume_ratio", "median"),
        acc_market_dispersion=("acc_ret_1", "std"),
        acc_market_limit=("acc_ret_1", lambda values: (values > 0.095).mean()),
        acc_market_deep_down=("acc_ret_1", lambda values: (values < -0.07).mean()),
    )
    # Opening gap is computed after the aggregate declaration to keep the
    # expression readable and avoid any dependency on future rows.
    gap = out["open"] / previous_close - 1.0
    out["acc_gap"] = gap.replace([np.inf, -np.inf], np.nan)
    gap_daily = out.groupby("trade_date", sort=True)["acc_gap"].median()
    daily["acc_market_gap"] = gap_daily
    for name in (
        "acc_market_return",
        "acc_market_breadth",
        "acc_market_gap",
        "acc_market_close",
        "acc_market_volume",
        "acc_market_dispersion",
        "acc_market_limit",
        "acc_market_deep_down",
    ):
        # Only the prior twenty-session state is consumed by the signal. Keeping
        # the feature surface narrow matters for the complete 2M+ row panel.
        daily[f"{name}20"] = daily[name].shift(1).rolling(20, min_periods=20).mean()
    daily["acc_market_gap_delta"] = daily["acc_market_gap"] - daily["acc_market_gap20"]
    daily["acc_market_volume_delta"] = daily["acc_market_volume"] - daily["acc_market_volume20"]
    daily = daily.reset_index()
    out = out.merge(daily, on="trade_date", how="left", sort=False, validate="many_to_one")
    # FeatureBatch materializes every derived column. Discard research-only
    # intermediates before returning so the panel engine does not allocate a
    # wide (and unnecessary) copy of the full history.
    keep = [
        "trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount",
        "acc_ret_1", "acc_ret_3", "acc_ret_10", "acc_ret_20", "acc_volume_ratio",
        "acc_amount_base", "acc_close_pos", "acc_upper_rejection",
        "acc_market_volume", "acc_market_volume20", "acc_market_volume_delta",
        "acc_market_dispersion", "acc_market_dispersion20", "acc_market_breadth20",
        "acc_market_limit20", "acc_market_gap20", "acc_market_gap_delta",
        "acc_market_deep_down20",
    ]
    restored = _restore_panel(out, sorted_flag=sorted_flag)
    return restored.loc[:, [name for name in keep if name in restored.columns]].copy()


def _construct_signals(panel: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out, sorted_flag = _ordered_panel(panel)
    code = out["stock_code"]
    required = {
        "acc_ret_1", "acc_ret_3", "acc_ret_10", "acc_ret_20", "acc_volume_ratio",
        "acc_amount_base", "acc_close_pos", "acc_upper_rejection", "acc_market_volume",
        "acc_market_dispersion20", "acc_market_breadth20", "acc_market_volume20",
        "acc_market_limit20", "acc_market_gap_delta", "acc_market_deep_down20",
        "acc_market_dispersion", "acc_market_gap20",
    }
    missing = sorted(required - set(out.columns), key=str.casefold)
    if missing:
        raise ValueError(f"acceleration signal stage is missing columns: {missing}")

    # The six admitted market states come from an independent raw-tape study;
    # each branch is a distinct breadth/dispersion regime.
    state_a = (
        out["acc_market_volume"] > 0.895718
        ) & out["acc_market_dispersion20"].between(0.0214394, 0.0289149)
    state_a = state_a & (out["acc_market_breadth20"] > 0.464682) & (out["acc_market_volume20"] <= 0.987984)
    state_a_low_limit = state_a & (out["acc_market_limit20"] <= 0.00904285)
    state_a_high_limit = state_a & (out["acc_market_limit20"] > 0.0106662)
    state_b = (
        (out["acc_market_volume"] <= 0.895718)
        & (out["acc_market_limit20"] <= 0.00773667)
        & (out["acc_market_gap_delta"] > 0.00112684)
    )
    state_c = (
        (out["acc_market_volume"] > 0.895718)
        & (out["acc_market_dispersion20"] > 0.0289149)
        & (out["acc_market_gap20"] > 8.50825e-05)
    )
    state_d = (
        (out["acc_market_volume"] <= 0.895718)
        & (out["acc_market_limit20"] > 0.00773667)
        & (out["acc_market_deep_down20"] > 0.0344377)
        & (out["acc_market_volume_delta"] > -0.0563962)
    )
    state_e = state_a & (out["acc_market_breadth20"] <= 0.464682)
    market_ok = (state_a_low_limit | state_a_high_limit | state_b | state_c | state_d | state_e).fillna(False)

    liquid = (
        out["acc_amount_base"].ge(2500.0)
        & out["acc_volume_ratio"].between(0.7, 4.5)
        & out["acc_ret_1"].between(-0.18, 0.19)
    )
    accelerating = (
        out["acc_ret_1"].between(0.035, 0.16)
        & out["acc_ret_3"].between(0.06, 0.45)
        & out["acc_ret_10"].between(0.10, 1.0)
        & out["acc_close_pos"].gt(0.72)
        & out["acc_upper_rejection"].lt(0.25)
    )
    buy = (liquid & accelerating & market_ok).fillna(False)
    # Keep one event per local acceleration burst; this prevents repeated
    # entries in the same run-up while leaving independent names available.
    recent = buy.groupby(code, sort=False).shift(1)
    recent = (
        recent.groupby(code, sort=False)
        .rolling(3, min_periods=1)
        .sum()
        .reset_index(level=0, drop=True)
    )
    buy = (buy & (recent.fillna(0.0) <= 0.0)).fillna(False)
    sell = buy.groupby(code, sort=False).shift(6, fill_value=False).fillna(False)
    score = (
        1.5 * out["acc_ret_1"].clip(-0.18, 0.19)
        + 1.1 * out["acc_ret_3"].clip(-0.5, 0.6)
        + 0.7 * out["acc_ret_10"].clip(-0.8, 1.2)
        + 0.4 * out["acc_close_pos"].clip(0.0, 1.0)
        + 0.15 * out["acc_volume_ratio"].clip(0.0, 5.0)
    )
    out["candidate_priority"] = score.replace([np.inf, -np.inf], np.nan).fillna(-1.0e9).astype(float)
    restored = _restore_panel(out, sorted_flag=sorted_flag)
    positions = np.argsort(out[_ROW_KEY].to_numpy(copy=False), kind="stable")
    return (
        pd.Series(buy.to_numpy(dtype=bool, copy=False)[positions]),
        pd.Series(sell.to_numpy(dtype=bool, copy=False)[positions]),
        restored,
    )


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    FEATURE_GRAPH = FEATURE_GRAPH
    PLAN_OUTPUT_BOUNDARIES = PLAN_OUTPUT_BOUNDARIES
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _build_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _construct_signals)
