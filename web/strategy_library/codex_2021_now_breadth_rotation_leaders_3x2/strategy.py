"""Independent cross-sectional breadth rotation strategy.

The signal is built from raw daily bars only.  It looks for a market breadth
state, then ranks moderate leaders by relative return and path efficiency.
"""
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


_ROW = "__breadth_source_row__"


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "codex_2021_now_breadth_rotation_leaders_3x2",
    "hypothesis": (
        "Cross-sectional leadership rotates into moderate-return growth-board names "
        "when breadth, gap, and participation states confirm a fresh demand wave."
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
    "independence": {
        "signal_family": "cross_sectional_breadth_rotation",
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
    "style": "cross_sectional_breadth_rotation",
    "holding_period": "two trading days",
}

STRATEGY_DESCRIPTION = {
    "entry": (
        "Enters moderate-return leaders only on one of four breadth and participation "
        "states computed from the contemporaneous cross-section."
    ),
    "exit": "Exits two trading days after the rotation signal.",
    "ranking": "Ranks 20-day and 5-day relative returns, path efficiency, and close location.",
}
STRATEGY_LIMITS: dict[str, int] = {}

from web.strategy_features.profiles import (
    make_breadth_rotation_feature_graph,
)

FEATURE_GRAPH = make_breadth_rotation_feature_graph(
    kernel_id="codex_2021_now_breadth_rotation_native_features",
)

PLAN_OUTPUT_BOUNDARIES = {
    "feature": (
        "ret_1",
        "ret_20",
        "ret_5",
        "close_pos",
        "amount_base20",
        "volume_ratio",
        "ret_20_rank",
        "ret_5_rank",
        "efficiency_rank",
        "close_pos_rank",
        "volume_ratio_rank",
        "market_volume",
        "market_limit5",
        "market_deep_down20",
        "market_gap20",
        "market_deep_down5",
        "market_breadth_delta",
        "market_limit20",
        "market_close",
        "market_volume20",
        "market_breadth",
    ),
}


def _prior_mean(frame: pd.DataFrame, field: str, window: int) -> pd.Series:
    """Mean of the preceding observations for each security."""
    shifted = frame.groupby("stock_code", sort=False)[field].shift(1)
    return (
        shifted.groupby(frame["stock_code"], sort=False)
        .rolling(window, min_periods=window)
        .mean()
        .reset_index(level=0, drop=True)
    )


def _market_state(frame: pd.DataFrame) -> pd.DataFrame:
    """Build daily breadth state using only bars observed on or before that day."""
    daily = frame.groupby("trade_date", sort=True).agg(
        market_return=("ret_1", "median"),
        market_breadth=("ret_1", lambda values: float((values > 0.0).mean())),
        market_gap=("gap", "median"),
        market_close=("close_pos", "median"),
        market_volume=("volume_ratio", "median"),
        market_limit=("ret_1", lambda values: float((values > 0.095).mean())),
        market_deep_down=("ret_1", lambda values: float((values < -0.07).mean())),
    )
    for field in (
        "market_return",
        "market_breadth",
        "market_gap",
        "market_close",
        "market_volume",
        "market_limit",
        "market_deep_down",
    ):
        for window in (3, 5, 10, 20):
            daily[f"{field}{window}"] = (
                daily[field].shift(1).rolling(window, min_periods=window).mean()
            )
    daily["market_breadth_delta"] = daily["market_breadth"] - daily["market_breadth20"]
    daily["market_gap_delta"] = daily["market_gap"] - daily["market_gap20"]
    daily["market_volume_delta"] = daily["market_volume"] - daily["market_volume20"]
    return daily.reset_index()


def _breadth_features(panel: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(panel, pd.DataFrame):
        raise TypeError("panel must be a pandas DataFrame")
    source = normalize_columns(panel.copy())
    source = parse_trade_date(source)
    validate_required_columns(source)
    if _ROW in source.columns:
        raise ValueError(f"reserved panel column: {_ROW}")
    source[_ROW] = np.arange(len(source), dtype="int64")
    out = source.sort_values(
        ["stock_code", "trade_date", _ROW], kind="mergesort"
    ).reset_index(drop=True)
    grouped = out.groupby("stock_code", sort=False)
    previous_close = grouped["close"].shift(1)
    out["ret_1"] = out["close"] / previous_close - 1.0
    out["ret_5"] = out["close"] / grouped["close"].shift(5) - 1.0
    out["ret_20"] = out["close"] / grouped["close"].shift(20) - 1.0
    out["ret_60"] = out["close"] / grouped["close"].shift(60) - 1.0
    out["gap"] = out["open"] / previous_close - 1.0
    candle_range = (out["high"] - out["low"]).replace(0.0, np.nan)
    out["close_pos"] = (out["close"] - out["low"]) / candle_range
    out["volume_base20"] = _prior_mean(out, "volume", 20)
    out["amount_base20"] = _prior_mean(out, "amount", 20)
    out["volume_ratio"] = out["volume"] / out["volume_base20"]
    prior_abs = out["ret_1"].abs().groupby(out["stock_code"], sort=False).shift(1)
    out["path20"] = (
        prior_abs.groupby(out["stock_code"], sort=False)
        .rolling(20, min_periods=20)
        .sum()
        .reset_index(level=0, drop=True)
    )
    out["efficiency20"] = out["ret_20"].abs() / out["path20"]

    # Percentile ranks are computed within each date, so the score compares
    # contemporaneous leaders rather than absolute-price names.
    for field, destination in (
        ("ret_20", "ret_20_rank"),
        ("ret_5", "ret_5_rank"),
        ("efficiency20", "efficiency_rank"),
        ("close_pos", "close_pos_rank"),
        ("volume_ratio", "volume_ratio_rank"),
    ):
        out[destination] = out.groupby("trade_date", sort=False)[field].rank(
            pct=True, method="average"
        )

    market = _market_state(out)
    out = out.merge(market, on="trade_date", how="left", sort=False, validate="many_to_one")
    # Keep the feature frame compact.  The panel can contain several million
    # rows, so carrying every intermediate rolling column into the runtime
    # would need multiple gigabytes during pandas' alignment copies.
    keep = [
        *source.columns.drop(_ROW).tolist(),
        "ret_1",
        "ret_20",
        "ret_5",
        "close_pos",
        "amount_base20",
        "volume_ratio",
        "ret_20_rank",
        "ret_5_rank",
        "efficiency_rank",
        "close_pos_rank",
        "volume_ratio_rank",
        "market_volume",
        "market_limit5",
        "market_deep_down20",
        "market_gap20",
        "market_deep_down5",
        "market_breadth_delta",
        "market_limit20",
        "market_close",
        "market_volume20",
        "market_breadth",
    ]
    keep = list(dict.fromkeys(name for name in keep if name in out.columns))
    compact = out.loc[:, [*keep, _ROW]]
    order = np.argsort(compact[_ROW].to_numpy(), kind="stable")
    return compact.iloc[order].drop(columns=[_ROW]).reset_index(drop=True)


def _breadth_signals(
    panel: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    source = panel.copy()
    source[_ROW] = np.arange(len(source), dtype="int64")
    out = source.sort_values(
        ["stock_code", "trade_date", _ROW], kind="mergesort"
    ).reset_index(drop=True)
    # Four distinct breadth states.  All thresholds were selected from raw
    # cross-sectional measurements; no other strategy module is consulted.
    state_one = (
        (out["market_volume"] > 1.24952)
        & (out["market_limit5"] <= 0.0252802)
        & (out["market_deep_down20"] <= 0.00825031)
    )
    state_two = (
        (out["market_volume"] <= 1.24952)
        & (out["market_gap20"] > 0.000952717)
        & (out["market_deep_down5"] > 0.016971)
    )
    state_three = (
        (out["market_volume"] <= 1.24952)
        & (out["market_gap20"] <= 0.000952717)
        & (out["market_breadth_delta"] <= 0.183222)
        & (out["market_limit20"] > 0.00839104)
        & (out["market_close"] <= 0.193091)
        & (out["market_volume20"] > 0.875281)
        & (out["market_limit20"] <= 0.0132977)
    )
    state_four = (
        (out["market_volume"] <= 1.24952)
        & (out["market_gap20"] <= 0.000952717)
        & (out["market_breadth_delta"] > 0.183222)
        & (out["market_breadth"] <= 0.66665)
    )
    market_gate = (state_one | state_two | state_three | state_four).fillna(False)
    moderate_leader = (
        out["ret_1"].between(-0.015, 0.085)
        & out["ret_20"].between(-0.10, 0.80)
        & out["close_pos"].gt(0.45)
        & out["volume_ratio"].between(0.40, 2.50)
        & out["amount_base20"].ge(2500.0)
        & out["ret_20_rank"].ge(0.55)
        & out["ret_5_rank"].ge(0.45)
    ).fillna(False)
    buy = (market_gate & moderate_leader).fillna(False)
    out["candidate_priority"] = (
        1.30 * out["ret_20_rank"]
        + 0.80 * out["ret_5_rank"]
        + 0.50 * out["efficiency_rank"]
        + 0.35 * out["close_pos_rank"]
        - 0.20 * out["volume_ratio_rank"]
    ).replace([np.inf, -np.inf], np.nan).fillna(-1.0e9)
    sell = buy.groupby(out["stock_code"], sort=False).shift(2, fill_value=False).fillna(False)
    order = np.argsort(out[_ROW].to_numpy(), kind="stable")
    restored = (
        out.sort_values(_ROW, kind="mergesort")
        .drop(columns=[_ROW])
        .reset_index(drop=True)
    )
    return (
        pd.Series(buy.to_numpy(dtype=bool, copy=False)[order]),
        pd.Series(sell.to_numpy(dtype=bool, copy=False)[order]),
        restored,
    )


def compute_breadth_features(panel: pd.DataFrame) -> pd.DataFrame:
    return _breadth_features(panel)


def _always_index_ok(index_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=index_df.index, dtype=bool)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        strategy_meta=STRATEGY_META,
        build_index_timing_signal=_always_index_ok,
        stock_code=stock_code,
    )


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _build_board_time_ok(
        strategy_meta=STRATEGY_META,
        build_board_timing_signal=_always_index_ok,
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
        return compute_feature_batch(
            panel,
            compute_breadth_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _breadth_signals)

    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)
