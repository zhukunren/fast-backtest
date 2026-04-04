from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path

import pandas as pd


def write_local_market_dataset(
    sample_dir: Path,
    *,
    price_frames: Mapping[str, pd.DataFrame],
    stock_rows: Iterable[Mapping[str, object]],
    trade_days: Iterable[object],
) -> None:
    sample_dir.mkdir(parents=True, exist_ok=True)
    prices_dir = sample_dir / "prices"
    prices_dir.mkdir(parents=True, exist_ok=True)

    for raw_code in sorted(price_frames, key=str.casefold):
        code = str(raw_code or "").strip()
        if not code:
            continue
        price_frames[raw_code].to_csv(prices_dir / f"{code}.csv", index=False)

    stock_basic_df = pd.DataFrame(list(stock_rows))
    stock_basic_df.to_csv(sample_dir / "stock_basic.csv", index=False)

    trade_days_idx = pd.DatetimeIndex(pd.to_datetime(list(trade_days), errors="raise"))
    pd.DataFrame({"cal_date": trade_days_idx.strftime("%Y%m%d")}).to_csv(
        sample_dir / "trade_calendar.csv",
        index=False,
    )


__all__ = ["write_local_market_dataset"]
