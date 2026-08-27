from __future__ import annotations

from pathlib import Path

import pandas as pd

import data.timing_readers as timing_readers


def test_local_index_timing_drops_unsupported_amount_column(monkeypatch) -> None:
    captured: dict[str, object] = {}

    monkeypatch.setattr(timing_readers, "_get_local_data_dir", lambda: Path("."))
    monkeypatch.setattr(timing_readers, "_resolve_local_price_path", lambda *_args: Path("index.csv"))

    def _read(_local_dir, _symbol_code, *, start_date, end_date, columns):
        captured["columns"] = columns
        return pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2025-01-02"]),
                "close": [1.0],
            }
        )

    monkeypatch.setattr(timing_readers, "_read_local_daily", _read)
    timing_readers.read_index_for_timing(
        "399006.SZ",
        pd.DataFrame(),
        start_date="20250102",
        end_date="20250102",
        columns=["trade_date", "close", "amount", "volume"],
        cfg=object(),
    )

    assert captured["columns"] == ["trade_date", "close", "volume"]
