from __future__ import annotations

import pytest

from tools.check_summary_table_indexes import evaluate_summary_table_indexes


pytestmark = pytest.mark.unit


def test_summary_table_index_check_accepts_primary_key_and_trade_date_index() -> None:
    payload = evaluate_summary_table_indexes(
        {
            "PRIMARY": ("stock_code", "trade_date"),
            "idx_trade_date_stock_code": ("trade_date", "stock_code"),
        },
        table_name="stock_daily_all",
    )

    assert payload["ok"] is True
    assert payload["missing"] == []


def test_summary_table_index_check_reports_missing_trade_date_prefix() -> None:
    payload = evaluate_summary_table_indexes(
        {
            "PRIMARY": ("stock_code", "trade_date"),
        },
        table_name="stock_daily_all",
    )

    assert payload["ok"] is False
    assert payload["missing"][0]["columns"] == ["trade_date", "stock_code"]
    assert "ADD INDEX" in payload["missing"][0]["ddl"]
