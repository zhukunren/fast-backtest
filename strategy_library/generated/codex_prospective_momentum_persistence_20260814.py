"""Neutral rule strategy scaffold generated for Codex authoring.

Registry version: 2.0
Selected capabilities: time_series_rules

Implement the strategy hooks, then use draft backtests for framework feedback.
Complete promotion metadata only before formal validation. Framework execution,
allocation, costs, tradability, portfolio state, and NAV remain outside this module.
"""
from __future__ import annotations
from strategies.api import build_shared_panel_feature_graph

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    build_board_time_ok as _build_board_time_ok,
    build_index_time_ok,
    compute_feature_batch,
    compute_signal_batch,
)



STRATEGY_META = {'strategy_contract_version': '2.0',
 'execution_mode': 'panel',
 'name': 'codex_prospective_momentum_persistence_20260814',
 'required_fields': ['trade_date', 'stock_code', 'open', 'high', 'low', 'close', 'volume'],
 'sort_spec': ['-candidate_priority'],
 'portfolio_num_j': 3,
 'portfolio_num_i': 2,
 'use_market_features': False,
 'market_rank_specs': [],
 'market_aggregate_specs': [],
 'market_feature_passthrough_cols': [],
 'use_index_timing': True,
 'index_code': '399006.SZ',
 'index_timing_columns': ['trade_date', 'close', 'volume', 'amount', 'high', 'low', 'open'],
 'use_board_timing': False,
 'require_board_member': False,
 'board_index_codes': [],
 'risk_control': {'enable_nv': False, 'enable_dd': False}}





STRATEGY_SEMANTICS = {'strategy_type': 'rule', 'market': 'A_share', 'timeframe': 'daily'}


STRATEGY_DESCRIPTION = {
    "summary": "Medium-term momentum persistence with moving-average confirmation.",
}


STRATEGY_LIMITS = {}


def feature_engine(df: pd.DataFrame) -> pd.DataFrame:
    # <editable id="feature_engine">
    out = df.sort_values(
        ["stock_code", "trade_date"], kind="mergesort"
    ).reset_index(drop=True)
    grouped = out.groupby("stock_code", sort=False)
    out["ret_1"] = grouped["close"].pct_change(1)
    out["ret_5"] = grouped["close"].pct_change(5)
    out["ret_20"] = grouped["close"].pct_change(20)
    out["ret_60"] = grouped["close"].pct_change(60)
    out["ret_120"] = grouped["close"].pct_change(120)
    out["ma_20"] = grouped["close"].transform(
        lambda values: values.rolling(20, min_periods=20).mean()
    )
    out["ma_60"] = grouped["close"].transform(
        lambda values: values.rolling(60, min_periods=60).mean()
    )
    out["ma_120"] = grouped["close"].transform(
        lambda values: values.rolling(120, min_periods=120).mean()
    )
    out["high_close_60"] = grouped["close"].transform(
        lambda values: values.rolling(60, min_periods=60).max()
    )
    out["volume_ma_20"] = grouped["volume"].transform(
        lambda values: values.rolling(20, min_periods=20).mean()
    )
    daily_return = grouped["close"].pct_change()
    out["volatility_20"] = daily_return.groupby(
        out["stock_code"], sort=False
    ).transform(lambda values: values.rolling(20, min_periods=20).std())
    return out
    # </editable>


def entry_exit_rules(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    # <editable id="entry_exit_rules">
    liquid = df["volume"] >= df["volume_ma_20"] * 0.7
    buy = (
        (df["ret_120"] > 0.10)
        & (df["ret_60"] > 0.03)
        & (df["ret_5"] >= -0.08)
        & (df["ret_5"] <= -0.03)
        & (df["ret_1"] > 0.00)
        & (df["close"] > df["ma_60"] * 0.95)
        & (df["ma_60"] > df["ma_120"])
        & (df["volatility_20"] < 0.06)
        & liquid
    )
    sell = (
        (df["ret_5"] > 0.03)
        | (df["ret_1"] < -0.05)
        | (df["close"] < df["ma_60"] * 0.90)
        | (df["ret_20"] < -0.10)
    )
    return buy.fillna(False).astype(bool), sell.fillna(False).astype(bool)
    # </editable>


def priority_score(df: pd.DataFrame) -> pd.Series:
    # <editable id="priority_score">
    score = (
        0.7 * df["ret_120"]
        + 0.3 * df["ret_60"]
        - 0.5 * (df["ret_5"] + 0.06).abs()
        - 0.5 * df["volatility_20"]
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
    ordered = index_df.sort_values("trade_date", kind="mergesort")
    close = pd.to_numeric(ordered["close"], errors="coerce")
    ma_20 = close.rolling(20, min_periods=20).mean()
    ma_60 = close.rolling(60, min_periods=60).mean()
    ma_120 = close.rolling(120, min_periods=120).mean()
    ret_20 = close.pct_change(20)
    ret_60 = close.pct_change(60)
    signal = (
        (close > ma_120)
        & (ma_20 > ma_60)
        & (ret_20 > -0.02)
        & (ret_60 > 0.00)
    )
    return signal.reindex(index_df.index).fillna(False).astype(bool)


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=board_df.index, dtype=bool)





def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        strategy_meta=STRATEGY_META,
        build_index_timing_signal=build_index_timing_signal,
        stock_code=stock_code,
    )


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _build_board_time_ok(
        strategy_meta=STRATEGY_META,
        build_board_timing_signal=build_board_timing_signal,
        board_code=board_code,
    )


class Strategy(BaseStrategy):
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel,
            _compute_panel_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)

    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.generated.codex_prospective_momentum_persistence_20260814",
    input_names=("open", "high", "low", "close", "volume"),
    output_names=("ret_1", "ret_5", "ret_20", "ret_60", "ret_120", "ma_20", "ma_60", "ma_120", "high_close_60", "volume_ma_20", "volatility_20"),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
