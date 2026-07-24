from __future__ import annotations

from typing import Iterable

import pandas as pd

from core.exceptions import PriceDataError
from core.price_data_errors import is_expected_missing_price_data_error
from core.caching.price_frame import normalize_price_cache_code
from core.caching.shared_price_cache import SharedPriceFrameCache

from .market_data import read_ohlcv_from_mysql


def build_shared_price_frame_cache_from_mysql(
    symbol_codes: Iterable[str],
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    symbol_type: str = "stock",
    cfg,
    allow_missing: bool = True,
    progress_desc: str | None = None,
    show_progress: bool = False,
) -> SharedPriceFrameCache:
    iterator = symbol_codes
    if show_progress:
        from tqdm import tqdm

        iterator = tqdm(symbol_codes, desc=progress_desc or "Preload", unit="stock", dynamic_ncols=True)

    frames: dict[str, pd.DataFrame] = {}
    for raw_code in iterator:
        code = normalize_price_cache_code(raw_code)
        if not code or code in frames:
            continue
        try:
            frames[code] = read_ohlcv_from_mysql(
                code,
                symbol_type=symbol_type,
                start_date=start_date,
                end_date=end_date,
                cfg=cfg,
            )
        except (FileNotFoundError, PriceDataError):
            if not allow_missing:
                raise
        except Exception as exc:
            if not allow_missing or not is_expected_missing_price_data_error(exc):
                raise
    return SharedPriceFrameCache.from_frames(frames)


__all__ = ["build_shared_price_frame_cache_from_mysql"]
