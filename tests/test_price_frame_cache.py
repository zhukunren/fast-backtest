from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.engine_batch_support import MappingPriceFrameCacheAdapter, SlicePriceFrameCacheAdapter
from core.exceptions import DataValidationError
from core.caching.price_data_cache import PriceDataCache
from core.caching.price_l2 import PriceParquetL2Cache
from core.caching.price_frame import (
    normalize_price_cache_code,
    normalized_price_cache_codes,
    slice_price_frame_by_date,
)
from core.caching.shared_price_cache import SharedPriceFrameCache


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


def test_price_frame_cache_slice_falls_back_for_unsorted_dates() -> None:
    df = _price_frame().iloc[[2, 0, 1]].reset_index(drop=True)

    sliced = slice_price_frame_by_date(
        df,
        stock_code="AAA.SZ",
        start_date="20240103",
        end_date="20240104",
    )

    assert sliced["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240104", "20240103"]
    assert sliced["close"].tolist() == [11.1, 10.6]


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


def test_price_data_cache_writes_and_reads_parquet_l2_cache(tmp_path: Path) -> None:
    stock_dir = tmp_path / "stock_data"
    stock_dir.mkdir()
    frame = _price_frame("AAA.SZ")
    csv_path = stock_dir / "AAA.SZ_data.csv"
    frame.to_csv(csv_path, index=False)
    cfg = SimpleNamespace(paths=SimpleNamespace(stock_data=stock_dir, data_root=tmp_path))
    l2_cache = PriceParquetL2Cache(tmp_path / "l2")

    cold_cache = PriceDataCache(
        cfg=cfg,
        l2_cache=l2_cache,
        use_l2_cache=True,
        write_l2_cache=True,
    )
    loaded = cold_cache.get("AAA.SZ")

    assert loaded is not None
    assert l2_cache.parquet_path("AAA.SZ").exists()
    assert l2_cache.read_manifest("AAA.SZ")["rows"] == 3

    csv_path.unlink()
    warm_cache = PriceDataCache(
        cfg=cfg,
        l2_cache=l2_cache,
        use_l2_cache=True,
        write_l2_cache=False,
        allow_missing=True,
    )
    restored = warm_cache.get("AAA.SZ")

    assert restored is not None
    assert restored["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103", "20240104"]
    assert warm_cache.cache_hits == 1
    assert warm_cache.row_count("AAA.SZ") == 3


def test_shared_price_frame_cache_exposes_available_codes_and_casefold_slice() -> None:
    cache = SharedPriceFrameCache.from_frames({"aaa.sz": _price_frame("aaa.sz")})
    try:
        sliced = cache.slice_df("AAA.SZ", "20240103", "20240104")

        assert cache.available_codes() == {"AAA.SZ"}
        assert cache.row_count("AAA.SZ") == 3
        assert sliced is not None
        assert sliced["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ"]
        assert sliced["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240103", "20240104"]
    finally:
        cache.cleanup()


def test_shared_price_frame_cache_preserves_extra_numeric_price_fields() -> None:
    frame = _price_frame("AAA.SZ").assign(
        amount=[900000.0, 950000.0, 980000.0],
        net_amount=[1200.0, 1500.0, 900.0],
        net_amount_rate=[11.0, 12.0, 8.0],
    )
    cache = SharedPriceFrameCache.from_frames({"AAA.SZ": frame})
    try:
        sliced = cache.slice_df("AAA.SZ", "20240103", "20240103")

        assert sliced is not None
        assert sliced["amount"].tolist() == [950000.0]
        assert sliced["net_amount"].tolist() == [1500.0]
        assert sliced["net_amount_rate"].tolist() == [12.0]
        assert "net_amount_rate" in cache.columns_for("AAA.SZ")
    finally:
        cache.cleanup()


def test_shared_price_frame_cache_preserves_all_nan_numeric_feature_fields() -> None:
    frame = _price_frame("AAA.SZ").assign(
        ma_fast=[None, 10.2, 10.4],
        ma_mid=pd.Series([float("nan"), float("nan"), float("nan")], dtype="float64"),
        ma_slow=pd.Series([float("nan"), float("nan"), float("nan")], dtype="float64"),
    )
    cache = SharedPriceFrameCache.from_frames({"AAA.SZ": frame})
    try:
        sliced = cache.slice_df("AAA.SZ", "20240102", "20240104")

        assert sliced is not None
        assert str(sliced["ma_mid"].dtype) == "float64"
        assert str(sliced["ma_slow"].dtype) == "float64"
        assert sliced["ma_mid"].isna().all()
        assert sliced["ma_slow"].isna().all()
        assert sliced["ma_mid"].tolist() != [None, None, None]
    finally:
        cache.cleanup()


def test_shared_price_frame_cache_preserves_extra_object_price_fields() -> None:
    frame = _price_frame("AAA.SZ").assign(
        sector=["growth", "value", "growth"],
        regime=["risk_on", None, "risk_off"],
    )
    cache = SharedPriceFrameCache.from_frames({"AAA.SZ": frame})
    try:
        sliced = cache.slice_df("AAA.SZ", "20240103", "20240104")

        assert sliced is not None
        assert sliced["sector"].tolist() == ["value", "growth"]
        assert sliced["regime"].tolist() == [None, "risk_off"]
        assert "sector" in cache.columns_for("AAA.SZ")
        assert "regime" in cache.columns_for("AAA.SZ")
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
