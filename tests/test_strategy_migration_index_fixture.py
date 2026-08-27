from __future__ import annotations

from pathlib import Path

import pandas as pd

from tools.strategy_migration_index_fixture import freeze_index_inputs


def test_freeze_index_inputs_writes_stable_fixture(monkeypatch, tmp_path: Path) -> None:
    def fake_reader(code: str, *, start_date: str, end_date: str, columns):
        return pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2025-01-02", "2025-01-03"]),
                "stock_code": code,
                "open": [1.0, 1.1],
                "high": [1.1, 1.2],
                "low": [0.9, 1.0],
                "close": [1.05, 1.15],
                "volume": [100.0, 110.0],
            }
        )

    monkeypatch.setattr(
        "tools.strategy_migration_index_fixture.read_index_daily_from_akshare",
        fake_reader,
    )
    manifest = freeze_index_inputs(
        tmp_path,
        codes=("399006.SZ",),
        start="20250102",
        end="20250103",
    )

    assert manifest["provider"] == "akshare"
    assert manifest["files"][0]["rows"] == 2
    assert (tmp_path / "prices" / "399006.SZ.csv").is_file()
