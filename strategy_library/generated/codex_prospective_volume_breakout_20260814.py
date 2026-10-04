"""Neutral rule strategy scaffold generated for Codex authoring.

Registry version: 2.0
Selected capabilities: index_timing, time_series_rules

Implement the strategy hooks, then use draft backtests for framework feedback.
Complete promotion metadata only before formal validation. Framework execution,
allocation, costs, tradability, portfolio state, and NAV remain outside this module.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    build_index_time_ok,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
)
from strategies.api import build_board_time_ok as _build_board_time_ok

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "name": "codex_prospective_volume_breakout_20260814",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": False,
    "market_rank_specs": [],
    "market_aggregate_specs": [],
    "market_feature_passthrough_cols": [],
    "use_index_timing": True,
    "index_code": "399006.SZ",
    "index_timing_columns": ["trade_date", "close", "volume", "amount", "high", "low", "open"],
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}


STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}


STRATEGY_DESCRIPTION = {"summary": "Moderate price breakouts above prior highs with volume confirmation."}


STRATEGY_LIMITS = {}


def feature_engine(df: pd.DataFrame) -> pd.DataFrame:
    # <editable id="feature_engine">
    out = df.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    grouped = out.groupby("stock_code", sort=False)
    out["ret_1"] = grouped["close"].pct_change(1)
    out["ret_5"] = grouped["close"].pct_change(5)
    out["ret_20"] = grouped["close"].pct_change(20)
    out["ma_20"] = grouped["close"].transform(lambda values: values.rolling(20, min_periods=20).mean())
    out["ma_60"] = grouped["close"].transform(lambda values: values.rolling(60, min_periods=60).mean())
    out["ma_120"] = grouped["close"].transform(lambda values: values.rolling(120, min_periods=120).mean())
    out["prior_high_close_60"] = grouped["close"].transform(
        lambda values: values.shift(1).rolling(60, min_periods=60).max()
    )
    out["breakout_ratio"] = out["close"] / out["prior_high_close_60"] - 1.0
    out["volume_ma_20"] = grouped["volume"].transform(lambda values: values.shift(1).rolling(20, min_periods=20).mean())
    out["volume_ratio"] = out["volume"] / out["volume_ma_20"].replace(0.0, np.nan)
    out["breakout_event"] = (
        (out["breakout_ratio"] > 0.0) & (out["breakout_ratio"] <= 0.04) & (out["volume_ratio"] >= 1.2)
    )
    out["recent_breakout_5"] = out.groupby("stock_code", sort=False)["breakout_event"].transform(
        lambda values: values.shift(1).rolling(5, min_periods=1).max()
    )
    daily_return = grouped["close"].pct_change()
    out["volatility_20"] = daily_return.groupby(out["stock_code"], sort=False).transform(
        lambda values: values.rolling(20, min_periods=20).std()
    )
    return out
    # </editable>


def entry_exit_rules(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    # <editable id="entry_exit_rules">
    buy = (
        (df["recent_breakout_5"] > 0.0)
        & (df["breakout_ratio"] >= -0.03)
        & (df["breakout_ratio"] <= 0.01)
        & (df["ret_1"] > 0.00)
        & (df["ret_1"] <= 0.015)
        & (df["ret_20"] > 0.03)
        & (df["volume_ratio"] >= 0.50)
        & (df["volume_ratio"] <= 1.50)
        & (df["ma_20"] > df["ma_60"])
        & (df["ma_60"] > df["ma_120"])
        & (df["volatility_20"] < 0.06)
    )
    sell = (df["close"] < df["ma_20"] * 0.98) | (df["ret_5"] < -0.04) | (df["ret_5"] > 0.06)
    return buy.fillna(False).astype(bool), sell.fillna(False).astype(bool)
    # </editable>


def priority_score(df: pd.DataFrame) -> pd.Series:
    # <editable id="priority_score">
    score = (
        0.5 * df["ret_20"]
        - 0.1 * df["volume_ratio"].clip(upper=3.0)
        - 2.0 * df["breakout_ratio"].abs()
        - 0.5 * df["ret_1"].abs()
        - 0.3 * df["volatility_20"]
    )
    return score.replace([np.inf, -np.inf], np.nan).fillna(-1.0e12)
    # </editable>


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy_cond, sell_cond = entry_exit_rules(out)
    out["candidate_priority"] = pd.to_numeric(priority_score(out), errors="coerce")
    return buy_cond, sell_cond, out


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    return feature_engine(df)


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    # <editable id="index_timing">
    ordered = index_df.sort_values("trade_date", kind="mergesort")
    close = pd.to_numeric(ordered["close"], errors="coerce")
    ma_20 = close.rolling(20, min_periods=20).mean()
    ma_60 = close.rolling(60, min_periods=60).mean()
    ma_120 = close.rolling(120, min_periods=120).mean()
    ret_20 = close.pct_change(20)
    signal = (close > ma_120) & (ma_20 > ma_60) & (ret_20 > -0.02)
    return signal.reindex(index_df.index).fillna(False).astype(bool)
    # </editable>


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=board_df.index, dtype=bool)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        strategy_meta=STRATEGY_META, build_index_timing_signal=build_index_timing_signal, stock_code=stock_code
    )


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _build_board_time_ok(
        strategy_meta=STRATEGY_META, build_board_timing_signal=build_board_timing_signal, board_code=board_code
    )


class Strategy(BaseStrategy):
    USE_SHARED_FEATURE_PLAN = True
    USE_SHARED_FEATURE_PLAN = True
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
    graph_id="strategy_library.generated.codex_prospective_volume_breakout_20260814",
    input_names=("open", "high", "low", "close", "volume"),
    output_names=(
        "ret_1",
        "ret_5",
        "ret_20",
        "ma_20",
        "ma_60",
        "ma_120",
        "prior_high_close_60",
        "breakout_ratio",
        "volume_ma_20",
        "volume_ratio",
        "breakout_event",
        "recent_breakout_5",
        "volatility_20",
    ),
    output_dtypes={"breakout_event": "bool"},
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.generated.codex_prospective_volume_breakout_20260814",
    input_names=("open", "high", "low", "close", "volume"),
    output_names=(
        "ret_1",
        "ret_5",
        "ret_20",
        "ma_20",
        "ma_60",
        "ma_120",
        "prior_high_close_60",
        "breakout_ratio",
        "volume_ma_20",
        "volume_ratio",
        "breakout_event",
        "recent_breakout_5",
        "volatility_20",
    ),
    output_dtypes={"breakout_event": "bool"},
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
