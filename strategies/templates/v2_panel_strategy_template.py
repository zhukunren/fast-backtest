from __future__ import annotations

import numpy as np
import pandas as pd


STRATEGY_META = {
    "sort_spec": ["-score"],
    "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
    },
}


def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    panel = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()
    grouped = panel.groupby("stock_code", sort=False)
    panel["ma5"] = grouped["close"].transform(lambda s: s.rolling(5, min_periods=5).mean())
    panel["ma10"] = grouped["close"].transform(lambda s: s.rolling(10, min_periods=10).mean())
    panel["volume_rank_pct"] = (
        panel.groupby("trade_date", sort=False)["volume"]
        .rank(ascending=False, pct=True, method="min")
    )
    return panel


def build_v2_signals(panel: pd.DataFrame) -> pd.DataFrame:
    panel = build_panel_features(panel)
    buy = (panel["ma5"] > panel["ma10"]) & (panel["volume_rank_pct"] <= 0.20)
    sell = panel.groupby("stock_code", sort=False)["ma5"].shift(5).notna() & (panel["ma5"] < panel["ma10"])

    events = panel.loc[buy | sell, ["trade_date", "stock_code", "close", "volume_rank_pct"]].copy()
    events["side"] = np.where(buy.loc[events.index], "long", "exit_long")
    events["score"] = (1.0 - events["volume_rank_pct"]).fillna(0.0).astype(float)
    return events[["trade_date", "stock_code", "side", "score", "close", "volume_rank_pct"]]
