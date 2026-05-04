from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.engine_batch_support import MappingPriceFrameCacheAdapter, SlicePriceFrameCacheAdapter
from core.exceptions import DataValidationError
from core.price_cache import PriceDataCache
from core.price_frame_cache import (
    normalize_price_cache_code,
    normalized_price_cache_codes,
    slice_price_frame_by_date,
)
from core.shared_price_cache import SharedPriceFrameCache


pytestmark = pytest.mark.unit


def _price_frame(code: str = "AAA.SZ") -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": [code, code, code],
            "open": [10.0, 10.5, 11.0],
            "high": [10.2, 10.8, 11.2],
            "low": [9.8, 10.3, 10.9],
            "close": [10.1, 10.6, 11.1],
            "volume": [1000.0, 1200.0, 1300.0],
            "direction": ["", "", ""],
        }
    )


def test_price_frame_cache_helpers_normalize_codes_and_slice_dates() -> None:
    df = _price_frame()

    sliced = slice_price_frame_by_date(
        df,
        stock_code=" aaa.sz ",
        start_date="20240103",
        end_date="20240104",
    )

    assert normalize_price_cache_code(" aaa.sz ") == "AAA.SZ"
    assert normalized_price_cache_codes([" bbb.sz ", "", "AAA.SZ", "aaa.sz"]) == ("AAA.SZ", "BBB.SZ")
    assert sliced["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240103", "20240104"]
    assert sliced.index.tolist() == [0, 1]


def test_price_frame_cache_slice_requires_trade_date() -> None:
    with pytest.raises(DataValidationError, match="price_cache 缺少 trade_date"):
        slice_price_frame_by_date(
            pd.DataFrame({"close": [1.0]}),
            stock_code="AAA.SZ",
            start_date="20240101",
            end_date="20240131",
        )


def test_price_data_cache_exposes_slice_contract_for_frames(tmp_path: Path) -> None:
    cfg = SimpleNamespace(paths=SimpleNamespace(stock_data=tmp_path))
    cache = PriceDataCache(cfg=cfg, frames={"aaa.sz": _price_frame("aaa.sz")})

    sliced = cache.slice_df("AAA.SZ", "20240103", "20240103")

    assert sliced is not None
    assert sliced["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240103"]
    assert cache.available_codes() == {"AAA.SZ"}
    assert len(cache) == 1


def test_shared_price_frame_cache_exposes_available_codes_and_casefold_slice() -> None:
    cache = SharedPriceFrameCache.from_frames({"aaa.sz": _price_frame("aaa.sz")})
    try:
        sliced = cache.slice_df("AAA.SZ", "20240103", "20240104")

        assert cache.available_codes() == {"AAA.SZ"}
        assert sliced is not None
        assert sliced["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ"]
        assert sliced["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240103", "20240104"]
    finally:
        cache.cleanup()


def test_price_slice_contract_is_consistent_across_cache_surfaces(tmp_path: Path) -> None:
    cfg = SimpleNamespace(paths=SimpleNamespace(stock_data=tmp_path))
    frame = _price_frame("AAA.SZ")
    price_cache = PriceDataCache(cfg=cfg, frames={"AAA.SZ": frame})
    mapping_adapter = MappingPriceFrameCacheAdapter({"AAA.SZ": frame})
    shared_cache = SharedPriceFrameCache.from_frames({"AAA.SZ": frame})
    slice_adapter = SlicePriceFrameCacheAdapter(shared_cache)
    try:
        caches = (price_cache, mapping_adapter, shared_cache, slice_adapter)
        for cache in caches:
            sliced = cache.slice_df("aaa.sz", "20240103", "20240104")
            assert sliced is not None
            assert sliced["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240103", "20240104"]
            assert sliced["close"].tolist() == [10.6, 11.1]

        assert price_cache.available_codes() == {"AAA.SZ"}
        assert mapping_adapter.available_codes() == {"AAA.SZ"}
        assert shared_cache.available_codes() == {"AAA.SZ"}
        assert slice_adapter.available_codes() == {"AAA.SZ"}
    finally:
        shared_cache.cleanup()
