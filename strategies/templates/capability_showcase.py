"""REFERENCE_ONLY: complete V1 panel strategy capability showcase.

This module is an executable reference for agents that need to combine several
standard V1 capabilities in one strategy. It is deliberately more complete
than the neutral iterative template and is not a default hypothesis to copy.

The enabled path demonstrates stock-local features, optional input columns,
market ranks, market aggregates, passthrough columns, declared cross-sectional
transforms, typed parameters, TopN priority, and the timing hook contract. This
is a normal TopN reference: PIT inputs and position policies remain unavailable
here. Dynamic target weights are documented separately because they use the
dedicated target_weight execution path rather than this signal path.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    PANEL_SORTED_ATTR,
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    apply_guardrails,
    build_index_time_ok,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
    resolve_declared_parameters,
)
from strategies.api import build_board_time_ok as _build_board_time_ok

# This is a complete, runnable metadata contract. The timing switches remain
# off so the local panel fixture does not need an external index provider; the
# hooks below are ready to enable when the corresponding inputs are configured.
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "capability_showcase_reference",
    "hypothesis": (
        "Causal trend, liquidity, volatility, and market breadth features can rank a diversified daily TopN basket."
    ),
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount", "pct_chg"],
    "price_columns": ["amount", "pct_chg"],
    "universe_assumption": {
        "source": "runtime",
        "locked": False,
        "notes": "The runner supplies the actual A-share universe and excludes symbols according to runtime policy.",
    },
    "validation": {"train_period": ["2020-01-01", "2023-12-31"], "test_period": ["2024-01-01", "2025-12-31"]},
    "expected_market_regimes": ["trend", "risk_on", "range_bound"],
    "sort_spec": ["-showcase_score", "+momentum_rank", "+liquidity_rank", "-mf_volume_ratio"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": True,
    "market_rank_specs": [
        {
            "feature_col": "mf_momentum",
            "rank_col": "momentum_rank",
            "pct_col": "momentum_pct_rank",
            "count_col": "momentum_rank_count",
            "ascending": False,
        },
        {
            "feature_col": "mf_liquidity",
            "rank_col": "liquidity_rank",
            "pct_col": "liquidity_pct_rank",
            "count_col": "liquidity_rank_count",
            "ascending": False,
        },
        {
            "feature_col": "mf_low_volatility",
            "rank_col": "low_volatility_rank",
            "pct_col": "low_volatility_pct_rank",
            "count_col": "low_volatility_rank_count",
            "ascending": True,
        },
    ],
    "market_aggregate_specs": [
        {"source_col": "mf_is_up", "output_col": "market_up_ratio", "agg": "mean"},
        {"source_col": "mf_breakout", "output_col": "market_breakout_count", "agg": "sum"},
    ],
    "market_feature_passthrough_cols": ["mf_volume_ratio", "mf_return_5"],
    "cross_section_transform_specs": [
        {"source_col": "mf_momentum", "output_col": "cs_momentum_pct", "method": "pct_rank", "ascending": False},
        {
            "source_col": "mf_liquidity",
            "output_col": "cs_liquidity_z",
            "method": "winsorized_zscore",
            "lower_quantile": 0.05,
            "upper_quantile": 0.95,
        },
        {
            "source_col": "mf_momentum",
            "output_col": "cs_momentum_neutral",
            "method": "neutralize",
            "exposure_cols": ["mf_low_volatility"],
        },
    ],
    "strategy_parameter_specs": {
        "momentum_lookback": {
            "type": "int",
            "default": 20,
            "min": 5,
            "max": 120,
            "description": "Stock-local momentum lookback in trading days.",
        },
        "fast_window": {
            "type": "int",
            "default": 20,
            "min": 5,
            "max": 100,
            "description": "Fast trend window in trading days.",
        },
        "slow_window": {
            "type": "int",
            "default": 60,
            "min": 20,
            "max": 250,
            "description": "Slow trend window in trading days.",
        },
        "entry_rank_cutoff": {
            "type": "float",
            "default": 0.35,
            "min": 0.05,
            "max": 0.80,
            "description": "Maximum cross-sectional percentile for rank-qualified entries.",
        },
        "market_breadth_floor": {
            "type": "float",
            "default": 0.50,
            "min": 0.20,
            "max": 0.90,
            "description": "Minimum daily fraction of stocks with positive return.",
        },
        "min_breakout_count": {
            "type": "int",
            "default": 1,
            "min": 0,
            "max": 100000,
            "description": "Minimum same-date breakout count for a market regime gate.",
        },
        "signal_mode": {
            "type": "choice",
            "default": "balanced",
            "choices": ["balanced", "aggressive"],
            "description": "Business-level entry strictness choice.",
        },
    },
    "runtime_parameters": {},
    "index_code": "399006.SZ",
    "index_timing_columns": ["trade_date", "close", "volume", "high", "low", "open"],
    "use_index_timing": False,
    "board_index_codes": [],
    "board_timing_columns": ["trade_date", "close", "volume", "open", "high", "low"],
    "use_board_timing": False,
    "require_board_member": False,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

PARAMETERS = resolve_declared_parameters(STRATEGY_META)

STRATEGY_SEMANTICS = {
    "strategy_type": "multi_signal_panel",
    "holding_period": "medium",
    "market": "A_share",
    "timeframe": "daily",
    "primary_signals": ["trend", "momentum", "liquidity", "volatility", "market_breadth"],
    "risk_profile": "balanced",
}

STRATEGY_DESCRIPTION = {
    "entry": (
        "Buy candidates require stock-local trend and momentum, positive liquidity, three declared market ranks, "
        "market breadth, and the selected typed-parameter mode."
    ),
    "exit": "Exit intent is produced by trend failure, negative medium-term momentum, or excessive volatility.",
    "ranking": (
        "showcase_score is a finite same-day TopN priority; momentum_rank, liquidity_rank, and mf_volume_ratio "
        "are deterministic tie-breakers, not target weights."
    ),
    "market_features": (
        "The feature hook produces stock-local mf_* sources. The framework then injects three ranks, two date "
        "aggregates, two passthrough columns, and three declared cross-sectional transform outputs."
    ),
    "timing": (
        "Index and board timing hooks are implemented but disabled in this self-contained reference; enabling either "
        "requires the corresponding explicit metadata and runtime data provider."
    ),
    "risk": (
        "Tradability, T+1, price limits, holdings, cash, costs, TopN allocation, risk scaling, and NAV belong to "
        "the engine; this strategy does not maintain portfolio state."
    ),
    "data_assumptions": (
        "Signals are formed after the t-day close. amount is CNY_thousand and pct_chg is a percentage point; both "
        "are declared inputs and no future values are read."
    ),
}

# Research notes are intentionally empty: Codex strategy production has no
# indicator-count, code-size, or cyclomatic-complexity ceiling.
STRATEGY_LIMITS: dict[str, int] = {}


def _rolling_mean(frame: pd.DataFrame, column: str, window: int) -> pd.Series:
    return frame.groupby("stock_code", sort=False)[column].transform(
        lambda values: values.rolling(window, min_periods=window).mean()
    )


def _rolling_std(frame: pd.DataFrame, column: str, window: int) -> pd.Series:
    return frame.groupby("stock_code", sort=False)[column].transform(
        lambda values: values.rolling(window, min_periods=window).std(ddof=0)
    )


def feature_engine(df: pd.DataFrame) -> pd.DataFrame:
    """Build all stock-local features before any full-panel market stage."""
    # Production inputs are already sealed in stock/date order. Only standalone
    # callers need sorting; never repeat a wide-panel sort in the runtime path.
    out = df.copy(deep=False)
    if not df.attrs.get(PANEL_SORTED_ATTR, False):
        out = out.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    grouped = out.groupby("stock_code", sort=False)
    momentum_window = int(PARAMETERS["momentum_lookback"])
    fast_window = int(PARAMETERS["fast_window"])
    slow_window = int(PARAMETERS["slow_window"])

    out["ret_1"] = grouped["close"].pct_change(1)
    out["ret_5"] = grouped["close"].pct_change(5)
    out["ret_momentum"] = grouped["close"].pct_change(momentum_window)
    out["reported_return_1"] = pd.to_numeric(out["pct_chg"], errors="coerce") / 100.0
    out["ma_fast"] = _rolling_mean(out, "close", fast_window)
    out["ma_slow"] = _rolling_mean(out, "close", slow_window)
    out["volatility_20"] = _rolling_std(out, "ret_1", 20)
    out["volume_ma20"] = _rolling_mean(out, "volume", 20)
    out["volume_ratio"] = (pd.to_numeric(out["volume"], errors="coerce") / out["volume_ma20"]).replace(
        [np.inf, -np.inf], np.nan
    )
    out["amount_ma20"] = _rolling_mean(out, "amount", 20)
    out["amount_ratio"] = (pd.to_numeric(out["amount"], errors="coerce") / out["amount_ma20"]).replace(
        [np.inf, -np.inf], np.nan
    )
    out["prior_high_20"] = out.groupby("stock_code", sort=False)["high"].transform(
        lambda values: values.shift(1).rolling(20, min_periods=20).max()
    )
    out["trend_gap"] = (out["ma_fast"] / out["ma_slow"] - 1.0).replace([np.inf, -np.inf], np.nan)
    return out


def market_feature_sources(df: pd.DataFrame) -> pd.DataFrame:
    """Produce only stock-local sources consumed by the framework market stage."""
    out = df.copy(deep=False)
    out["mf_momentum"] = (0.70 * out["ret_momentum"] + 0.30 * out["ret_5"]).replace([np.inf, -np.inf], np.nan)
    out["mf_liquidity"] = (0.60 * out["volume_ratio"] + 0.40 * out["amount_ratio"]).replace([np.inf, -np.inf], np.nan)
    out["mf_low_volatility"] = out["volatility_20"].replace([np.inf, -np.inf], np.nan)
    out["mf_is_up"] = out["ret_1"].gt(0.0).where(out["ret_1"].notna(), False).astype(float)
    out["mf_breakout"] = (out["close"] > out["prior_high_20"]).fillna(False).astype(float)
    out["mf_volume_ratio"] = out["volume_ratio"].fillna(0.0).clip(lower=0.0).astype(float)
    out["mf_return_5"] = out["ret_5"].replace([np.inf, -np.inf], np.nan)
    return out


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    """Run the formula once; declared market sources remain aligned panel columns."""
    out = market_feature_sources(feature_engine(df))
    # Project keys and declared features without retaining duplicate OHLCV blocks.
    return pd.DataFrame(
        {name: out[name] for name in out if name in ("stock_code", "trade_date") or name not in df},
        index=out.index,
        copy=False,
    )


def _required_signal_columns() -> tuple[str, ...]:
    return (
        "ma_fast",
        "ma_slow",
        "trend_gap",
        "ret_momentum",
        "volatility_20",
        "amount_ratio",
        "reported_return_1",
        "momentum_rank",
        "momentum_pct_rank",
        "liquidity_rank",
        "liquidity_pct_rank",
        "low_volatility_rank",
        "low_volatility_pct_rank",
        "market_up_ratio",
        "market_breakout_count",
        "mf_volume_ratio",
        "mf_return_5",
        "cs_momentum_pct",
        "cs_liquidity_z",
        "cs_momentum_neutral",
    )


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """Combine injected framework columns into raw intent and TopN priority."""
    # Signals consume materialized features and preserve the input index/order.
    out = df.copy(deep=False)
    missing = sorted(set(_required_signal_columns()) - set(out.columns), key=str.casefold)
    if missing:
        raise ValueError(f"capability showcase signal stage is missing columns: {missing}")

    mode = str(PARAMETERS["signal_mode"])
    rank_cutoff = float(PARAMETERS["entry_rank_cutoff"])
    breadth_floor = float(PARAMETERS["market_breadth_floor"])
    breakout_floor = int(PARAMETERS["min_breakout_count"])
    if mode == "aggressive":
        rank_cutoff = min(0.80, rank_cutoff + 0.15)
        breadth_floor = max(0.20, breadth_floor - 0.10)
        breakout_floor = max(0, breakout_floor - 1)

    momentum_pct = pd.to_numeric(out["momentum_pct_rank"], errors="coerce")
    liquidity_pct = pd.to_numeric(out["liquidity_pct_rank"], errors="coerce")
    low_vol_pct = pd.to_numeric(out["low_volatility_pct_rank"], errors="coerce")
    market_up_ratio = pd.to_numeric(out["market_up_ratio"], errors="coerce")
    breakout_count = pd.to_numeric(out["market_breakout_count"], errors="coerce")

    history_ok = out["ma_slow"].notna() & out["ret_momentum"].notna()
    trend_ok = (out["trend_gap"] > 0.0) & (out["close"] > out["ma_fast"])
    liquidity_ok = pd.to_numeric(out["amount_ratio"], errors="coerce") > 0.80
    volatility_ok = pd.to_numeric(out["volatility_20"], errors="coerce") < 0.12
    rank_ok = (
        (momentum_pct <= rank_cutoff) & (liquidity_pct <= rank_cutoff) & (low_vol_pct <= min(0.60, rank_cutoff + 0.20))
    )
    breadth_ok = (market_up_ratio >= breadth_floor) & (breakout_count >= breakout_floor)
    reported_return_ok = out["reported_return_1"].notna() & (out["reported_return_1"] > -0.08)
    buy_cond = (
        history_ok & trend_ok & liquidity_ok & volatility_ok & rank_ok & breadth_ok & reported_return_ok
    ).fillna(False)
    sell_cond = (
        (out["trend_gap"] < -0.01)
        | (out["ret_momentum"] < -0.08)
        | (pd.to_numeric(out["volatility_20"], errors="coerce") > 0.18)
    ).fillna(False)

    score = (
        0.40 * (1.0 - momentum_pct)
        + 0.20 * (1.0 - liquidity_pct)
        + 0.15 * (1.0 - low_vol_pct)
        + 0.10 * pd.to_numeric(out["cs_liquidity_z"], errors="coerce").fillna(0.0)
        + 0.10 * pd.to_numeric(out["cs_momentum_neutral"], errors="coerce").fillna(0.0)
        + 0.05 * pd.to_numeric(out["mf_volume_ratio"], errors="coerce").clip(0.0, 3.0)
    )
    out["showcase_score"] = score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    out.loc[~buy_cond, "showcase_score"] = -1e9
    return apply_guardrails(out, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    """Return a causal index trend signal aligned to the timing input."""
    close = pd.to_numeric(index_df["close"], errors="coerce")
    fast = close.rolling(int(PARAMETERS["fast_window"]), min_periods=int(PARAMETERS["fast_window"])).mean()
    slow = close.rolling(int(PARAMETERS["slow_window"]), min_periods=int(PARAMETERS["slow_window"])).mean()
    return (fast >= slow).fillna(False).astype(bool)


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    """Return a causal board trend signal aligned to the timing input."""
    close = pd.to_numeric(board_df["close"], errors="coerce")
    fast_window = max(5, int(PARAMETERS["fast_window"]) // 2)
    slow_window = int(PARAMETERS["fast_window"])
    fast = close.rolling(fast_window, min_periods=fast_window).mean()
    slow = close.rolling(slow_window, min_periods=slow_window).mean()
    return (fast >= slow).fillna(False).astype(bool)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        strategy_meta=STRATEGY_META, build_index_timing_signal=build_index_timing_signal, stock_code=stock_code
    )


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _build_board_time_ok(
        strategy_meta=STRATEGY_META, build_board_timing_signal=build_board_timing_signal, board_code=board_code
    )


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)

    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="capability_showcase_reference",
    input_names=("open", "high", "low", "close", "volume", "amount", "pct_chg"),
    output_names=(
        "ret_1",
        "ret_5",
        "ret_momentum",
        "reported_return_1",
        "ma_fast",
        "ma_slow",
        "volatility_20",
        "volume_ma20",
        "volume_ratio",
        "amount_ma20",
        "amount_ratio",
        "prior_high_20",
        "trend_gap",
        "mf_momentum",
        "mf_liquidity",
        "mf_low_volatility",
        "mf_is_up",
        "mf_breakout",
        "mf_volume_ratio",
        "mf_return_5",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH

# Passthrough columns are produced by the feature graph and keep that owner;
# only newly injected ranks, aggregates and transforms belong to market.
Strategy.PLAN_OUTPUT_BOUNDARIES = {
    "feature": tuple(node.output.name for node in FEATURE_GRAPH.nodes),
    "market": tuple(
        [item[key] for item in STRATEGY_META["market_rank_specs"] for key in ("rank_col", "pct_col", "count_col")]
        + [item["output_col"] for item in STRATEGY_META["market_aggregate_specs"]]
        + [item["output_col"] for item in STRATEGY_META["cross_section_transform_specs"]]
    ),
    "raw_signal": ("buy_signal_raw", "sell_signal_raw"),
    "selection": ("selected_rows",),
}
