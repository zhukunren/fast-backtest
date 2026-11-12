"""REFERENCE_ONLY: causal panel features and account-aware absolute targets.

Requires actual amount in CNY_thousand. Use the target_weight curve/assess
execution contract. Inspect targets separately from actual fills and positions.
The demonstration retains cash after per-symbol clipping; formulas are examples.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, compute_feature_batch, resolve_declared_parameters

REFERENCE_ONLY = True
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "complex_target_weight_example",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "strategy_parameter_specs": {
        "lookback": {
            "type": "int",
            "default": 10,
            "min": 3,
            "max": 60,
            "description": "Trading-session return and volatility window.",
        },
        "holding_bonus": {
            "type": "float",
            "default": 0.05,
            "min": 0.0,
            "max": 0.2,
            "description": "Priority increment for actual current holdings.",
        },
    },
    "runtime_parameters": {},
    "cross_section_specs": [
        {
            "method": "rank",
            "source_col": "momentum",
            "output_col": "strength_rank",
            "pct_col": "strength_pct",
            "ascending": False,
            "sample": {"population": "eligible", "mask_col": "eligible", "missing": "drop"},
        },
        {
            "method": "mean",
            "source_col": "positive_return",
            "output_col": "market_breadth",
            "sample": {"population": "eligible", "missing": "drop"},
        },
    ],
    "portfolio_construction": {
        "mode": "target_weight",
        "allocation_method": "custom",
        "target_exposure": 0.6,
        "max_positions": 3,
        "max_single_weight": 0.25,
        "normalize_weights": False,
        "rebalance_frequency": "daily",
        "decision_timing": "close",
        "execution_timing": "next_open",
        "retry_policy": "next_session",
    },
    "risk_control": {"enable_nv": False, "enable_dd": False},
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "entry": "Use finite liquid positive-momentum names, ranked with a small preference for actual holdings.",
    "allocation": "Inverse-volatility absolute weights, at most three names and 60% exposure; breadth can reduce exposure.",
    "exit": "An omitted symbol has zero target; an empty dictionary requests liquidation. Actual execution remains engine-owned.",
    "account": "The holding preference reads actual_weights, not previous target weights; unfilled targets are not positions.",
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    window = resolve_declared_parameters(STRATEGY_META)["lookback"]
    grouped = df.groupby("stock_code", sort=False)
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    daily_return = grouped["close"].pct_change(fill_method=None)
    out["momentum"] = grouped["close"].pct_change(window, fill_method=None)
    out["volatility"] = daily_return.groupby(df["stock_code"], sort=False).transform(
        lambda values: values.rolling(window, min_periods=window).std(ddof=0)
    )
    out["positive_return"] = (daily_return > 0).astype(float).where(np.isfinite(daily_return))
    amount = df["amount"].where(np.isfinite(df["amount"]) & (df["amount"] > 0))
    out["amount_mean_cny"] = (
        amount.groupby(df["stock_code"], sort=False).transform(lambda values: values.rolling(5, min_periods=5).mean())
        * 1000.0
    )
    out["eligible"] = (
        np.isfinite(out[["momentum", "volatility", "amount_mean_cny"]]).all(axis=1)
        & (out["volatility"] > 0)
        & (out["momentum"] > 0)
    )
    return out


def build_target_weights(context):
    frame = context.market_slice
    parameters = resolve_declared_parameters(STRATEGY_META)
    candidates = frame.loc[frame["eligible"] & np.isfinite(frame["strength_pct"])].copy()
    if candidates.empty:
        return {}
    held = candidates["stock_code"].map(lambda code: context.actual_weights.get(str(code), 0.0) > 0)
    candidates["priority"] = 1.0 - candidates["strength_pct"] + held.astype(float) * parameters["holding_bonus"]
    candidates = candidates.sort_values(["priority", "stock_code"], ascending=[False, True], kind="mergesort").head(3)
    breadth = candidates["market_breadth"].iloc[0]
    exposure = 0.6 if np.isfinite(breadth) and breadth >= 0.5 else 0.3
    inverse_volatility = 1.0 / candidates["volatility"]
    weights = exposure * inverse_volatility / inverse_volatility.sum()
    return {str(code): min(0.25, float(weight)) for code, weight in zip(candidates["stock_code"], weights, strict=True)}


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    build_target_weights = staticmethod(build_target_weights)

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)
