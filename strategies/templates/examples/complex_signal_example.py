"""REFERENCE_ONLY: a complete feature/cross-section/timing/risk signal strategy.

Requires actual amount (CNY_thousand), float_share (ten_thousand_shares) and
399006.SZ index history. Formulas and thresholds illustrate wiring, not a
recommended strategy. Run under fixed signal-engine conditions; inspect real
signals, timing counts, fills and risk diagnostics before drawing conclusions.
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
    compute_feature_batch,
    compute_signal_batch,
    resolve_declared_parameters,
)

REFERENCE_ONLY = True
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "complex_signal_example",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount", "float_share"],
    "price_columns": ["amount", "float_share"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 3,
    "strategy_parameter_specs": {
        "lookback": {
            "type": "int",
            "default": 10,
            "min": 3,
            "max": 60,
            "description": "Trading-session momentum window.",
        },
        "entry_pct": {
            "type": "float",
            "default": 0.5,
            "min": 0.1,
            "max": 1.0,
            "description": "Maximum ascending position in descending strength ranking.",
        },
        "breadth_floor": {
            "type": "float",
            "default": 0.25,
            "min": 0.0,
            "max": 1.0,
            "description": "Required fraction of valid positive daily returns.",
        },
    },
    "runtime_parameters": {},
    "cross_section_specs": [
        {
            "method": "neutralize",
            "source_col": "momentum",
            "output_col": "residual",
            "exposure_cols": ["log_size"],
            "min_samples": 4,
            "rank_deficiency": "nan",
            "sample": {"population": "eligible", "mask_col": "feature_valid", "missing": "drop", "finite_only": True},
        },
        {
            "method": "rank",
            "source_col": "residual",
            "output_col": "strength_rank",
            "pct_col": "strength_pct",
            "ascending": False,
            "sample": {"population": "eligible", "missing": "drop", "finite_only": True},
        },
        {
            "method": "mean",
            "source_col": "positive_return",
            "output_col": "market_breadth",
            "sample": {"population": "eligible", "missing": "drop", "finite_only": True},
        },
    ],
    "use_index_timing": True,
    "index_code": "399006.SZ",
    "index_timing_columns": ["trade_date", "close", "volume", "high", "low", "open"],
    "risk_control": {
        "enable_nv": False,
        "enable_dd": True,
        "warn_dd": -0.1,
        "danger_dd": -0.2,
        "lock_dd": -0.3,
        "dd_ratios": [1.0, 0.8, 0.5, 0.0],
    },
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "Demonstrate relative historical strength after descriptive size adjustment and liquidity qualification.",
    "entry": "Require complete features, relative strength, sufficient breadth and an independently supplied index filter.",
    "exit": "Negative historical momentum or deterioration in relative strength produces independent exit intent.",
    "risk": "The engine scales new positions from account drawdown; timing does not force existing positions to sell.",
    "data": "Lag share counts one session; missing or stale source reports still require task-specific availability checks.",
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    parameters = resolve_declared_parameters(STRATEGY_META)
    grouped = df.groupby("stock_code", sort=False)
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    out["momentum"] = grouped["close"].pct_change(parameters["lookback"], fill_method=None)
    daily_return = grouped["close"].pct_change(fill_method=None)
    out["positive_return"] = (daily_return > 0).astype(float).where(np.isfinite(daily_return))
    # Convert units before calculating size; warm-up and missing reports stay NaN.
    known_shares = grouped["float_share"].shift(1)
    size = df["close"] * known_shares * 10000.0
    out["log_size"] = np.log(size.where(np.isfinite(size) & (size > 0)))
    amount = df["amount"].where(np.isfinite(df["amount"]) & (df["amount"] > 0))
    out["amount_mean_cny"] = (
        amount.groupby(df["stock_code"], sort=False).transform(lambda values: values.rolling(5, min_periods=5).mean())
        * 1000.0
    )
    out["feature_valid"] = np.isfinite(out[["momentum", "log_size", "amount_mean_cny"]]).all(axis=1)
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    parameters = resolve_declared_parameters(STRATEGY_META)
    out = df.copy(deep=False)
    out["candidate_priority"] = 1.0 - out["strength_pct"]
    buy = (
        out["feature_valid"]
        & np.isfinite(out["candidate_priority"])
        & (out["strength_pct"] <= parameters["entry_pct"])
        & (out["market_breadth"] >= parameters["breadth_floor"])
        & (out["momentum"] > 0)
    )
    sell = ((out["momentum"] < -0.03) | (out["strength_pct"] > 0.8)).fillna(False)
    return buy, sell, out


def build_index_timing_signal(frame: pd.DataFrame) -> pd.Series:
    ordered = frame.sort_values("trade_date", kind="mergesort")
    mean = ordered["close"].rolling(20, min_periods=20).mean()
    return (ordered["close"] >= mean).fillna(False).reindex(frame.index)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        strategy_meta=STRATEGY_META, build_index_timing_signal=build_index_timing_signal, stock_code=stock_code
    )


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    build_time_ok = staticmethod(build_time_ok)

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
