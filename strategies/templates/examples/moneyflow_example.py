"""REFERENCE_ONLY: formula-bearing money-flow field example.

Use `strategies/templates/iterative_template.py` as the unique default. This
direct-panel fixture illustrates optional field declarations; its formula,
parameters, and layout are not authoring constraints. Inspect configured fields
with `python tools/codex_strategy.py fields --configured` when needed.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    apply_guardrails,
    compute_feature_batch,
    compute_signal_batch,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "sort_spec": ["-score"],
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "net_mf_amount",
    ],
    "price_columns": ["amount", "net_mf_amount"],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    """Preserve source fields and require complete money-flow windows."""
    df = df.copy()
    grouped = df.groupby("stock_code", sort=False)

    df["ret_5"] = grouped["close"].pct_change(5)
    df["ma20"] = grouped["close"].rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
    amount = pd.to_numeric(df["amount"], errors="raise").replace([np.inf, -np.inf], np.nan)
    net_mf_amount = pd.to_numeric(df["net_mf_amount"], errors="raise").replace([np.inf, -np.inf], np.nan)

    amount_wan = (amount / 10.0).replace(0.0, np.nan)
    df["net_mf_rate"] = (net_mf_amount / amount_wan * 100.0).replace([np.inf, -np.inf], np.nan)
    df["net_mf_amount_ma5"] = (
        net_mf_amount.groupby(df["stock_code"], sort=False)
        .rolling(5, min_periods=5)
        .mean()
        .reset_index(level=0, drop=True)
    )
    df["net_mf_rate_ma5"] = (
        df["net_mf_rate"]
        .groupby(df["stock_code"], sort=False)
        .rolling(5, min_periods=5)
        .mean()
        .reset_index(level=0, drop=True)
    )
    return df


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """Missing money-flow observations cannot qualify a buy candidate."""
    df = df.copy()

    raw_score = 0.8 * df["ret_5"] + 0.002 * df["net_mf_rate_ma5"] + 0.00001 * df["net_mf_amount_ma5"]
    df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    buy_cond = (df["close"] > df["ma20"]) & (df["ret_5"] > 0) & (df["net_mf_rate_ma5"] > 0)
    sell_cond = (df["close"] < df["ma20"]) | (df["net_mf_rate_ma5"] < -2)
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)

    return apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
