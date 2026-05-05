from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from core.data_quality import check_price_frame_quality, write_data_quality_report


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
