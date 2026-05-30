from __future__ import annotations

import pandas as pd

from tools.build_panel_parquet import (
    _manifest_path,
    _merge_incremental_panel,
    _stats,
    _write_parquet,
    verify_panel_parquet,
    write_panel_manifest,
)


def test_verify_panel_parquet_reports_basic_stats(tmp_path) -> None:
    path = tmp_path / "stock_daily.parquet"
    pd.DataFrame(
        {
            "trade_date": ["20240102", "20240103", "20240102"],
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ"],
            "open": [1.0, 1.1, 2.0],
            "high": [1.2, 1.2, 2.1],
            "low": [0.9, 1.0, 1.9],
            "close": [1.1, 1.0, 2.0],
            "volume": [100, 120, 200],
        }
    ).to_parquet(path, index=False)

    stats = verify_panel_parquet(path)

    assert stats.rows == 3
    assert stats.stocks == 2
    assert stats.min_trade_date == "2024-01-02"
    assert stats.max_trade_date == "2024-01-03"
    assert stats.duplicate_keys == 0


def test_manifest_path_stays_outside_partitioned_dataset(tmp_path) -> None:
    output = tmp_path / "stock_daily"

    assert _manifest_path(output, partition_by_year=True) == tmp_path / "stock_daily.manifest.json"


def test_write_panel_manifest_records_dataset_stats(tmp_path) -> None:
    output = tmp_path / "stock_daily"
    manifest = _manifest_path(output, partition_by_year=True)
    stats = _stats(
        pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02"]),
                "stock_code": ["AAA.SZ"],
                "close": [1.0],
            }
        )
    )

    payload = write_panel_manifest(
        manifest_path=manifest,
        source_table="stock_daily_all",
        source_db="stock_data_qfq",
        output=output,
        partition_by_year=True,
        columns=stats.columns,
        stats=stats,
        mode="incremental",
        refresh_start_date="20240102",
        refresh_end_date="20240103",
    )

    assert manifest.exists()
    assert payload["mode"] == "incremental"
    assert payload["rows"] == 1
    assert payload["duplicate_keys"] == 0


def test_incremental_merge_replaces_refresh_window(tmp_path) -> None:
    existing_path = tmp_path / "stock_daily.parquet"
    pd.DataFrame(
        {
            "trade_date": ["20240101", "20240102", "20240103"],
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "close": [1.0, 2.0, 3.0],
        }
    ).to_parquet(existing_path, index=False)
    delta = pd.DataFrame(
        {
            "trade_date": ["20240102"],
            "stock_code": ["AAA.SZ"],
            "close": [20.0],
        }
    )

    merged = _merge_incremental_panel(
        existing_path=existing_path,
        delta=delta,
        start_date="20240102",
        end_date="20240102",
    )

    assert merged["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240101", "20240102", "20240103"]
    assert merged["close"].tolist() == [1.0, 20.0, 3.0]


def test_partitioned_write_drops_physical_year_column(tmp_path) -> None:
    output = tmp_path / "stock_daily"
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
            "close": [1.0],
            "year": [2024],
        }
    )

    _write_parquet(df, output, partition_by_year=True)
    stored = pd.read_parquet(output / "year=2024" / "part-00000.parquet")

    assert "year" not in stored.columns
