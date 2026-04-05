from pathlib import Path
from types import ModuleType
import sys
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.exceptions import PriceDataError
from data.market_data import (
    _build_preload_ohlcv_iterator,
    _iter_unique_nonempty_symbol_codes,
    _read_preload_ohlcv_frame,
    preload_ohlcv_frames,
)


def _make_df(code: str) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": [code, code],
            "open": [10.0, 10.5],
            "high": [10.2, 10.7],
            "low": [9.8, 10.1],
            "close": [10.1, 10.6],
            "volume": [1000, 1200],
        }
    )


def test_preload_ohlcv_frames_skips_blank_and_duplicate_codes() -> None:
    calls: list[str] = []

    def _fake_read(code: str, **kwargs) -> pd.DataFrame:
        calls.append(code)
        return _make_df(code)

    with patch("data.market_data.read_ohlcv_from_mysql", side_effect=_fake_read):
        cache = preload_ohlcv_frames([" AAA.SZ ", "", None, "AAA.SZ", "BBB.SZ", "BBB.SZ"])

    assert calls == ["AAA.SZ", "BBB.SZ"]
    assert list(cache) == ["AAA.SZ", "BBB.SZ"]
    assert cache["AAA.SZ"]["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ"]


def test_iter_unique_nonempty_symbol_codes_preserves_first_seen_order() -> None:
    assert list(
        _iter_unique_nonempty_symbol_codes([" AAA.SZ ", "", None, "AAA.SZ", "BBB.SZ", "BBB.SZ"])
    ) == ["AAA.SZ", "BBB.SZ"]


def test_preload_ohlcv_frames_raises_missing_symbol_when_allow_missing_disabled() -> None:
    calls: list[str] = []

    def _fake_read(code: str, **kwargs) -> pd.DataFrame:
        calls.append(code)
        if code == "BBB.SZ":
            raise PriceDataError("missing")
        return _make_df(code)

    with patch("data.market_data.read_ohlcv_from_mysql", side_effect=_fake_read):
        with pytest.raises(PriceDataError):
            preload_ohlcv_frames(["AAA.SZ", "BBB.SZ", "CCC.SZ"], allow_missing=False)

    assert calls == ["AAA.SZ", "BBB.SZ"]


def test_read_preload_ohlcv_frame_skips_or_reraises_missing_reads_by_flag() -> None:
    with patch("data.market_data.read_ohlcv_from_mysql", side_effect=PriceDataError("missing")):
        assert (
            _read_preload_ohlcv_frame(
                "AAA.SZ",
                symbol_type="stock",
                start_date="20240101",
                end_date="20240131",
                cfg=None,
                allow_missing=True,
            )
            is None
        )

    with patch("data.market_data.read_ohlcv_from_mysql", side_effect=FileNotFoundError("missing")):
        with pytest.raises(FileNotFoundError):
            _read_preload_ohlcv_frame(
                "AAA.SZ",
                symbol_type="stock",
                start_date="20240101",
                end_date="20240131",
                cfg=None,
                allow_missing=False,
            )


def test_build_preload_ohlcv_iterator_wraps_tqdm_only_when_requested(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, object]] = []
    fake_tqdm = ModuleType("tqdm")

    def _fake_tqdm(symbol_codes, **kwargs):
        calls.append({"codes": list(symbol_codes), **kwargs})
        return ["wrapped"]

    fake_tqdm.tqdm = _fake_tqdm
    monkeypatch.setitem(sys.modules, "tqdm", fake_tqdm)

    raw_codes = ["AAA.SZ", "BBB.SZ"]
    assert _build_preload_ohlcv_iterator(raw_codes, progress_desc=None, show_progress=False) is raw_codes

    wrapped = _build_preload_ohlcv_iterator(
        raw_codes,
        progress_desc="Warmup",
        show_progress=True,
    )

    assert wrapped == ["wrapped"]
    assert calls == [
        {
            "codes": ["AAA.SZ", "BBB.SZ"],
            "desc": "Warmup",
            "unit": "stock",
            "dynamic_ncols": True,
        }
    ]
