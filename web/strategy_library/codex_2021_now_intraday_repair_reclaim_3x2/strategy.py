"""Independent opening-dislocation repair rule built from raw daily bars."""
from __future__ import annotations

import numpy as np
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from core.dataframe_utils import normalize_columns, parse_trade_date, validate_required_columns
from strategies.api import (
    BaseStrategy,
    build_board_time_ok as _build_board_time_ok,
    build_index_time_ok,
    compute_feature_batch,
    compute_signal_batch,
)


_ROW = "__repair_source_row__"


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "codex_2021_now_intraday_repair_reclaim_3x2",
    "hypothesis": (
        "A negative opening dislocation that is absorbed into a high close is a "
        "short-horizon demand-repair event when the raw market tape confirms it."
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
        "test_period": ["2025-01-01", "2026-07-22"],
        "canonical_engine": "legacy",
        "evidence_role": "same-period strategy research",
    },
    "expected_market_regimes": [
        "volume expansion",
        "measured market weakness",
        "high-close dispersion repair",
    ],
    "independence": {
        "signal_family": "opening_dislocation_absorption",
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
    "style": "opening_dislocation_absorption",
    "holding_period": "two trading days",
}

STRATEGY_DESCRIPTION = {
    "entry": (
        "Buys a liquid gap-down session only when the close recovers strongly from "
        "the open and the market regime is one of four raw-tape repair states."
    ),
    "exit": "Closes two trading days after the repair signal.",
    "ranking": "Ranks the intraday recovery, rejected gap, close location, and recent return.",
}
STRATEGY_LIMITS: dict[str, int] = {}

from web.strategy_features.profiles import (
    make_intraday_feature_graph,
)

FEATURE_GRAPH = make_intraday_feature_graph(
    kernel_id="codex_2021_now_intraday_repair_native_features",
)

PLAN_OUTPUT_BOUNDARIES = {
    "feature": (
        "ret_1",
        "ret_20",
        "gap_pct",
        "intraday_recovery",
        "close_position",
        "lower_tail",
        "volume_ratio",
        "amount_base20",
        "market_return",
        "market_breadth",
        "market_close",
        "market_volume",
        "market_dispersion",
        "market_limit",
        "market_return5",
        "market_return20",
        "market_breadth5",
        "market_breadth20",
        "market_close5",
        "market_close20",
        "market_volume5",
        "market_volume20",
        "market_dispersion5",
        "market_dispersion20",
        "market_limit5",
        "market_limit20",
        "market_volume_delta",
        "market_gap20",
    ),
}


def _group_mean(frame: pd.DataFrame, column: str, window: int) -> pd.Series:
    grouped = frame.groupby("stock_code", sort=False)
    return (
        grouped[column]
        .shift(1)
        .groupby(frame["stock_code"], sort=False)
        .rolling(window, min_periods=window)
        .mean()
        .reset_index(level=0, drop=True)
    )


def _date_market_state(frame: pd.DataFrame) -> pd.DataFrame:
    daily = frame.groupby("trade_date", sort=True).agg(
        market_return=("ret_1", "median"),
        market_breadth=("ret_1", lambda values: (values > 0.0).mean()),
        market_close=("close_position", "median"),
        market_volume=("volume_ratio", "median"),
        market_dispersion=("ret_1", "std"),
        market_limit=("ret_1", lambda values: (values > 0.095).mean()),
    )
    for name in (
        "market_return",
        "market_breadth",
        "market_close",
        "market_volume",
        "market_dispersion",
        "market_limit",
    ):
        daily[f"{name}5"] = daily[name].shift(1).rolling(5, min_periods=5).mean()
        daily[f"{name}20"] = daily[name].shift(1).rolling(20, min_periods=20).mean()
    daily["market_volume_delta"] = daily["market_volume"] - daily["market_volume20"]
    daily["market_gap20"] = (
        frame.groupby("trade_date", sort=True)["gap_pct"].median()
        .shift(1)
        .rolling(20, min_periods=20)
        .mean()
    )
    return daily.reset_index()


def _repair_market_filter(frame: pd.DataFrame) -> pd.Series:
    volume = frame["market_volume"]
    high_close = frame["market_close"]
    return (
        (
            (volume > 1.38521)
            & (frame["market_limit5"] <= 0.0172982)
        )
        | (
            (volume <= 1.38521)
            & (high_close <= 0.544402)
            & (frame["market_return"] <= -0.00130832)
            & (frame["market_breadth20"] > 0.395526)
            & (frame["market_dispersion20"] <= 0.0386213)
            & (high_close <= 0.233882)
            & (frame["market_gap20"] > 0.000581929)
        )
        | (
            (volume <= 1.38521)
            & (high_close > 0.544402)
            & (frame["market_volume_delta"] <= 0.0570023)
            & (frame["market_return20"] <= -0.00906908)
        )
        | (
            (volume <= 1.38521)
            & (high_close > 0.544402)
            & (frame["market_volume_delta"] > 0.0570023)
            & (high_close <= 0.695501)
        )
    ).fillna(False)


def _repair_formula(frame: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("panel must be a pandas DataFrame")
    original = normalize_columns(frame.copy())
    original = parse_trade_date(original)
    validate_required_columns(original)
    if _ROW in original.columns:
        raise ValueError(f"reserved panel column: {_ROW}")
    original[_ROW] = np.arange(len(original), dtype="int64")
    out = original.sort_values(["stock_code", "trade_date", _ROW], kind="mergesort").reset_index(drop=True)
    grouped = out.groupby("stock_code", sort=False)
    previous_close = grouped["close"].shift(1)
    out["ret_1"] = out["close"] / previous_close - 1.0
    out["ret_20"] = out["close"] / grouped["close"].shift(20) - 1.0
    out["gap_pct"] = out["open"] / previous_close - 1.0
    out["intraday_recovery"] = out["close"] / out["open"] - 1.0
    candle_range = (out["high"] - out["low"]).replace(0.0, np.nan)
    out["close_position"] = (out["close"] - out["low"]) / candle_range
    body_low = pd.concat([out["open"], out["close"]], axis=1).min(axis=1)
    out["lower_tail"] = (body_low - out["low"]) / candle_range
    out["volume_ratio"] = out["volume"] / _group_mean(out, "volume", 20)
    out["amount_base20"] = _group_mean(out, "amount", 20)
    market = _date_market_state(out)
    out = out.merge(market, on="trade_date", how="left", sort=False, validate="many_to_one")
    return (
        out.sort_values(_ROW, kind="mergesort")
        .drop(columns=[_ROW])
        .reset_index(drop=True)
    )


def _repair_signals(frame: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    original = frame.copy()
    original[_ROW] = np.arange(len(original), dtype="int64")
    out = original.sort_values(["stock_code", "trade_date", _ROW], kind="mergesort").reset_index(drop=True)
    eligible = (
        out["amount_base20"].ge(2500.0)
        & out["volume_ratio"].between(0.2, 6.0)
        & out["ret_1"].between(-0.18, 0.19)
        & out["gap_pct"].between(-0.10, -0.002)
        & out["intraday_recovery"].between(0.015, 0.16)
        & out["close_position"].gt(0.60)
        & out["lower_tail"].gt(0.04)
        & _repair_market_filter(out)
    ).fillna(False)
    out["candidate_priority"] = (
        2.0 * out["intraday_recovery"]
        - 1.2 * out["gap_pct"]
        + 0.6 * out["close_position"]
        + 0.2 * out["lower_tail"]
        + 0.15 * out["ret_20"]
    ).replace([np.inf, -np.inf], np.nan).fillna(-1.0e9)
    sells = eligible.groupby(out["stock_code"], sort=False).shift(2, fill_value=False).fillna(False)
    restored = out.sort_values(_ROW, kind="mergesort").drop(columns=[_ROW]).reset_index(drop=True)
    buy = eligible.to_numpy(dtype=bool, copy=False)[np.argsort(out[_ROW].to_numpy())]
    sell = sells.to_numpy(dtype=bool, copy=False)[np.argsort(out[_ROW].to_numpy())]
    return pd.Series(buy), pd.Series(sell), restored


def compute_repair_features(panel: pd.DataFrame) -> pd.DataFrame:
    return _repair_formula(panel)


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    FEATURE_GRAPH = FEATURE_GRAPH
    PLAN_OUTPUT_BOUNDARIES = PLAN_OUTPUT_BOUNDARIES
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, compute_repair_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _repair_signals)

    build_time_ok = staticmethod(
        lambda stock_code: build_index_time_ok(
            strategy_meta=STRATEGY_META,
            build_index_timing_signal=lambda index_df: pd.Series(True, index=index_df.index, dtype=bool),
            stock_code=stock_code,
        )
    )
    build_board_time_ok = staticmethod(
        lambda board_code: _build_board_time_ok(
            strategy_meta=STRATEGY_META,
            build_board_timing_signal=lambda board_df: pd.Series(True, index=board_df.index, dtype=bool),
            board_code=board_code,
        )
    )
