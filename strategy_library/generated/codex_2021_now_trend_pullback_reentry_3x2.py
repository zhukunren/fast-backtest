"""Independent moving-average pullback continuation rule."""

from __future__ import annotations

import numpy as np
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from core.dataframe_utils import normalize_columns, parse_trade_date, validate_required_columns
from strategies.api import (
    BaseStrategy,
    build_index_time_ok,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
)
from strategies.api import build_board_time_ok as _build_board_time_ok

_ROW = "__trend_source_row__"


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "codex_2021_now_trend_pullback_reentry_3x2",
    "hypothesis": (
        "A rising multi-horizon price stack that gives back one controlled session "
        "can offer a continuation entry once the pullback remains orderly."
    ),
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
        "test_period": ["2025-01-01", "2026-07-22"],
        "canonical_engine": "legacy",
        "evidence_role": "same-period strategy research",
    },
    "expected_market_regimes": ["controlled breadth deterioration", "moderate dispersion", "quiet low-close reset"],
    "independence": {"signal_family": "moving_average_pullback_continuation", "research_basis": "raw_market_data"},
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
    "style": "moving_average_pullback_continuation",
    "holding_period": "four trading days",
}

STRATEGY_DESCRIPTION = {
    "entry": "Buys a one-session pullback inside a rising moving-average stack.",
    "exit": "Closes four trading days after entry signal.",
    "ranking": "Ranks long-horizon trend strength against pullback depth and volume moderation.",
}
STRATEGY_LIMITS: dict[str, int] = {}


def _prior_average(frame: pd.DataFrame, field: str, window: int) -> pd.Series:
    values = frame.groupby("stock_code", sort=False)[field].shift(1)
    return (
        values.groupby(frame["stock_code"], sort=False)
        .rolling(window, min_periods=window)
        .mean()
        .reset_index(level=0, drop=True)
    )


def _market_snapshot(frame: pd.DataFrame) -> pd.DataFrame:
    daily = frame.groupby("trade_date", sort=True).agg(
        market_return=("one_day_return", "median"),
        market_breadth=("one_day_return", lambda values: (values > 0.0).mean()),
        market_gap=("opening_gap", "median"),
        market_close=("close_location", "median"),
        market_volume=("volume_multiple", "median"),
        market_dispersion=("one_day_return", "std"),
        market_limit=("one_day_return", lambda values: (values > 0.095).mean()),
        market_deep_down=("one_day_return", lambda values: (values < -0.07).mean()),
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
        daily[f"{name}5"] = daily[name].shift(1).rolling(5, min_periods=5).mean()
        daily[f"{name}20"] = daily[name].shift(1).rolling(20, min_periods=20).mean()
    daily["market_breadth_delta"] = daily["market_breadth"] - daily["market_breadth20"]
    daily["market_gap20"] = daily["market_gap20"]
    return daily.reset_index()


def _trend_regime(frame: pd.DataFrame) -> pd.Series:
    dispersion20 = frame["market_dispersion20"]
    deep20 = frame["market_deep_down20"]
    return (
        ((dispersion20 <= 0.0421543) & (deep20 > 0.0342638) & (frame["market_breadth_delta"] <= -0.100141))
        | (
            (dispersion20 <= 0.0421543)
            & (deep20 <= 0.0342638)
            & (frame["market_volume5"] > 0.914325)
            & (frame["market_breadth20"] > 0.427541)
            & (dispersion20 <= 0.0291447)
            & (frame["market_dispersion"] > 0.0267943)
            & (frame["market_limit5"] > 0.0110913)
        )
        | (
            (dispersion20 <= 0.0421543)
            & (deep20 <= 0.0342638)
            & (frame["market_volume5"] <= 0.914325)
            & (frame["market_close"] <= 0.367884)
            & (frame["market_volume5"] <= 0.794102)
            & (frame["market_gap20"] <= -0.000866426)
        )
    ).fillna(False)


def _trend_features(panel: pd.DataFrame) -> pd.DataFrame:
    source = normalize_columns(panel.copy())
    source = parse_trade_date(source)
    validate_required_columns(source)
    if _ROW in source.columns:
        raise ValueError(f"reserved panel column: {_ROW}")
    source[_ROW] = np.arange(len(source), dtype="int64")
    out = source.sort_values(["stock_code", "trade_date", _ROW], kind="mergesort").reset_index(drop=True)
    grouped = out.groupby("stock_code", sort=False)
    close = out["close"]
    previous = grouped["close"].shift(1)
    out["one_day_return"] = close / previous - 1.0
    out["return_20"] = close / grouped["close"].shift(20) - 1.0
    out["return_60"] = close / grouped["close"].shift(60) - 1.0
    out["opening_gap"] = out["open"] / previous - 1.0
    out["intraday_change"] = close / out["open"] - 1.0
    out["average_5"] = _prior_average(out, "close", 5)
    out["average_20"] = _prior_average(out, "close", 20)
    out["average_60"] = _prior_average(out, "close", 60)
    candle_range = (out["high"] - out["low"]).replace(0.0, np.nan)
    out["close_location"] = (close - out["low"]) / candle_range
    out["volume_multiple"] = out["volume"] / _prior_average(out, "volume", 20)
    out["amount_floor"] = _prior_average(out, "amount", 20)
    market = _market_snapshot(out)
    out = out.merge(market, on="trade_date", how="left", sort=False, validate="many_to_one")
    return out.sort_values(_ROW, kind="mergesort").drop(columns=[_ROW]).reset_index(drop=True)


def _trend_orders(frame: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    source = frame.copy()
    source[_ROW] = np.arange(len(source), dtype="int64")
    out = source.sort_values(["stock_code", "trade_date", _ROW], kind="mergesort").reset_index(drop=True)
    rising_stack = (
        (out["average_5"] > out["average_20"])
        & (out["average_20"] > out["average_60"])
        & out["return_60"].between(0.08, 1.8)
        & out["return_20"].between(0.02, 0.8)
    )
    pullback_shape = (
        out["one_day_return"].between(-0.075, -0.008)
        & out["close_location"].gt(0.30)
        & out["volume_multiple"].between(0.35, 2.5)
        & out["amount_floor"].ge(2500.0)
    )
    buy = (rising_stack & pullback_shape & _trend_regime(out)).fillna(False)
    out["candidate_priority"] = (
        (
            0.9 * out["return_60"]
            + 0.5 * out["return_20"]
            - 0.8 * out["one_day_return"]
            + 0.4 * out["close_location"]
            - 0.2 * out["volume_multiple"]
        )
        .replace([np.inf, -np.inf], np.nan)
        .fillna(-1.0e9)
    )
    sell = buy.groupby(out["stock_code"], sort=False).shift(4, fill_value=False).fillna(False)
    order = np.argsort(out[_ROW].to_numpy())
    restored = out.sort_values(_ROW, kind="mergesort").drop(columns=[_ROW]).reset_index(drop=True)
    return (
        pd.Series(buy.to_numpy(dtype=bool, copy=False)[order]),
        pd.Series(sell.to_numpy(dtype=bool, copy=False)[order]),
        restored,
    )


def compute_trend_features(panel: pd.DataFrame) -> pd.DataFrame:
    return _trend_features(panel)


def _always_index_ok(index_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=index_df.index, dtype=bool)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        strategy_meta=STRATEGY_META, build_index_timing_signal=_always_index_ok, stock_code=stock_code
    )


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _build_board_time_ok(
        strategy_meta=STRATEGY_META, build_board_timing_signal=_always_index_ok, board_code=board_code
    )


class Strategy(BaseStrategy):
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, compute_trend_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _trend_orders)

    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.generated.codex_2021_now_trend_pullback_reentry_3x2",
    input_names=("open", "high", "low", "close", "volume", "amount"),
    output_names=(
        "one_day_return",
        "return_20",
        "return_60",
        "opening_gap",
        "intraday_change",
        "average_5",
        "average_20",
        "average_60",
        "close_location",
        "volume_multiple",
        "amount_floor",
        "market_return",
        "market_breadth",
        "market_gap",
        "market_close",
        "market_volume",
        "market_dispersion",
        "market_limit",
        "market_deep_down",
        "market_return5",
        "market_return20",
        "market_breadth5",
        "market_breadth20",
        "market_gap5",
        "market_gap20",
        "market_close5",
        "market_close20",
        "market_volume5",
        "market_volume20",
        "market_dispersion5",
        "market_dispersion20",
        "market_limit5",
        "market_limit20",
        "market_deep_down5",
        "market_deep_down20",
        "market_breadth_delta",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
