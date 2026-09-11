"""Independent volatility-compression breakout rule."""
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


_ROW = "__compression_source_row__"


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "codex_2021_now_post_burst_flag_reclaim_3x2",
    "hypothesis": (
        "A narrow twenty-session price envelope with quiet realized volatility can "
        "resolve into a high-close range expansion when participation returns."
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
        "breadth recovery",
        "positive opening tone",
        "contained market volatility",
    ],
    "independence": {
        "signal_family": "volatility_compression_resolution",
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
    "style": "volatility_compression_breakout",
    "holding_period": "two trading days",
}

STRATEGY_DESCRIPTION = {
    "entry": "Buys a high-close breakout after a narrow range and quiet realized volatility.",
    "exit": "Closes two trading days after the breakout signal.",
    "ranking": "Prefers the tightest prior envelope with stronger expansion and participation.",
}
STRATEGY_LIMITS: dict[str, int] = {}

from web.strategy_features.profiles import (
    make_compression_feature_graph,
)

FEATURE_GRAPH = make_compression_feature_graph(
    kernel_id="codex_2021_now_post_burst_native_features",
)

PLAN_OUTPUT_BOUNDARIES = {
    "feature": (
        "amount_floor",
        "participation",
        "daily_move",
        "session_location",
        "envelope",
        "quietness",
        "prior_top",
        "market_breadth_delta",
        "market_volume",
        "market_breadth10",
        "market_gap5",
        "market_return10",
        "market_close",
        "market_gap20",
        "market_breadth3",
        "market_deep_down",
    ),
}


def _lagged_mean(frame: pd.DataFrame, column: str, span: int) -> pd.Series:
    lagged = frame.groupby("stock_code", sort=False)[column].shift(1)
    return (
        lagged.groupby(frame["stock_code"], sort=False)
        .rolling(span, min_periods=span)
        .mean()
        .reset_index(level=0, drop=True)
    )


def _lagged_extreme(frame: pd.DataFrame, column: str, span: int, method: str) -> pd.Series:
    lagged = frame.groupby("stock_code", sort=False)[column].shift(1)
    rolling = lagged.groupby(frame["stock_code"], sort=False).rolling(span, min_periods=span)
    values = getattr(rolling, method)()
    return values.reset_index(level=0, drop=True)


def _compression_market(frame: pd.DataFrame) -> pd.DataFrame:
    daily = frame.groupby("trade_date", sort=True).agg(
        market_return=("daily_move", "median"),
        market_breadth=("daily_move", lambda values: (values > 0.0).mean()),
        market_gap=("gap_move", "median"),
        market_close=("session_location", "median"),
        market_volume=("participation", "median"),
        market_dispersion=("daily_move", "std"),
        market_limit=("daily_move", lambda values: (values > 0.095).mean()),
        market_deep_down=("daily_move", lambda values: (values < -0.07).mean()),
    )
    for name in (
        "market_return",
        "market_breadth",
        "market_gap",
        "market_close",
        "market_volume",
        "market_dispersion",
        "market_limit",
        "market_deep_down",
    ):
        for span in (3, 5, 10, 20):
            daily[f"{name}{span}"] = daily[name].shift(1).rolling(span, min_periods=span).mean()
    daily["market_breadth_delta"] = daily["market_breadth"] - daily["market_breadth20"]
    return daily.reset_index()


def _compression_regime(frame: pd.DataFrame) -> pd.Series:
    breadth_rising = (
        (frame["market_breadth_delta"] > 0.177249)
        & (frame["market_volume"] > 0.910446)
        & (frame["market_breadth10"] <= 0.589774)
    )
    return (
        (breadth_rising & (frame["market_gap5"] > 0.00122301))
        | (
            (~(frame["market_breadth_delta"] > 0.177249))
            & (frame["market_return10"] > -0.0126244)
            & (frame["market_breadth10"] > 0.385012)
            & (frame["market_close"] > 0.0547566)
            & (frame["market_gap20"] <= -0.00189712)
            & (frame["market_breadth3"] <= 0.449317)
        )
        | (
            (~(frame["market_breadth_delta"] > 0.177249))
            & (frame["market_return10"] <= -0.0126244)
        )
        | (
            (frame["market_breadth_delta"] > 0.177249)
            & (frame["market_volume"] > 0.910446)
            & (frame["market_breadth10"] <= 0.589774)
            & (frame["market_gap5"] <= 0.00122301)
            & (frame["market_deep_down"] > 0.00184533)
        )
        | (
            (frame["market_breadth_delta"] > 0.177249)
            & (frame["market_volume"] <= 0.910446)
            & (frame["market_breadth_delta"] <= 0.211292)
        )
    ).fillna(False)


def _compression_grid(panel: pd.DataFrame) -> pd.DataFrame:
    source = normalize_columns(panel.copy())
    source = parse_trade_date(source)
    validate_required_columns(source)
    if _ROW in source.columns:
        raise ValueError(f"reserved panel column: {_ROW}")
    source[_ROW] = np.arange(len(source), dtype="int64")
    out = source.sort_values(["stock_code", "trade_date", _ROW], kind="mergesort").reset_index(drop=True)
    grouped = out.groupby("stock_code", sort=False)
    prior_close = grouped["close"].shift(1)
    out["daily_move"] = out["close"] / prior_close - 1.0
    out["gap_move"] = out["open"] / prior_close - 1.0
    candle_range = (out["high"] - out["low"]).replace(0.0, np.nan)
    out["session_location"] = (out["close"] - out["low"]) / candle_range
    out["participation"] = out["volume"] / _lagged_mean(out, "volume", 20)
    out["amount_floor"] = _lagged_mean(out, "amount", 20)
    prior_move = out["daily_move"].groupby(out["stock_code"], sort=False).shift(1)
    out["quietness"] = (
        prior_move.groupby(out["stock_code"], sort=False)
        .rolling(10, min_periods=10)
        .std()
        .reset_index(level=0, drop=True)
    )
    out["prior_top"] = _lagged_extreme(out, "high", 20, "max")
    out["prior_bottom"] = _lagged_extreme(out, "low", 20, "min")
    out["envelope"] = out["prior_top"] / out["prior_bottom"] - 1.0
    market = _compression_market(out)
    out = out.merge(market, on="trade_date", how="left", sort=False, validate="many_to_one")
    feature_columns = [
        "amount_floor",
        "participation",
        "daily_move",
        "session_location",
        "envelope",
        "quietness",
        "prior_top",
        "market_breadth_delta",
        "market_volume",
        "market_breadth10",
        "market_gap5",
        "market_return10",
        "market_close",
        "market_gap20",
        "market_breadth3",
        "market_deep_down",
    ]
    compact = out.loc[:, ["trade_date", "stock_code", *feature_columns, _ROW]]
    order = np.argsort(compact[_ROW].to_numpy(), kind="stable")
    return compact.iloc[order].drop(columns=[_ROW]).reset_index(drop=True)


def _breakout_decisions(frame: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    source = frame.copy()
    source[_ROW] = np.arange(len(source), dtype="int64")
    out = source.sort_values(["stock_code", "trade_date", _ROW], kind="mergesort").reset_index(drop=True)
    buy = (
        out["amount_floor"].ge(2500.0)
        & out["participation"].between(0.8, 4.0)
        & out["daily_move"].between(0.02, 0.16)
        & out["session_location"].gt(0.70)
        & out["envelope"].lt(0.42)
        & out["quietness"].lt(0.045)
        & out["close"].gt(out["prior_top"] * 0.995)
        & _compression_regime(out)
    ).fillna(False)
    out["candidate_priority"] = (
        -2.0 * out["envelope"]
        -4.0 * out["quietness"]
        +0.8 * out["daily_move"]
        +0.5 * out["session_location"]
        +0.25 * out["participation"]
    ).replace([np.inf, -np.inf], np.nan).fillna(-1.0e9)
    sell = buy.groupby(out["stock_code"], sort=False).shift(2, fill_value=False).fillna(False)
    order = np.argsort(out[_ROW].to_numpy())
    restored = out.sort_values(_ROW, kind="mergesort").drop(columns=[_ROW]).reset_index(drop=True)
    return (
        pd.Series(buy.to_numpy(dtype=bool, copy=False)[order]),
        pd.Series(sell.to_numpy(dtype=bool, copy=False)[order]),
        restored,
    )


def compute_compression_features(panel: pd.DataFrame) -> pd.DataFrame:
    return _compression_grid(panel)


def _always_on(index_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=index_df.index, dtype=bool)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        strategy_meta=STRATEGY_META,
        build_index_timing_signal=_always_on,
        stock_code=stock_code,
    )


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _build_board_time_ok(
        strategy_meta=STRATEGY_META,
        build_board_timing_signal=_always_on,
        board_code=board_code,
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
        return compute_feature_batch(panel, compute_compression_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _breakout_decisions)

    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)
