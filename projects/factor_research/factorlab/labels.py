from __future__ import annotations

import pandas as pd


def add_forward_returns(
    panel_df: pd.DataFrame,
    *,
    horizons: tuple[int, ...],
    price_col: str = "close",
) -> pd.DataFrame:
    if not isinstance(panel_df, pd.DataFrame) or panel_df.empty:
        return panel_df

    out = panel_df.copy()
    out = out.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    out[price_col] = pd.to_numeric(out[price_col], errors="coerce")

    grouped = out.groupby("stock_code", sort=False, group_keys=False)
    for horizon in horizons:
        col = f"fwd_return_{int(horizon)}d"
        future_price = grouped[price_col].shift(-int(horizon))
        out[col] = future_price / out[price_col] - 1.0
    return out
