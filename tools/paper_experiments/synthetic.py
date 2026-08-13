from __future__ import annotations

import hashlib
from collections.abc import Mapping

import numpy as np
import pandas as pd

from .common import canonical_json_bytes


def build_synthetic_panel(
    case: Mapping[str, object],
    panel_config: Mapping[str, object],
) -> pd.DataFrame:
    stocks = int(case["stocks"])
    dates = int(case["dates"])
    if stocks <= 0 or dates <= 1:
        raise ValueError("synthetic panel requires stocks > 0 and dates > 1")

    stock_ids = np.repeat(np.arange(stocks, dtype=np.int64), dates)
    day_ids = np.tile(np.arange(dates, dtype=np.int64), stocks)
    codes = np.repeat(
        np.asarray(
            [f"{int(panel_config.get('code_prefix', '30')):02d}{index:04d}.SZ" for index in range(stocks)],
            dtype=object,
        ),
        dates,
    )
    start = pd.Timestamp(str(panel_config["start_date"]))
    calendar = pd.bdate_range(start, periods=dates).to_numpy(dtype="datetime64[ns]")
    trade_dates = np.tile(calendar, stocks)

    base_milli = 10_000 + stock_ids * 17 + day_ids * 3
    wave_milli = ((stock_ids * 37 + day_ids * 19) % 101) - 50
    close = (base_milli + wave_milli).astype(np.float64) / 1000.0
    open_price = close + (((stock_ids * 11 + day_ids * 7) % 9) - 4) / 1000.0
    high = np.maximum(open_price, close) + 0.012
    low = np.minimum(open_price, close) - 0.012
    volume = (100_000 + ((stock_ids * 101 + day_ids * 53) % 900_000)).astype(np.float64)
    amount = volume * close
    score = ((stock_ids * 31 + day_ids * 17) % 10_007).astype(np.float64)
    quality = ((stock_ids * 7 + day_ids * 13) % 997).astype(np.float64)
    missing_modulus = int(panel_config["missing_score_modulus"])
    score[(stock_ids * 5 + day_ids * 3) % missing_modulus == 0] = np.nan
    eligible_modulus = int(panel_config["eligible_modulus"])
    eligible = ((stock_ids + day_ids * 2) % eligible_modulus) != 0

    return pd.DataFrame(
        {
            "stock_code": codes,
            "trade_date": trade_dates,
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "amount": amount,
            "score": score,
            "quality": quality,
            "eligible": eligible,
        }
    )


def generator_identity(
    case: Mapping[str, object],
    panel_config: Mapping[str, object],
) -> str:
    payload = {
        "case": dict(case),
        "panel_config": dict(panel_config),
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


__all__ = ["build_synthetic_panel", "generator_identity"]
