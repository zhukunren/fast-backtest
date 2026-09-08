from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import data.akshare_source as akshare_source
import data.timing_readers as timing_readers
from data.akshare_source import (
    _akshare_symbol,
    read_board_index_daily_from_akshare,
    read_index_daily_from_akshare,
)
from tests_support import temporary_env


pytestmark = pytest.mark.unit


def test_akshare_symbol_normalizes_legacy_shenzhen_index_aliases() -> None:
    assert _akshare_symbol("399006.SH") == "sz399006"
    assert _akshare_symbol("sh399006") == "sz399006"
    assert _akshare_symbol("000300.SH") == "sh000300"
    assert _akshare_symbol("000300.CSI") == "sh000300"
    assert _akshare_symbol("csi000300") == "sh000300"


def test_akshare_index_reader_maps_symbol_and_normalizes_chinese_columns(monkeypatch) -> None:
    calls: list[dict[str, str]] = []

    def _read(**kwargs):
        calls.append(kwargs)
        return pd.DataFrame(
            {
                "日期": ["2024-01-03", "2024-01-02"],
                "开盘": [101.0, 100.0],
                "收盘": [102.0, 101.0],
                "最高": [103.0, 102.0],
                "最低": [100.0, 99.0],
                "成交量": [2000, 1000],
            }
        )

    monkeypatch.setattr(
        akshare_source,
        "_load_akshare",
        lambda: SimpleNamespace(
            stock_zh_index_daily_em=_read,
            stock_zh_index_daily=lambda **kwargs: pd.DataFrame(),
        ),
    )

    frame = read_index_daily_from_akshare(
        "399006.SZ",
        start_date="20240102",
        end_date="20240103",
        columns=["trade_date", "close", "volume"],
    )

    assert calls == [
        {"symbol": "sz399006", "start_date": "20240102", "end_date": "20240103"}
    ]
    assert frame["trade_date"].tolist() == [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
    ]
    assert frame["close"].tolist() == [101.0, 102.0]


def test_akshare_index_reader_uses_akshare_sina_fallback(monkeypatch) -> None:
    calls: list[str] = []

    def _em(**kwargs):
        raise RuntimeError("em unavailable")

    def _sina(**kwargs):
        calls.append(kwargs["symbol"])
        return pd.DataFrame({"date": ["2024-01-02"], "close": [100.0]})

    monkeypatch.setattr(
        akshare_source,
        "_load_akshare",
        lambda: SimpleNamespace(
            stock_zh_index_daily_em=_em,
            stock_zh_index_daily=_sina,
        ),
    )

    frame = read_index_daily_from_akshare(
        "000300.SH",
        start_date="20240102",
        end_date="20240102",
        columns=["trade_date", "close"],
    )

    assert calls == ["sh000300"]
    assert frame["close"].tolist() == [100.0]


def test_akshare_index_reader_uses_fallback_when_primary_schema_is_invalid(monkeypatch) -> None:
    calls: list[str] = []

    def _em(**kwargs):
        return pd.DataFrame({"unexpected": [1.0]})

    def _sina(**kwargs):
        calls.append(kwargs["symbol"])
        return pd.DataFrame({"date": ["2024-01-02"], "close": [100.0]})

    monkeypatch.setattr(
        akshare_source,
        "_load_akshare",
        lambda: SimpleNamespace(
            stock_zh_index_daily_em=_em,
            stock_zh_index_daily=_sina,
        ),
    )

    frame = read_index_daily_from_akshare(
        "000300.SH",
        start_date="20240102",
        end_date="20240102",
        columns=["trade_date", "close"],
    )

    assert calls == ["sh000300"]
    assert frame["close"].tolist() == [100.0]


def test_akshare_index_reader_accepts_iso_date_arguments(monkeypatch) -> None:
    calls: list[dict[str, str]] = []

    def _read(**kwargs):
        calls.append(kwargs)
        return pd.DataFrame({"date": ["2024-01-02"], "close": [100.0]})

    monkeypatch.setattr(
        akshare_source,
        "_load_akshare",
        lambda: SimpleNamespace(stock_zh_index_daily_em=_read),
    )

    frame = read_index_daily_from_akshare(
        "000300.SH",
        start_date="2024-01-02",
        end_date="2024-01-02",
        columns=["trade_date", "close"],
    )

    assert calls == [{"symbol": "sh000300", "start_date": "20240102", "end_date": "20240102"}]
    assert frame["trade_date"].tolist() == [pd.Timestamp("2024-01-02")]


def test_timing_reader_prefers_local_index_fixture(monkeypatch, tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True)
    pd.DataFrame(
        {
            "trade_date": ["20240102"],
            "stock_code": ["399006.SZ"],
            "close": [100.0],
        }
    ).to_csv(prices_dir / "399006.SZ.csv", index=False)
    monkeypatch.setattr(
        akshare_source,
        "read_index_daily_from_akshare",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("AkShare called")),
    )

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        frame = timing_readers.read_index_for_timing(
            "399006.SZ",
            pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"])}),
            start_date="20240102",
            end_date="20240102",
            columns=["trade_date", "close"],
            cfg=None,
        )

    assert frame["close"].tolist() == [100.0]


def test_timing_reader_finds_akshare_prefixed_local_index_fixture(monkeypatch, tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True)
    pd.DataFrame(
        {
            "trade_date": ["20240102"],
            "close": [101.0],
        }
    ).to_csv(prices_dir / "sz399006.csv", index=False)
    monkeypatch.setattr(
        akshare_source,
        "read_index_daily_from_akshare",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("AkShare called")),
    )

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        frame = timing_readers.read_index_for_timing(
            "399006.SH",
            pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"])}),
            start_date="20240102",
            end_date="20240102",
            columns=["trade_date", "close"],
            cfg=None,
        )

    assert frame["close"].tolist() == [101.0]


def test_timing_reader_drops_unsupported_akshare_index_amount(monkeypatch) -> None:
    seen: dict[str, object] = {}

    def _read(*args, **kwargs):
        seen.update(kwargs)
        return pd.DataFrame({"date": ["2024-01-02"], "close": [100.0]})

    monkeypatch.setattr(timing_readers, "_get_local_data_dir", lambda: None)
    monkeypatch.setattr(akshare_source, "read_index_daily_from_akshare", _read)

    frame = timing_readers.read_index_for_timing(
        "399006.SZ",
        pd.DataFrame({"trade_date": [pd.Timestamp("2024-01-02")]}),
        start_date="20240102",
        end_date="20240102",
        columns=["trade_date", "close", "amount", "high"],
        cfg=None,
    )

    assert seen["columns"] == ["trade_date", "close", "high"]
    assert frame["close"].tolist() == [100.0]


def test_board_index_reader_resolves_ths_code_with_akshare(monkeypatch) -> None:
    calls: list[dict[str, str]] = []

    def _catalog():
        return pd.DataFrame({"name": ["新能源"], "code": ["881270"]})

    def _read(**kwargs):
        calls.append(kwargs)
        return pd.DataFrame(
            {
                "日期": ["2024-01-02"],
                "开盘价": [100.0],
                "最高价": [102.0],
                "最低价": [99.0],
                "收盘价": [101.0],
                "成交量": [1000.0],
            }
        )

    monkeypatch.setattr(
        akshare_source,
        "_load_akshare",
        lambda: SimpleNamespace(
            stock_board_industry_name_ths=_catalog,
            stock_board_concept_name_ths=lambda: pd.DataFrame(),
            stock_board_industry_index_ths=_read,
        ),
    )

    frame = read_board_index_daily_from_akshare(
        "881270.TI",
        start_date="2024-01-02",
        end_date="2024-01-02",
        columns=["trade_date", "close", "volume"],
    )

    assert calls == [{"symbol": "新能源", "start_date": "20240102", "end_date": "20240102"}]
    assert frame["close"].tolist() == [101.0]


def test_board_timing_reader_uses_akshare_instead_of_mysql(monkeypatch) -> None:
    seen: list[tuple[object, dict[str, object]]] = []

    def _read(code, **kwargs):
        seen.append((code, kwargs))
        return pd.DataFrame(
            {
                "trade_date": [pd.Timestamp("2024-01-02")],
                "close": [101.0],
            }
        )

    monkeypatch.setattr(akshare_source, "read_board_index_daily_from_akshare", _read)
    monkeypatch.setattr(
        timing_readers,
        "_get_local_data_dir",
        lambda: None,
    )

    frame = timing_readers.read_board_index_for_timing(
        "881270.TI",
        pd.DataFrame({"trade_date": [pd.Timestamp("2024-01-02")]}),
        start_date=None,
        end_date=None,
        columns=["trade_date", "close"],
        cfg=None,
    )

    assert seen == [
        (
            "881270.TI",
            {
                "start_date": "20240102",
                "end_date": "20240102",
                "columns": ["trade_date", "close"],
            },
        )
    ]
    assert frame["close"].tolist() == [101.0]


def test_board_timing_reader_prefers_local_fixture(monkeypatch, tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True)
    pd.DataFrame(
        {"trade_date": ["20240102"], "close": [99.0]}
    ).to_csv(prices_dir / "ti881270.csv", index=False)
    monkeypatch.setattr(
        akshare_source,
        "read_board_index_daily_from_akshare",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("AkShare called")),
    )

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        frame = timing_readers.read_board_index_for_timing(
            "881270.TI",
            pd.DataFrame({"trade_date": [pd.Timestamp("2024-01-02")]}),
            start_date="20240102",
            end_date="20240102",
            columns=["trade_date", "close"],
            cfg=None,
        )

    assert frame["close"].tolist() == [99.0]
