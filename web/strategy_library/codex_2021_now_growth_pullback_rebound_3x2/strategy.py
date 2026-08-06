"""Market-repair dislocation strategy for moderate STAR/ChiNext leaders."""
from __future__ import annotations

import numpy as np
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import BaseStrategy
from strategies.api import compute_feature_batch, compute_signal_batch
from strategies.api import build_board_time_ok as _build_board_time_ok
from strategies.api import build_index_time_ok


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "name": "codex_2021_now_growth_pullback_rebound_3x2",
    "hypothesis": (
        "Moderate growth-board leaders can continue when market-wide opening gaps, "
        "intraday repair, close location, and lagged breadth identify a dislocation "
        "between recent stress and current demand."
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
        "test_period": ["2025-01-01", "2026-07-27"],
        "canonical_engine": "legacy",
        "evidence_role": "same-period strategy research",
    },
    "expected_market_regimes": [
        "deeply oversold tape with muted recent intraday repair",
        "broad opening repricing after stable participation",
        "market-wide strong-close thrust without limit chasing",
    ],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": True,
    "market_rank_specs": [],
    "market_aggregate_specs": [
        {"source_col": "mf_is_up", "output_col": "market_pos_ratio", "agg": "mean"},
        {
            "source_col": "mf_gap",
            "output_col": "market_median_gap",
            "agg": "median",
        },
        {
            "source_col": "mf_intraday_ret",
            "output_col": "market_median_intraday_ret",
            "agg": "median",
        },
        {
            "source_col": "mf_ret_20",
            "output_col": "market_median_ret_20",
            "agg": "median",
        },
        {
            "source_col": "mf_close_pos",
            "output_col": "market_median_close_pos",
            "agg": "median",
        },
    ],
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
    "style": "market_repair_dislocation",
    "holding_period": "three trading days",
}

STRATEGY_DESCRIPTION = {
    "entry": (
        "Selects 2%-11.9% moderate leaders only when market-wide opening, intraday, "
        "close-location, and lagged breadth states align; the 12%-18.5% impulse band "
        "is explicitly excluded."
    ),
    "exit": "Exits three trading days after the signal.",
    "ranking": "Ranks eligible stocks by same-day moderate leadership strength.",
}
STRATEGY_LIMITS: dict[str, int] = {}


def _safe_ratio(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    ratio = numerator / denominator.replace(0.0, np.nan)
    return ratio.replace([np.inf, -np.inf], np.nan)


def _add_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="coerce")
    out = out.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    for col in ("open", "high", "low", "close", "volume", "amount"):
        out[col] = pd.to_numeric(out[col], errors="coerce")

    close = out["close"]
    open_ = out["open"]
    high = out["high"]
    low = out["low"]
    volume = out["volume"]
    amount = out["amount"]
    prev_close = close.shift(1)
    out["ret_1"] = close / prev_close - 1.0
    for window in (5, 10, 20, 60, 120):
        out[f"ret_{window}"] = close.pct_change(window)
    out["ma5"] = close.rolling(5, min_periods=5).mean()
    out["ma10"] = close.rolling(10, min_periods=10).mean()
    out["ma20"] = close.rolling(20, min_periods=20).mean()
    out["amount_base_20"] = amount.shift(1).rolling(20, min_periods=20).mean()
    out["volume_base_20"] = volume.shift(1).rolling(20, min_periods=20).mean()
    out["volume_ratio"] = _safe_ratio(volume, out["volume_base_20"])
    out["ma5_10"] = _safe_ratio(out["ma5"], out["ma10"]) - 1.0
    candle_range = (high - low).replace(0.0, np.nan)
    out["gap_pct"] = _safe_ratio(open_, prev_close) - 1.0
    out["intraday_ret"] = _safe_ratio(close, open_) - 1.0
    out["close_pos"] = _safe_ratio(close - low, candle_range)
    out["candidate_priority"] = out["ret_1"].replace(
        [np.inf, -np.inf], np.nan
    ).fillna(-1.0e9)
    return out


def _market_series(out: pd.DataFrame, name: str) -> pd.Series:
    return pd.to_numeric(
        out.get(name, pd.Series(np.nan, index=out.index)),
        errors="coerce",
    )


def _regime_signal(out: pd.DataFrame) -> pd.Series:
    pos = _market_series(out, "market_pos_ratio")
    median_gap = _market_series(out, "market_median_gap")
    median_intraday = _market_series(out, "market_median_intraday_ret")
    median_20 = _market_series(out, "market_median_ret_20")
    median_close_pos = _market_series(out, "market_median_close_pos")

    intraday_ma10_prior = median_intraday.shift(1).rolling(10, min_periods=10).mean()
    pos_ma10_prior = pos.shift(1).rolling(10, min_periods=10).mean()
    ret20_ma10_prior = median_20.shift(1).rolling(10, min_periods=10).mean()

    deep_stress_repair = (
        (median_close_pos <= 0.914174)
        & (intraday_ma10_prior <= 0.005265)
        & (median_gap <= 0.008031)
        & (ret20_ma10_prior <= -0.119555)
    )
    opening_repricing = (
        (median_close_pos <= 0.914174)
        & (intraday_ma10_prior <= 0.005265)
        & (median_gap > 0.008031)
        & (pos_ma10_prior > 0.463505)
    )
    broad_strong_close = median_close_pos > 0.914174
    return (deep_stress_repair | opening_repricing | broad_strong_close).fillna(False)


def _compute_stock_signals(
    df: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = _add_features(df)
    moderate_leader = (
        out["ret_1"].between(0.020, 0.119)
        & out["ret_20"].between(-0.08, 1.00)
        & (out["close"] >= out["ma20"] * 0.95)
        & out["volume_ratio"].between(0.50, 6.00)
        & (out["amount_base_20"] >= 2500.0)
    )
    buy_cond = (_regime_signal(out) & moderate_leader).fillna(False)
    sell_cond = buy_cond.shift(3, fill_value=False).fillna(False)
    return buy_cond, sell_cond, out


def _compute_stock_features(df: pd.DataFrame) -> pd.DataFrame:
    out = _add_features(df)
    out["mf_is_up"] = (out["ret_1"] > 0.0).fillna(False).astype(float)
    out["mf_gap"] = out["gap_pct"]
    out["mf_intraday_ret"] = out["intraday_ret"]
    out["mf_ret_20"] = out["ret_20"]
    out["mf_close_pos"] = out["close_pos"]
    return out.loc[
        :,
        [
            "trade_date",
            "stock_code",
            "mf_is_up",
            "mf_gap",
            "mf_intraday_ret",
            "mf_ret_20",
            "mf_close_pos",
        ],
    ].copy()


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=index_df.index, dtype=bool)


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=board_df.index, dtype=bool)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(strategy_meta=STRATEGY_META, build_index_timing_signal=build_index_timing_signal, stock_code=stock_code)


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _build_board_time_ok(strategy_meta=STRATEGY_META, build_board_timing_signal=build_board_timing_signal, board_code=board_code)


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS
    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel,
            _compute_stock_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_stock_signals)
    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)
