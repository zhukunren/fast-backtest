from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from core.data_quality import (
    audit_panel_manifest_payload,
    check_point_in_time_frame,
    check_price_frame_quality,
)
from core.pit_data_quality import check_pit_dataset_frame
from core.data_quality import write_data_quality_report


pytestmark = pytest.mark.unit


def test_check_price_frame_quality_accepts_clean_price_frame() -> None:
    report = check_price_frame_quality(
        pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "stock_code": ["AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.2],
                "high": [10.5, 10.4],
                "low": [9.9, 10.0],
                "close": [10.1, 10.3],
                "volume": [1000.0, 1100.0],
            }
        ),
        source="unit",
    )

    assert report.ok is True
    assert report.to_dict()["issues"] == []


def test_check_price_frame_quality_reports_order_duplicates_and_ohlc_errors() -> None:
    report = check_price_frame_quality(
        pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-03", "2024-01-02", "2024-01-02"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.2, 10.3],
                "high": [9.5, 10.4, 10.5],
                "low": [9.9, 10.0, 10.1],
                "close": [10.1, 10.3, 10.4],
                "volume": [1000.0, -1.0, 1100.0],
            }
        ),
        source="unit",
    )
    codes = {issue.code for issue in report.issues}

    assert report.ok is False
    assert "trade_date_not_sorted" in codes
    assert "duplicate_trade_date" in codes
    assert "ohlc_inconsistent" in codes
    assert "volume_missing_or_negative" in codes


def test_write_data_quality_report_writes_json(tmp_path: Path) -> None:
    report = check_price_frame_quality(pd.DataFrame(), source="empty")
    path = write_data_quality_report(tmp_path / "dq" / "report.json", report)

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["artifact_type"] == "data_quality_report"
    assert payload["ok"] is False
    assert payload["issues"][0]["code"] == "empty_frame"


def test_check_point_in_time_frame_rejects_future_available_at() -> None:
    report = check_point_in_time_frame(
        pd.DataFrame(
            {
                "trade_date": ["20240102", "20240103"],
                "available_at": ["20240102", "20240104"],
                "stock_code": ["AAA.SZ", "AAA.SZ"],
            }
        ),
        source="pit",
    )

    assert report.ok is False
    assert any(issue.code == "future_available_at" for issue in report.issues)


def test_check_pit_dataset_frame_accepts_revisions_and_open_intervals() -> None:
    report = check_pit_dataset_frame(
        pd.DataFrame(
            {
                "stock_code": ["AAA.SZ", "AAA.SZ"],
                "effective_from": ["2024-01-01", "2024-01-01"],
                "effective_to": ["2024-01-31", "2024-01-31"],
                "available_at": ["2024-01-02", "2024-01-05"],
                "industry": ["old", "new"],
            }
        ),
        source="industry",
    )

    assert report.ok is True
    assert not report.issues


def test_check_pit_dataset_frame_reports_order_duplicate_interval_and_future_errors() -> None:
    frame = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ"],
            "effective_from": ["2024-01-05", "2024-01-02", "2024-01-03"],
            "effective_to": ["2024-01-01", "2024-01-04", "2024-01-03"],
            "available_at": ["2024-01-06", "2024-01-02", "2024-01-04"],
            "trade_date": ["2024-01-05", "2024-01-02", "2024-01-03"],
            "industry": ["bad", "ok", "future"],
        }
    )
    duplicated = pd.concat([frame, frame.iloc[[1]]], ignore_index=True)

    report = check_pit_dataset_frame(
        duplicated,
        source="industry",
        trade_date_col="trade_date",
    )
    codes = {issue.code for issue in report.issues}

    assert report.ok is False
    assert {"pit_rows_not_sorted", "duplicate_pit_key", "invalid_effective_interval", "future_available_at"} <= codes


def test_audit_panel_manifest_payload_checks_hash_and_symbol_coverage_warnings() -> None:
    report = audit_panel_manifest_payload(
        {
            "format": "parquet",
            "schema_version": 3,
            "created_at_utc": "2026-01-01T00:00:00+00:00",
            "source": "unit",
            "source_config": {"source": "unit"},
            "output": "panel.parquet",
            "rows": 3,
            "stocks": 1,
            "min_trade_date": "2024-01-02",
            "max_trade_date": "2024-01-03",
            "duplicate_keys": 0,
            "columns": ["trade_date", "stock_code", "open", "high", "low", "close"],
        },
        source="manifest",
    )
    codes = {issue.code for issue in report.issues}

    assert report.ok is True
    assert "manifest_missing_file_sha256" in codes
    assert "manifest_missing_symbol_coverage" in codes
