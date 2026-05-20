from __future__ import annotations

import csv
import json
from pathlib import Path

from engine_v3.data import (
    D2_DATASET_ID,
    DEFAULT_D2_SAMPLE_COLUMNS,
    DatasetCatalog,
    export_d2_sample_snapshot,
    resolve_d2_sample_symbols,
)


def _d2_entry():
    return DatasetCatalog.load_default().require(D2_DATASET_ID)


def _fake_universe():
    return [
        {"stock_code": "300000.SZ", "stock_name": "Empty"},
        {"stock_code": "688002.SH", "stock_name": "Beta"},
        {"stock_code": "300001.SZ", "stock_name": "Alpha"},
        {"stock_code": "301001.SZ", "stock_name": "ST Sample"},
        {"stock_code": "600001.SH", "stock_name": "Mainboard"},
        {"stock_code": "430001.BJ", "stock_name": "BJ Sample"},
    ]


def _fake_ohlcv(symbol_code: str, start_date: str, end_date: str, columns):
    assert start_date == "20240102"
    assert end_date == "20240103"
    assert tuple(columns) == DEFAULT_D2_SAMPLE_COLUMNS
    if symbol_code == "300000.SZ":
        return []
    return [
        {
            "trade_date": "20240103",
            "stock_code": symbol_code,
            "open": 10.0,
            "high": 11.0,
            "low": 9.5,
            "close": 10.5,
            "volume": 1000,
            "amount": 10000.0,
            "pre_close": 9.9,
            "pct_chg": 1.0,
        },
        {
            "trade_date": "20240102",
            "stock_code": symbol_code,
            "open": 9.0,
            "high": 10.0,
            "low": 8.5,
            "close": 9.5,
            "volume": 900,
            "amount": 9000.0,
            "pre_close": 9.0,
            "pct_chg": 0.5,
        },
    ]


def test_resolve_d2_sample_symbols_applies_prefix_bj_and_st_filters() -> None:
    symbols = resolve_d2_sample_symbols(
        _fake_universe(),
        universe_prefixes=("300", "301", "688"),
        exclude_bj=True,
        exclude_st=True,
        max_symbols=10,
    )

    assert symbols == ("300000.SZ", "300001.SZ", "688002.SH")


def test_export_d2_sample_snapshot_writes_sorted_csv_manifest_and_passes_preflight(tmp_path: Path) -> None:
    result = export_d2_sample_snapshot(
        _d2_entry(),
        output_root=tmp_path / "d2_sample",
        start_date="20240102",
        end_date="20240103",
        max_symbols=2,
        scan_limit=10,
        stock_universe_reader=_fake_universe,
        ohlcv_reader=_fake_ohlcv,
    )

    manifest_path = Path(result.manifest_path)
    partition_path = Path(result.partition_path)
    assert result.preflight.ready is True
    assert result.symbols == ("300001.SZ", "688002.SH")
    assert result.row_count == 4
    assert result.symbol_count == 2
    assert manifest_path.exists()
    assert partition_path.exists()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["dataset_id"] == D2_DATASET_ID
    assert manifest["row_count"] == 4
    assert manifest["symbol_count"] == 2
    assert manifest["partitions"][0]["sha256"] == result.preflight.partition_checks[0].actual_sha256
    assert any("300000.SZ" in warning for warning in result.warnings)

    with partition_path.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    assert [(row["trade_date"], row["stock_code"]) for row in rows] == [
        ("2024-01-02", "300001.SZ"),
        ("2024-01-02", "688002.SH"),
        ("2024-01-03", "300001.SZ"),
        ("2024-01-03", "688002.SH"),
    ]
