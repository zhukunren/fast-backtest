"""Short-term oversold repair under contemporaneous eligible-universe breadth."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    compute_feature_batch,
    compute_signal_batch,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "ab_current_02_rsi_repair_3x2_20261116",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "cross_section_specs": [
        {
            "method": "mean",
            "source_col": "above_medium",
            "output_col": "market_breadth",
            "sample": {"population": "eligible", "missing": "drop", "finite_only": True},
        },
        {
            "method": "median",
            "source_col": "ret_5",
            "output_col": "market_return",
            "sample": {"population": "eligible", "missing": "drop", "finite_only": True},
        },
    ],
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "Brief oversold dislocations can repair without requiring price above its medium-term average.",
    "alternative": "Established-trend pullbacks remain a separate empirically tested alternative in this study.",
    "inputs": "Trailing stock OHLCV and eligible same-day market breadth, with no independent indices.",
}
PARAMETERS = {
    "rsi_entry": 25.0,
    "breadth_min": 0.625,
    "trend_min": -0.5,
    "return_floor": -0.2,
    "pullback": -0.035,
    "rsi_exit": 65.0,
    "trend_weight": 0.25,
    "location_weight": -0.1,
    "stop_ratio": 0.8,
    "exit_window": 5,
    "rsi_period": 2,
    "entry_ratio": 0.98,
    "market_exit_breadth": 0.1,
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    for window in (1, 3, 5, 20, 60):
        out[f"ret_{window}"] = df["close"] / grouped["close"].shift(window) - 1.0
    for window in (5, 10, 20, 60):
        out[f"mean_{window}"] = grouped["close"].transform(
            lambda values: values.rolling(window, min_periods=window).mean()
        )
    change = df["close"] - grouped["close"].shift(1)
    gain = (
        change.clip(lower=0.0)
        .groupby(df["stock_code"], sort=False)
        .transform(lambda values: values.ewm(alpha=1.0 / PARAMETERS["rsi_period"], adjust=False, min_periods=15).mean())
    )
    loss = (
        (-change.clip(upper=0.0))
        .groupby(df["stock_code"], sort=False)
        .transform(lambda values: values.ewm(alpha=1.0 / PARAMETERS["rsi_period"], adjust=False, min_periods=15).mean())
    )
    out["rsi_fast"] = 100.0 * gain / (gain + loss).where(gain + loss > 0)
    out["close_location"] = (df["close"] - df["low"]) / (df["high"] - df["low"]).where(df["high"] > df["low"])
    out["above_medium"] = (df["close"] > out["mean_20"]).astype(float).where(out["mean_20"].notna(), np.nan)
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy(deep=False)
    buy = (
        (out["rsi_fast"] < PARAMETERS["rsi_entry"])
        & (out["ret_3"] < PARAMETERS["pullback"])
        & (out["ret_3"] > -0.25)
        & (out["ret_60"] > PARAMETERS["trend_min"])
        & (out["ret_20"] > PARAMETERS["return_floor"])
        & (out["close"] < out["mean_5"] * PARAMETERS["entry_ratio"])
        & (out["market_breadth"] > PARAMETERS["breadth_min"])
        & (out["market_return"] > -0.04)
        & (out["volume"] > 0)
    )
    sell = (
        (out["rsi_fast"] > PARAMETERS["rsi_exit"])
        | (out["close"] > out[f"mean_{PARAMETERS['exit_window']}"])
        | (out["close"] < PARAMETERS["stop_ratio"] * out["mean_20"])
        | (out["market_breadth"] < PARAMETERS["market_exit_breadth"])
    )
    out["candidate_priority"] = (
        -out["ret_3"]
        + PARAMETERS["trend_weight"] * out["ret_60"]
        + PARAMETERS["location_weight"] * out["close_location"].fillna(0.5)
    ).fillna(0.0)
    return ((buy & ~sell).fillna(False), sell.fillna(False), out)


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
