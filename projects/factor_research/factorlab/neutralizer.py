from __future__ import annotations

import numpy as np
import pandas as pd


def neutralize_factor_panel(
    panel_df: pd.DataFrame,
    *,
    factor_col: str = "factor_score",
    output_col: str = "factor_score_neutralized",
    use_size: bool = False,
    use_industry: bool = False,
    size_col: str = "log_mkt_cap",
    industry_col: str = "industry_code",
) -> pd.DataFrame:
    if not isinstance(panel_df, pd.DataFrame) or panel_df.empty:
        return panel_df

    out = panel_df.copy()
    out[output_col] = pd.to_numeric(out[factor_col], errors="coerce")
    out = out.sort_values(["trade_date", "stock_code"], kind="mergesort").reset_index(drop=True)

    for _, idx in out.groupby("trade_date", sort=False).groups.items():
        rows = out.loc[idx].copy()
        values = pd.to_numeric(rows[output_col], errors="coerce")

        if use_industry and industry_col in rows.columns:
            ind = rows[industry_col].astype(str).fillna("")
            values = values - values.groupby(ind).transform("mean")

        if use_size and size_col in rows.columns:
            size = pd.to_numeric(rows[size_col], errors="coerce")
            mask = values.notna() & size.notna()
            if int(mask.sum()) >= 2:
                x = size.loc[mask].to_numpy(dtype="float64")
                y = values.loc[mask].to_numpy(dtype="float64")
                centered = x - float(x.mean())
                denom = float(np.dot(centered, centered))
                if denom > 0:
                    beta = float(np.dot(centered, y - float(y.mean())) / denom)
                    adjusted = y - beta * centered
                    values.loc[mask] = adjusted

        out.loc[idx, output_col] = values.to_numpy()

    return out
