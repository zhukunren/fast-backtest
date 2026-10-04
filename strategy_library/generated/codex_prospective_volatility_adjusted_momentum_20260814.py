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
    "name": "codex_prospective_volatility_adjusted_momentum_20260814",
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


STRATEGY_DESCRIPTION = {"summary": "Positive medium-term momentum scaled by recent realized volatility."}


STRATEGY_LIMITS = {}


def feature_engine(df: pd.DataFrame) -> pd.DataFrame:
    # <editable id="feature_engine">
    out = df.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    grouped = out.groupby("stock_code", sort=False)
    for window in (1, 5, 20, 60, 120):
        out[f"ret_{window}"] = grouped["close"].pct_change(window)
    for window in (20, 60, 120):
        out[f"ma_{window}"] = grouped["close"].transform(
            lambda values, window=window: values.rolling(window, min_periods=window).mean()
        )
    daily_return = grouped["close"].pct_change()
    for window in (20, 60, 120):
        out[f"volatility_{window}"] = daily_return.groupby(out["stock_code"], sort=False).transform(
            lambda values, window=window: values.rolling(window, min_periods=window).std()
        )
    out["risk_adjusted_momentum_20"] = out["ret_20"] / (out["volatility_20"] * np.sqrt(20.0)).replace(0.0, np.nan)
    out["risk_adjusted_momentum_60"] = out["ret_60"] / (out["volatility_60"] * np.sqrt(60.0)).replace(0.0, np.nan)
    out["risk_adjusted_momentum_120"] = out["ret_120"] / (out["volatility_120"] * np.sqrt(120.0)).replace(0.0, np.nan)
    out["risk_adjusted_momentum_60_recent"] = out["ret_60"] / (out["volatility_20"] * np.sqrt(60.0)).replace(
        0.0, np.nan
    )
    out["volatility_ratio"] = out["volatility_20"] / out["volatility_60"].replace(0.0, np.nan)
    out["prior_high_60"] = grouped["close"].transform(lambda values: values.shift(1).rolling(60, min_periods=60).max())
    out["drawdown_from_high_60"] = out["close"] / out["prior_high_60"] - 1.0
    out["volume_ma_20"] = grouped["volume"].transform(lambda values: values.shift(1).rolling(20, min_periods=20).mean())
    out["volume_ratio"] = out["volume"] / out["volume_ma_20"].replace(0.0, np.nan)
    return out
    # </editable>


def entry_exit_rules(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    # <editable id="entry_exit_rules">
    buy = (
        (df["ret_120"] > 0.05)
        & (df["ret_60"] > 0.02)
        & (df["ret_20"] > 0.0)
        & (df["ret_5"] >= -0.04)
        & (df["ret_5"] <= 0.015)
        & (df["ret_1"] > 0.0)
        & (df["ret_1"] <= 0.02)
        & (df["close"] > df["ma_20"])
        & (df["ma_20"] > df["ma_60"])
        & (df["ma_60"] > df["ma_120"])
        & (df["risk_adjusted_momentum_60_recent"] > 0.10)
        & (df["volatility_20"] >= 0.005)
        & (df["volatility_20"] < 0.045)
        & (df["volume_ratio"] >= 0.50)
    )
    sell = (df["close"] < df["ma_20"] * 0.97) | (df["ret_20"] < -0.04) | (df["ret_5"] > 0.05)
    return buy.fillna(False).astype(bool), sell.fillna(False).astype(bool)
    # </editable>


def priority_score(df: pd.DataFrame) -> pd.Series:
    # <editable id="priority_score">
    score = df["risk_adjusted_momentum_60_recent"] + 0.15 * df["risk_adjusted_momentum_120"] - 2.0 * df["ret_5"].abs()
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
    out = index_df.sort_values("trade_date", kind="mergesort")
    close = pd.to_numeric(out["close"], errors="coerce")
    ma_20 = close.rolling(20, min_periods=20).mean()
    ma_60 = close.rolling(60, min_periods=60).mean()
    ret_20 = close.pct_change(20)
    ma_120 = close.rolling(120, min_periods=120).mean()
    signal = (close > ma_120) & (ma_20 > ma_60) & (ret_20 > -0.03)
    return signal.reindex(index_df.index).fillna(False).astype(bool)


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
    graph_id="strategy_library.generated.codex_prospective_volatility_adjusted_momentum_20260814",
    input_names=("open", "high", "low", "close", "volume"),
    output_names=(
        "ret_1",
        "ret_5",
        "ret_20",
        "ret_60",
        "ret_120",
        "ma_20",
        "ma_60",
        "ma_120",
        "volatility_20",
        "volatility_60",
        "volatility_120",
        "risk_adjusted_momentum_20",
        "risk_adjusted_momentum_60",
        "risk_adjusted_momentum_120",
        "risk_adjusted_momentum_60_recent",
        "volatility_ratio",
        "prior_high_60",
        "drawdown_from_high_60",
        "volume_ma_20",
        "volume_ratio",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.generated.codex_prospective_volatility_adjusted_momentum_20260814",
    input_names=("open", "high", "low", "close", "volume"),
    output_names=(
        "ret_1",
        "ret_5",
        "ret_20",
        "ret_60",
        "ret_120",
        "ma_20",
        "ma_60",
        "ma_120",
        "volatility_20",
        "volatility_60",
        "volatility_120",
        "risk_adjusted_momentum_20",
        "risk_adjusted_momentum_60",
        "risk_adjusted_momentum_120",
        "risk_adjusted_momentum_60_recent",
        "volatility_ratio",
        "prior_high_60",
        "drawdown_from_high_60",
        "volume_ma_20",
        "volume_ratio",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
