from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from core.caching.price_data_cache import PriceDataCache
from core.caching.runtime_cache import RuntimeCache, clear_runtime_cache, create_runtime_cache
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


def test_runtime_cache_lifecycle_is_run_scoped_and_clearable() -> None:
    cache = create_runtime_cache()
    assert isinstance(cache, RuntimeCache)

    cache.prices.stock_data_dict["AAA.SZ"] = _price_frame()
    cache.prices.trade_data_dict["AAA.SZ"] = pd.DataFrame({"trade_date": ["2024-01-03"]})
    cache.diagnostics.price_cache.record_hit("runtime")
    cache.diagnostics.price_cache.record_miss("disk_read")

    before = cache.diagnostics_snapshot()
    assert before["price_frames"] == {"stock_data_dict": 1, "trade_data_dict": 1}
    assert before["price_cache"]["hits"] == 1
    assert before["price_cache"]["misses"] == 1

    clear_runtime_cache(runtime_cache=cache)

    after = cache.diagnostics_snapshot()
    assert after["price_frames"] == {"stock_data_dict": 0, "trade_data_dict": 0}
    assert after["price_cache"]["hits"] == 0
    assert after["price_cache"]["misses"] == 0


def test_price_data_cache_runtime_cache_is_explicit_single_process_layer(tmp_path: Path) -> None:
    stock_dir = tmp_path / "stock_data"
    stock_dir.mkdir()
    frame = _price_frame("AAA.SZ")
    frame.to_csv(stock_dir / "AAA.SZ_data.csv", index=False)
    runtime_cache = create_runtime_cache()
    cfg = SimpleNamespace(paths=SimpleNamespace(stock_data=stock_dir, data_root=tmp_path))

    cache = PriceDataCache(cfg=cfg, runtime_cache=runtime_cache, use_runtime_cache=True)

    loaded = cache.get("aaa.sz")
    assert loaded is not None
    assert set(runtime_cache.prices.stock_data_dict) == {"AAA.SZ"}
    assert cache.get_stats()["runtime_cache"]["price_cache"]["runtime_writes"] == 1
    assert cache.available_codes() == {"AAA.SZ"}

    loaded_again = cache.get("AAA.SZ")
    assert loaded_again is runtime_cache.prices.stock_data_dict["AAA.SZ"]
    stats = cache.get_stats()["runtime_cache"]["price_cache"]
    assert stats["runtime_hits"] == 1
    assert stats["disk_reads"] == 1

    runtime_cache.clear()
    assert cache.available_codes() == set()


def test_price_data_cache_frames_are_caller_owned_and_survive_runtime_cache_clear(tmp_path: Path) -> None:
    cfg = SimpleNamespace(paths=SimpleNamespace(stock_data=tmp_path, data_root=tmp_path))
    frames = {"aaa.sz": _price_frame("aaa.sz")}
    runtime_cache = create_runtime_cache()
    cache = PriceDataCache(
        cfg=cfg,
        frames=frames,
        runtime_cache=runtime_cache,
        use_runtime_cache=True,
    )

    loaded = cache.get("AAA.SZ")
    assert loaded is not None
    assert cache.available_codes() == {"AAA.SZ"}
    assert set(runtime_cache.prices.stock_data_dict) == {"AAA.SZ"}

    runtime_cache.clear()

    assert cache.available_codes() == {"AAA.SZ"}
    assert set(frames) == {"aaa.sz", "AAA.SZ"}


def test_shared_price_frame_cache_cleanup_is_owner_scoped_and_idempotent() -> None:
    cache = SharedPriceFrameCache.from_frames({"aaa.sz": _price_frame("aaa.sz")})
    assert cache.available_codes() == {"AAA.SZ"}
    assert cache.row_count("aaa.sz") == 3

    sliced = cache.slice_df("AAA.SZ", "20240103", "20240103")
    assert sliced is not None
    assert sliced["close"].tolist() == [10.6]

    cache.cleanup()
    cache.cleanup()

    assert cache.available_codes() == {"AAA.SZ"}
    with pytest.raises(FileNotFoundError):
        cache.slice_df("AAA.SZ", "20240103", "20240103")
