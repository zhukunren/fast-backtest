import pandas as pd
import pytest

from tools._support.data.panel_build_outputs import verify_panel_parquet, write_panel_manifest
from tools._support.data.panel_build_stats import VerifyStats

pytestmark = pytest.mark.unit


def test_manifest_source_identity_does_not_depend_on_output_path(tmp_path) -> None:
    stats = VerifyStats(
        rows=1,
        stocks=1,
        min_trade_date="2024-01-02",
        max_trade_date="2024-01-02",
        duplicate_keys=0,
        columns=["trade_date", "stock_code", "close"],
        symbol_coverage=[],
        incomplete_ohlcv={"policy": "drop_warn"},
    )
    manifests = []
    for name in ("first", "second"):
        output = tmp_path / name / "stock_daily.parquet"
        output.parent.mkdir(parents=True)
        output.write_bytes(b"same content")
        manifests.append(
            write_panel_manifest(
                manifest_path=output.with_suffix(".manifest.json"),
                source_name="daily_prices",
                output=output,
                columns=stats.columns,
                stats=stats,
                incomplete_ohlcv=stats.incomplete_ohlcv,
            )
        )

    assert manifests[0]["source_config_hash"] == manifests[1]["source_config_hash"]
    assert manifests[0]["dataset_id"] == manifests[1]["dataset_id"]
    assert manifests[0]["canonical_manifest_sha256"] == manifests[1]["canonical_manifest_sha256"]


def test_verify_panel_parquet_reports_stats(tmp_path) -> None:
    path = tmp_path / "stock_daily.parquet"
    pd.DataFrame(
        {
            "trade_date": ["20240102", "20240103", "20240102"],
            "stock_code": ["000001.SZ", "000001.SZ", "600000.SH"],
            "open": [10.0, 10.1, 8.0],
            "high": [10.5, 10.6, 8.5],
            "low": [9.8, 9.9, 7.8],
            "close": [10.2, 10.3, 8.2],
            "volume": [1234.0, 1235.0, 2234.0],
        }
    ).to_parquet(path, index=False)

    stats = verify_panel_parquet(path)

    assert stats.rows == 3
    assert stats.stocks == 2
    assert stats.min_trade_date == "2024-01-02"
    assert stats.max_trade_date == "2024-01-03"
    assert stats.duplicate_keys == 0
    assert stats.symbol_coverage[0]["stock_code"] == "000001.SZ"
