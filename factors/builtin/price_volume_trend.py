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
    "name": "price_volume_trend",
    "direction": "higher_better",
    "horizons": [1, 5, 10, 20],
    "universe": "a_share_growth",
    "tags": ["momentum", "volume"],
    "description": "20日价格动量叠加放量确认，并对20日波动率做轻度惩罚。",
}


def build_factor(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    validate_no_duplicate_dates(df)
    validate_required_columns(df)

    df["ret_1"] = df["close"].pct_change(1)
    df["mom_20"] = df["close"].pct_change(20)
    df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["volume_ratio_20"] = df["volume"] / df["vol_ma_20"]
    df["volume_ratio_20"] = df["volume_ratio_20"].replace([np.inf, -np.inf], np.nan)

    raw_score = (
        1.4 * df["mom_20"].clip(lower=-0.5, upper=0.8)
        + 0.5 * (df["volume_ratio_20"] - 1.0).clip(lower=-0.5, upper=2.0)
        - 0.8 * df["vol_20"].clip(lower=0.0, upper=0.2)
    )
    df["factor_score"] = raw_score.replace([np.inf, -np.inf], np.nan)
    return df
