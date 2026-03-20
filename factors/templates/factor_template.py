from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.strategy_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
)

FACTOR_META = {
    "name": "template_factor",
    "direction": "higher_better",
    "horizons": [1, 5, 10, 20],
    "universe": "a_share",
    "tags": [],
    "description": "Editable factor template with three constrained blocks.",
}


def build_factor(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    validate_no_duplicate_dates(df)
    validate_required_columns(df)

    # <editable id="raw_features">
    df["ret_1"] = df["close"].pct_change(1)
    df["mom_20"] = df["close"].pct_change(20)
    df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()
    # </editable>

    # <editable id="factor_logic">
    df["factor_score"] = df["mom_20"] - 0.5 * df["vol_20"]
    # </editable>

    # <editable id="factor_cleanup">
    df["factor_score"] = pd.to_numeric(df["factor_score"], errors="coerce")
    df["factor_score"] = df["factor_score"].replace([np.inf, -np.inf], np.nan)
    # </editable>

    return df
