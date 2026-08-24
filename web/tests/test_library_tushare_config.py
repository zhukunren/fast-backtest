from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace

import pandas as pd
import pytest

from web import library_curves


pytestmark = pytest.mark.unit


def test_web_benchmark_delegates_to_runtime_index_reader(monkeypatch) -> None:
    calls: list[dict[str, object]] = []

    def _read(symbol_code, request_df, **kwargs):
        calls.append({"symbol_code": symbol_code, **kwargs})
        return pd.DataFrame(
            {"trade_date": [pd.Timestamp("2024-01-02")], "close": [100.0]}
        )

    monkeypatch.setattr("data.timing_readers.read_index_for_timing", _read)
    monkeypatch.setattr(library_curves, "get_config", lambda reload=True: SimpleNamespace())

    frame = library_curves._read_benchmark_daily(
        "399006.SZ",
        ["2024-01-02"],
        start_date="20240102",
        end_date="20240102",
    )

    assert frame["close"].tolist() == [100.0]
    assert calls[0]["symbol_code"] == "399006.SZ"
    assert calls[0]["columns"] == ["trade_date", "close"]


def test_web_benchmark_does_not_import_tushare(monkeypatch) -> None:
    calls: list[object] = []
    fake_tushare = ModuleType("tushare")
    fake_tushare.pro_api = lambda token=None: calls.append(token)
    monkeypatch.setitem(sys.modules, "tushare", fake_tushare)
    monkeypatch.setattr(
        "data.timing_readers.read_index_for_timing",
        lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError("missing")),
    )
    monkeypatch.setattr(library_curves, "get_config", lambda reload=True: SimpleNamespace())

    with pytest.raises(FileNotFoundError, match="missing"):
        library_curves._read_benchmark_daily(
            "399006.SZ",
            ["2024-01-02"],
            start_date="20240102",
            end_date="20240102",
        )

    assert calls == []
