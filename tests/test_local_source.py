from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.local_source import (
    _build_local_read_usecols_folded,
    _clean_local_requested_columns,
    _dedupe_local_requested_columns,
    _format_missing_local_price_message,
    _filter_local_trade_date_window,
    _local_price_path_candidates,
    _normalize_local_trade_date_order,
    _promote_local_alias_columns,
    _read_local_daily,
    _resolve_local_price_path,
)
from core.exceptions import PriceDataError


pytestmark = pytest.mark.unit


def test_local_price_path_candidates_preserve_preferred_resolution_order(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"

    assert _local_price_path_candidates(local_dir, "AAA.SZ") == [
        local_dir / "prices" / "AAA.SZ.csv",
        local_dir / "AAA.SZ.csv",
        local_dir / "prices" / "AAA_SZ.csv",
        local_dir / "AAA_SZ.csv",
    ]


def test_resolve_local_price_path_prefers_prices_dir_over_root_and_aliases(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True)
    (local_dir / "AAA.SZ.csv").write_text("root", encoding="utf-8")
    (local_dir / "AAA_SZ.csv").write_text("alias_root", encoding="utf-8")
    (prices_dir / "AAA_SZ.csv").write_text("alias_prices", encoding="utf-8")
    preferred = prices_dir / "AAA.SZ.csv"
    preferred.write_text("preferred", encoding="utf-8")

    path = _resolve_local_price_path(local_dir, "AAA.SZ")

    assert path == preferred


def test_resolve_local_price_path_falls_back_to_underscore_alias_when_needed(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True)
    alias_path = local_dir / "AAA_SZ.csv"
    alias_path.write_text("alias_root", encoding="utf-8")

    path = _resolve_local_price_path(local_dir, "AAA.SZ")

    assert path == alias_path


def test_missing_local_price_message_lists_candidate_paths(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"

    message = _format_missing_local_price_message(local_dir, "AAA.SZ")

    assert "AAA.SZ" in message
    assert str(local_dir / "prices" / "AAA.SZ.csv") in message
    assert str(local_dir / "AAA_SZ.csv") in message


def test_read_local_daily_missing_file_reports_candidates(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"

    with pytest.raises(PriceDataError) as exc_info:
        _read_local_daily(
            local_dir,
            "AAA.SZ",
            start_date=None,
            end_date=None,
            columns=["trade_date", "close"],
        )

    text = str(exc_info.value)
    assert "candidates=" in text
    assert "AAA.SZ.csv" in text
    assert "AAA_SZ.csv" in text


def test_clean_local_requested_columns_strips_and_filters_blank_entries() -> None:
    assert _clean_local_requested_columns([" close ", "", None, " ts_code "]) == [
        "close",
        "ts_code",
    ]


def test_dedupe_local_requested_columns_preserves_first_casefolded_occurrence() -> None:
    assert _dedupe_local_requested_columns(["trade_date", "close", "CLOSE", "Volume", "volume"]) == [
        "trade_date",
        "close",
        "Volume",
    ]


def test_build_local_read_usecols_folded_expands_alias_columns_for_csv_reads() -> None:
    assert _build_local_read_usecols_folded(
        ["trade_date", "stock_code", "close", "volume"]
    ) == {
        "trade_date",
        "stock_code",
        "ts_code",
        "close",
        "volume",
        "vol",
    }


def test_promote_local_alias_columns_backfills_from_aliases_or_symbol_code() -> None:
    df = pd.DataFrame({"ts_code": ["AAA.SZ"], "vol": [1000]})

    _promote_local_alias_columns(df, symbol_code="IGNORED.SZ")

    assert df["stock_code"].tolist() == ["AAA.SZ"]
    assert df["volume"].tolist() == [1000]

    fallback_df = pd.DataFrame({"close": [10.0]})

    _promote_local_alias_columns(fallback_df, symbol_code="BBB.SZ")

    assert fallback_df["stock_code"].tolist() == ["BBB.SZ"]
    assert "volume" not in fallback_df.columns


def test_normalize_local_trade_date_order_sorts_and_resets_index() -> None:
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03", "2024-01-02"]),
            "close": [10.6, 10.5],
        },
        index=[9, 3],
    )

    normalized = _normalize_local_trade_date_order(df)

    assert normalized["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]
    assert normalized["close"].tolist() == [10.5, 10.6]
    assert isinstance(normalized.index, pd.RangeIndex)


def test_filter_local_trade_date_window_applies_inclusive_bounds_and_keeps_alignment() -> None:
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-04"]),
            "close": [1.0, 2.0, 4.0],
        },
        index=[9, 3, 7],
    )
    trade_dates = df["trade_date"]

    filtered_df, filtered_dates = _filter_local_trade_date_window(
        df,
        trade_dates,
        start_ts=pd.Timestamp("2024-01-02"),
        end_ts=pd.Timestamp("2024-01-03"),
    )

    assert filtered_df["close"].tolist() == [2.0]
    assert filtered_dates.dt.strftime("%Y%m%d").tolist() == ["20240102"]
    assert filtered_df.index.tolist() == [3]
    assert filtered_dates.index.tolist() == [3]


def test_read_local_daily_supports_alias_columns_and_date_window(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "trade_date": ["20240101", "20240102", "20240103", "20240104"],
            "ts_code": ["AAA.SZ"] * 4,
            "open": [10.0, 10.5, 10.8, 11.0],
            "high": [10.2, 10.7, 11.0, 11.2],
            "low": [9.8, 10.3, 10.6, 10.9],
            "close": [10.1, 10.6, 10.9, 11.1],
            "vol": [1000, 1100, 1200, 1300],
            "extra_col": [1, 2, 3, 4],
        }
    ).to_csv(prices_dir / "AAA.SZ.csv", index=False)

    df = _read_local_daily(
        local_dir,
        "AAA.SZ",
        start_date="20240102",
        end_date="20240103",
        columns=["trade_date", "stock_code", "close", "volume"],
    )

    assert df.columns.tolist() == ["trade_date", "stock_code", "close", "volume"]
    assert df["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]
    assert df["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ"]
    assert df["volume"].tolist() == [1100, 1200]


def test_read_local_daily_dedupes_alias_requests_to_stable_output_columns(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "trade_date": ["20240102", "20240103"],
            "ts_code": ["AAA.SZ", "AAA.SZ"],
            "close": [10.6, 10.9],
            "vol": [1100, 1200],
        }
    ).to_csv(prices_dir / "AAA.SZ.csv", index=False)

    df = _read_local_daily(
        local_dir,
        "AAA.SZ",
        start_date=None,
        end_date=None,
        columns=["close", "vol", "volume", "ts_code", "stock_code"],
    )

    assert df.columns.tolist() == ["trade_date", "close", "volume", "stock_code"]
    assert df["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ"]
    assert df["volume"].tolist() == [1100, 1200]
