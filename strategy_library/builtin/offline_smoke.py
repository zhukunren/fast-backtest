from __future__ import annotations

import pandas as pd

from data.market_panel import _normalize_panel_frame
from strategies.api import BaseStrategy, finalize_signals


STRATEGY_META = {
    "execution_mode": "panel",
    "top_n": 1,
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
}


def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    out = _normalize_panel_frame(panel.copy())
    out["score"] = 1.0
    return out


def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    out = build_panel_features(panel) if "score" not in panel.columns else panel.copy()
    out = out.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    grouped = out.groupby("stock_code", sort=False)
    positions = grouped.cumcount()
    last_positions = grouped["trade_date"].transform("size") - 1
    return finalize_signals(out, positions.eq(0), positions.eq(last_positions))


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    build_panel_features = staticmethod(build_panel_features)
    build_panel_signals = staticmethod(build_panel_signals)
