from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from core.exceptions import ConfigurationError, DataSourceError, DataValidationError, PriceDataError
from data import market_panel


pytestmark = pytest.mark.unit


def _cfg(tmp_path: Path, **panel_values) -> SimpleNamespace:
    panel = {
        "source": "parquet",
        "table": "stock_daily_all",
        "path": "panel.parquet",
        "batch_codes": 0,
        "read_workers": 1,
        **panel_values,
    }
    return SimpleNamespace(
        repo_root=tmp_path,
        mysql=SimpleNamespace(stock_db="stock"),
        panel=SimpleNamespace(**panel),
        paths=SimpleNamespace(repo_root=tmp_path),
    )


def _manifest(panel_path: Path, **changes: object) -> Path:
    payload = {
        "rows": 2,
        "stocks": 2,
        "duplicate_keys": 0,
        "columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        "min_trade_date": "2024-01-02",
        "max_trade_date": "2024-01-03",
        **changes,
    }
    path = market_panel._panel_manifest_path(panel_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _raw_panel(code: str = "AAA.SZ", date: str = "20240102") -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": [date],
            "stock_code": [code],
            "open": [10.0],
            "high": [11.0],
            "low": [9.0],
            "close": [10.5],
            "volume": [100.0],
        }
    )


def test_panel_env_helpers_cover_defaults_and_clamps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in (
        "PRICE_PANEL_SOURCE",
        "PRICE_PANEL_TABLE",
        "PRICE_PANEL_PATH",
        "PRICE_PANEL_BATCH_CODES",
        "PRICE_PANEL_READ_WORKERS",
    ):
        monkeypatch.delenv(name, raising=False)
    assert market_panel.panel_source_from_env() == market_panel.PANEL_SOURCE_PARQUET
    assert market_panel.summary_table_from_env("fallback") == "fallback"
    assert market_panel.panel_path_from_env("fallback.parquet") == "fallback.parquet"
    assert market_panel.panel_batch_codes_from_env(4) == 4
    assert market_panel.panel_read_workers_from_env(0) == 1

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    monkeypatch.setenv("PRICE_PANEL_TABLE", " custom_table ")
    monkeypatch.setenv("PRICE_PANEL_PATH", " custom.parquet ")
    monkeypatch.setenv("PRICE_PANEL_BATCH_CODES", "-2")
    monkeypatch.setenv("PRICE_PANEL_READ_WORKERS", "0")
    assert market_panel.panel_source_from_env() == market_panel.PANEL_SOURCE_SUMMARY_TABLE
    assert market_panel.summary_table_from_env() == "custom_table"
    assert market_panel.panel_path_from_env() == "custom.parquet"
    assert market_panel.panel_batch_codes_from_env() == 0
    assert market_panel.panel_read_workers_from_env() == 1


def test_panel_input_helpers_normalize_deduplicate_chunk_and_validate_cfg() -> None:
    loaded = object()
    assert market_panel._resolve_cfg(cfg=loaded) is loaded
    assert market_panel._resolve_cfg(cfg=None, config_loader=lambda: loaded) is loaded
    with pytest.raises(ConfigurationError, match="显式传入 cfg"):
        market_panel._resolve_cfg(cfg=None)

    assert market_panel._clean_stock_codes([" aaa.sz ", "", "AAA.SZ", None, "bbb.sh"]) == [
        "AAA.SZ",
        "BBB.SH",
    ]
    assert market_panel._normalize_requested_columns(["ts_code", " amount ", "AMOUNT", ""]) == [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
    ]
    assert list(market_panel._chunk_codes(["A", "B", "C"], 0)) == [["A", "B", "C"]]
    assert list(market_panel._chunk_codes(["A", "B", "C"], 2)) == [["A", "B"], ["C"]]


def test_panel_query_and_column_contract_support_volume_alias_and_dates() -> None:
    query, params = market_panel._build_panel_query(
        table_name="stock_daily_all",
        columns=["trade_date", "stock_code", "volume"],
        has_volume=False,
        start_date="20240102",
        end_date="20240103",
    )
    assert "`vol` AS `volume`" in query
    assert "ORDER BY `stock_code`, `trade_date`" in query
    assert params == {"start_date": "20240102", "end_excl": "20240104"}

    columns, has_volume = market_panel._available_panel_columns(
        requested_columns=["trade_date", "stock_code", "volume"],
        table_columns={"trade_date", "stock_code", "vol"},
    )
    assert columns == ["trade_date", "stock_code", "volume"]
    assert has_volume is False
    assert market_panel._available_panel_columns(
        requested_columns=["volume"], table_columns={"volume"}
    ) == (["volume"], True)
    with pytest.raises(DataValidationError, match="缺少请求列"):
        market_panel._available_panel_columns(
            requested_columns=["close"], table_columns={"trade_date"}
        )


def test_table_columns_and_summary_reader_cover_empty_sequential_and_parallel(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    class _Rows:
        def fetchall(self):
            return [("Trade_Date",), ("stock_code",)]

    class _Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def execute(self, *_args, **_kwargs):
            return _Rows()

    class _Engine:
        def connect(self):
            return _Connection()

    assert market_panel._table_columns(
        _Engine(), db_name="stock", table_name="stock_daily_all"
    ) == {"trade_date", "stock_code"}

    cfg = _cfg(tmp_path)
    assert market_panel.read_price_panel_from_summary_table([], cfg=cfg).empty
    with pytest.raises(DataSourceError, match="stock_db"):
        market_panel.read_price_panel_from_summary_table(
            ["AAA.SZ"], cfg=SimpleNamespace(mysql=SimpleNamespace(stock_db=""), panel=cfg.panel)
        )

    monkeypatch.setattr(market_panel, "_get_mysql_engine", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(
        market_panel,
        "_table_columns",
        lambda *_args, **_kwargs: {"trade_date", "stock_code", "open", "high", "low", "close", "volume"},
    )
    calls: list[list[str]] = []

    def _read_sql(_stmt, *, con, params):
        _ = con
        codes = list(params["stock_codes"])
        calls.append(codes)
        return pd.concat([_raw_panel(code) for code in codes], ignore_index=True)

    monkeypatch.setattr(pd, "read_sql", _read_sql)
    sequential = market_panel.read_price_panel_from_summary_table(
        ["BBB.SZ", "AAA.SZ"], batch_codes=0, cfg=cfg
    )
    assert calls == [["BBB.SZ", "AAA.SZ"]]
    assert sequential["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ"]

    calls.clear()
    parallel_cfg = _cfg(tmp_path, read_workers=2, batch_codes=1)
    parallel = market_panel.read_price_panel_from_summary_table(
        ["BBB.SZ", "AAA.SZ"], batch_codes=1, cfg=parallel_cfg
    )
    assert sorted(calls) == [["AAA.SZ"], ["BBB.SZ"]]
    assert parallel["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ"]

    monkeypatch.setattr(market_panel, "_table_columns", lambda *_args, **_kwargs: set())
    with pytest.raises(PriceDataError, match="不存在或没有列"):
        market_panel.read_price_panel_from_summary_table(["AAA.SZ"], cfg=cfg)


def test_panel_normalization_rejects_bad_keys_and_handles_aliases_and_empty_rows() -> None:
    assert market_panel._normalize_panel_frame(pd.DataFrame()).empty
    with pytest.raises(DataValidationError, match="缺少列"):
        market_panel._normalize_panel_frame(pd.DataFrame({"close": [1.0]}))
    with pytest.raises(DataValidationError, match="trade_date 无法解析"):
        market_panel._normalize_panel_frame(
            pd.DataFrame({"trade_date": ["bad"], "stock_code": ["AAA.SZ"]})
        )

    aliased = market_panel._normalize_panel_frame(
        pd.DataFrame(
            {
                "trade_date": ["20240102"],
                "ts_code": ["aaa.sz"],
                "close": ["10.5"],
                "vol": ["100"],
            }
        )
    )
    assert aliased[["stock_code", "volume"]].to_dict(orient="records") == [
        {"stock_code": "AAA.SZ", "volume": 100}
    ]
    with pytest.raises(DataValidationError, match="all required OHLCV rows are incomplete"):
        market_panel._normalize_panel_frame(
            pd.DataFrame(
                {
                    "trade_date": ["20240102"],
                    "stock_code": ["AAA.SZ"],
                    "open": [None],
                    "high": [11.0],
                    "low": [9.0],
                    "close": [10.0],
                    "volume": [100.0],
                }
            )
        )


def test_panel_normalization_fast_path_keeps_canonical_codes_and_fallback_normalizes_values() -> None:
    canonical = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "close": [10.0, 10.5],
        }
    )
    normalized = market_panel._normalize_panel_frame(canonical, copy_frame=False)
    assert normalized["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ"]
    assert normalized.attrs[market_panel._PANEL_SORTED_ATTR] is True

    dirty = pd.DataFrame(
        {
            "trade_date": ["20240103", "20240102"],
            "stock_code": [" aaa.sz ", "AAA.SZ"],
            "close": [10.5, 10.0],
        }
    )
    cleaned = market_panel._normalize_panel_frame(dirty)
    assert cleaned["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ"]
    assert cleaned["trade_date"].tolist() == [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"duplicate_keys": 1}, "重复主键"),
        ({"rows": 0}, "行数/股票数无效"),
        ({"stocks": 0}, "行数/股票数无效"),
        ({"columns": ["trade_date", "stock_code"]}, "缺少请求列"),
        ({"min_trade_date": "2024-01-03"}, "起始日期不足"),
        ({"max_trade_date": "2024-01-01"}, "已过期"),
    ],
)
def test_panel_manifest_validation_fails_closed(
    tmp_path: Path,
    changes: dict[str, object],
    message: str,
) -> None:
    panel_path = tmp_path / "panel.parquet"
    panel_path.touch()
    _manifest(panel_path, **changes)
    with pytest.raises(DataValidationError, match=message):
        market_panel._validate_panel_manifest(
            panel_path,
            start_date="20240102",
            end_date="20240103",
            required_columns=list(market_panel._BASE_PANEL_COLUMNS),
        )


def test_panel_manifest_loader_and_path_resolution_classify_corruption(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = _cfg(tmp_path)
    absolute = tmp_path / "absolute.parquet"
    assert market_panel._resolve_panel_path(absolute, cfg=cfg) == absolute
    assert market_panel._resolve_panel_path("relative.parquet", cfg=cfg) == (
        tmp_path / "relative.parquet"
    ).resolve()
    cfg_without_root = SimpleNamespace(panel=cfg.panel, paths=SimpleNamespace(repo_root=tmp_path))
    assert market_panel._resolve_panel_path("nested.parquet", cfg=cfg_without_root) == (
        tmp_path / "nested.parquet"
    ).resolve()

    panel_path = tmp_path / "panel.parquet"
    manifest_path = market_panel._panel_manifest_path(panel_path)
    assert market_panel._load_panel_manifest(panel_path) is None
    manifest_path.write_text("not-json", encoding="utf-8")
    with pytest.raises(DataValidationError, match="无法读取"):
        market_panel._load_panel_manifest(panel_path)
    manifest_path.write_text("[]", encoding="utf-8")
    with pytest.raises(DataValidationError, match="格式无效"):
        market_panel._load_panel_manifest(panel_path)


def test_panel_filter_and_pandas_fallback_cover_empty_dates_alias_and_failures(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    empty = pd.DataFrame(columns=["trade_date", "stock_code"])
    assert market_panel._filter_panel_frame(
        empty, stock_codes=[], start_date=None, end_date=None
    ) is empty
    panel = pd.concat(
        [_raw_panel("AAA.SZ", "20240102"), _raw_panel("BBB.SZ", "20240103")],
        ignore_index=True,
    )
    panel["trade_date"] = pd.to_datetime(panel["trade_date"])
    filtered = market_panel._filter_panel_frame(
        panel,
        stock_codes=["BBB.SZ"],
        start_date="20240103",
        end_date="20240103",
    )
    assert filtered["stock_code"].tolist() == ["BBB.SZ"]

    calls: list[list[str]] = []

    def _read_parquet(_path, *, columns):
        calls.append(columns)
        if "volume" in columns:
            raise ValueError("missing volume")
        return pd.DataFrame({column: [] for column in columns})

    monkeypatch.setattr(pd, "read_parquet", _read_parquet)
    out = market_panel._read_parquet_with_pandas(
        panel_path=tmp_path / "panel.parquet",
        columns=["trade_date", "stock_code", "volume"],
    )
    assert out.empty
    assert calls[-1] == ["trade_date", "stock_code", "vol"]

    monkeypatch.setattr(pd, "read_parquet", lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("bad")))
    with pytest.raises(DataValidationError, match="缺少请求列或无法读取"):
        market_panel._read_parquet_with_pandas(
            panel_path=tmp_path / "panel.parquet", columns=["trade_date"]
        )
    with pytest.raises(DataValidationError, match="缺少请求列或无法读取"):
        market_panel._read_parquet_with_pandas(
            panel_path=tmp_path / "panel.parquet", columns=["trade_date", "volume"]
        )


def test_panel_source_dispatch_and_preload_facades(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    cfg = _cfg(tmp_path)
    calls: list[str] = []
    monkeypatch.setattr(
        market_panel,
        "read_price_panel_from_parquet",
        lambda *_args, **_kwargs: calls.append("parquet") or _raw_panel(),
    )
    monkeypatch.setattr(
        market_panel,
        "read_price_panel_from_summary_table",
        lambda *_args, **_kwargs: calls.append("summary") or _raw_panel(),
    )
    assert not market_panel.read_price_panel(["AAA.SZ"], source="parquet", cfg=cfg).empty
    assert calls == ["parquet"]
    calls.clear()
    assert not market_panel.read_price_panel(["AAA.SZ"], source="auto", cfg=cfg).empty
    assert calls == ["summary"]
    calls.clear()
    existing = tmp_path / "panel.parquet"
    existing.touch()
    assert not market_panel.read_price_panel(
        ["AAA.SZ"], source="auto", path=existing, cfg=cfg
    ).empty
    assert calls == ["parquet"]
    calls.clear()
    assert not market_panel.read_price_panel(
        ["AAA.SZ"], source="summary_table", cfg=cfg
    ).empty
    assert calls == ["summary"]
    with pytest.raises(DataValidationError, match="must be one of"):
        market_panel.read_price_panel(["AAA.SZ"], source="off", cfg=cfg)

    monkeypatch.setattr(market_panel, "read_price_panel", lambda *_args, **_kwargs: _raw_panel())
    result = market_panel.preload_panel_ohlcv_result(["AAA.SZ"], cfg=cfg)
    assert list(result.frames_by_stock) == ["AAA.SZ"]
    assert set(result.stage_timings_sec or {}) == {
        "panel_read_price_panel",
        "panel_split_by_stock",
    }
    frames = market_panel.preload_panel_ohlcv_frames(["AAA.SZ"], cfg=cfg)
    assert list(frames) == ["AAA.SZ"]


def test_split_panel_rejects_missing_keys_and_skips_blank_codes() -> None:
    assert market_panel.split_panel_by_stock(pd.DataFrame()) == {}
    assert market_panel.split_panel_by_stock(None) == {}
    with pytest.raises(DataValidationError, match="stock_code/trade_date"):
        market_panel.split_panel_by_stock(pd.DataFrame({"stock_code": ["AAA.SZ"]}))
    normalized = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-02"]),
            "stock_code": ["", "AAA.SZ"],
        }
    )
    assert list(market_panel.split_panel_by_stock(normalized, assume_normalized=True)) == ["AAA.SZ"]
