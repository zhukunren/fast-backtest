from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from core.exceptions import ConfigurationError, DataValidationError
from data import market_panel, resolve_panel_path
from data.catalog_paths import validate_sidecar_bundle
from data.panel_contract import PANEL_CONTRACT, PANEL_SORTED_ATTR

pytestmark = pytest.mark.unit


def _cfg(tmp_path: Path, **panel_values) -> SimpleNamespace:
    panel = {"source": "parquet", "path": "panel.parquet", **panel_values}
    return SimpleNamespace(
        repo_root=tmp_path, panel=SimpleNamespace(**panel), paths=SimpleNamespace(repo_root=tmp_path)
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
    path = PANEL_CONTRACT.manifest_path(panel_path)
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


def test_panel_env_helpers_cover_defaults_and_clamps(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("PRICE_PANEL_SOURCE", "PRICE_PANEL_PATH"):
        monkeypatch.delenv(name, raising=False)
    assert market_panel.panel_source_from_env() == market_panel.PANEL_SOURCE_PARQUET
    assert market_panel.panel_path_from_env("fallback.parquet") == "fallback.parquet"

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "auto")
    monkeypatch.setenv("PRICE_PANEL_PATH", " custom.parquet ")
    with pytest.raises(DataValidationError, match="only supports parquet"):
        market_panel.panel_source_from_env()
    assert market_panel.panel_path_from_env() == "custom.parquet"


def test_panel_input_helpers_normalize_deduplicate_chunk_and_validate_cfg() -> None:
    loaded = object()
    assert market_panel._resolve_cfg(cfg=loaded) is loaded
    assert market_panel._resolve_cfg(cfg=None, config_loader=lambda: loaded) is loaded
    with pytest.raises(ConfigurationError, match="显式传入 cfg"):
        market_panel._resolve_cfg(cfg=None)

    assert PANEL_CONTRACT.clean_stock_codes([" aaa.sz ", "", "AAA.SZ", None, "bbb.sh"]) == ["AAA.SZ", "BBB.SH"]
    assert PANEL_CONTRACT.normalize_requested_columns(["ts_code", " amount ", "AMOUNT", ""]) == [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
    ]


def test_latest_panel_trade_date_reads_manifest_max_trade_date(tmp_path: Path) -> None:
    panel_path = tmp_path / "panel.parquet"
    panel_path.touch()
    _manifest(panel_path, max_trade_date="2024-01-18")

    assert market_panel.latest_panel_trade_date(cfg=_cfg(tmp_path), path=panel_path) == "20240118"


def test_stock_history_keeps_manifest_identity_for_an_empty_symbol_window(tmp_path: Path):
    from data import read_stock_price_history

    path = tmp_path / "panel.parquet"
    _raw_panel().to_parquet(path)
    _manifest(path, price_adjustment="none", canonical_manifest_sha256="a" * 64)
    prices, source = read_stock_price_history("MISSING.SZ", "2024-01-02", "2024-01-03", cfg=_cfg(tmp_path))
    assert prices.empty
    assert source.price_adjustment == "none"
    assert source.max_trade_date == "2024-01-03"
    assert source.manifest_sha256 == "a" * 64


def test_latest_panel_trade_date_rejects_missing_or_invalid_max_trade_date(tmp_path: Path):
    panel_path = tmp_path / "panel.parquet"
    panel_path.touch()

    with pytest.raises(DataValidationError, match="缺少 manifest"):
        market_panel.latest_panel_trade_date(cfg=_cfg(tmp_path), path=panel_path)

    _manifest(panel_path, max_trade_date=None)
    with pytest.raises(DataValidationError, match="max_trade_date"):
        market_panel.latest_panel_trade_date(cfg=_cfg(tmp_path), path=panel_path)


def test_sidecar_bundle_validation_rejects_missing_and_tampered_files(tmp_path: Path) -> None:
    panel_path = tmp_path / "panel.parquet"
    panel_path.touch()
    sidecars = {
        "stock_basic": (tmp_path / "stock_basic.csv", "stock_code,stock_name\nAAA.SZ,AAA\n"),
        "trade_calendar": (tmp_path / "trade_calendar.csv", "cal_date,is_open\n20240102,1\n"),
    }
    records = {}
    for name, (path, content) in sidecars.items():
        path.write_text(content, encoding="utf-8")
        records[name] = {"file": path.name, "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "rows": 1}
    _manifest(panel_path, schema_version=3, sidecars=records)

    validate_sidecar_bundle(cfg=_cfg(tmp_path))
    assert market_panel.latest_panel_trade_date(cfg=_cfg(tmp_path), path=panel_path) == "20240103"

    sidecars["trade_calendar"][0].write_text("cal_date,is_open\n20240103,1\n", encoding="utf-8")
    with pytest.raises(DataValidationError, match="sidecar hash 不匹配"):
        validate_sidecar_bundle(cfg=_cfg(tmp_path))
    with pytest.raises(DataValidationError, match="sidecar hash 不匹配"):
        market_panel.latest_panel_trade_date(cfg=_cfg(tmp_path, path="other/read.parquet"), path=panel_path)

    sidecars["trade_calendar"][0].unlink()
    with pytest.raises(DataValidationError, match="sidecar 不存在"):
        validate_sidecar_bundle(cfg=_cfg(tmp_path))


def test_panel_normalization_rejects_bad_keys_and_handles_aliases_and_empty_rows() -> None:
    assert PANEL_CONTRACT.normalize_frame(pd.DataFrame()).empty
    with pytest.raises(DataValidationError, match="缺少列"):
        PANEL_CONTRACT.normalize_frame(pd.DataFrame({"close": [1.0]}))
    with pytest.raises(DataValidationError, match="trade_date 无法解析"):
        PANEL_CONTRACT.normalize_frame(pd.DataFrame({"trade_date": ["bad"], "stock_code": ["AAA.SZ"]}))

    aliased = PANEL_CONTRACT.normalize_frame(
        pd.DataFrame({"trade_date": ["20240102"], "ts_code": ["aaa.sz"], "close": ["10.5"], "vol": ["100"]})
    )
    assert aliased[["stock_code", "volume"]].to_dict(orient="records") == [{"stock_code": "AAA.SZ", "volume": 100}]
    with pytest.raises(DataValidationError, match="all required OHLCV rows are incomplete"):
        PANEL_CONTRACT.normalize_frame(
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
    normalized = PANEL_CONTRACT.normalize_frame(canonical, copy_frame=False)
    assert normalized["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ"]
    assert normalized.attrs[PANEL_SORTED_ATTR] is True

    dirty = pd.DataFrame(
        {"trade_date": ["20240103", "20240102"], "stock_code": [" aaa.sz ", "AAA.SZ"], "close": [10.5, 10.0]}
    )
    cleaned = PANEL_CONTRACT.normalize_frame(dirty)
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
def test_panel_manifest_validation_fails_closed(tmp_path: Path, changes: dict[str, object], message: str) -> None:
    panel_path = tmp_path / "panel.parquet"
    panel_path.touch()
    _manifest(panel_path, **changes)
    with pytest.raises(DataValidationError, match=message):
        PANEL_CONTRACT.validate_manifest(
            panel_path,
            start_date="20240102",
            end_date="20240103",
            required_columns=list(market_panel._BASE_PANEL_COLUMNS),
        )


def test_panel_manifest_loader_and_path_resolution_classify_corruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _cfg(tmp_path)
    absolute = tmp_path / "absolute.parquet"
    assert resolve_panel_path(None, cfg=cfg) == (tmp_path / "panel.parquet").resolve()
    assert resolve_panel_path(absolute, cfg=cfg) == absolute
    assert resolve_panel_path("relative.parquet", cfg=cfg) == (tmp_path / "relative.parquet").resolve()
    cfg_without_root = SimpleNamespace(panel=cfg.panel, paths=SimpleNamespace(repo_root=tmp_path))
    assert resolve_panel_path("nested.parquet", cfg=cfg_without_root) == (tmp_path / "nested.parquet").resolve()

    panel_path = tmp_path / "panel.parquet"
    manifest_path = PANEL_CONTRACT.manifest_path(panel_path)
    assert PANEL_CONTRACT.load_manifest(panel_path) is None
    manifest_path.write_text("not-json", encoding="utf-8")
    with pytest.raises(DataValidationError, match="无法读取"):
        PANEL_CONTRACT.load_manifest(panel_path)
    manifest_path.write_text("[]", encoding="utf-8")
    with pytest.raises(DataValidationError, match="格式无效"):
        PANEL_CONTRACT.load_manifest(panel_path)


def test_panel_filter_and_pandas_fallback_cover_empty_dates_alias_and_failures(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    empty = pd.DataFrame(columns=["trade_date", "stock_code"])
    assert PANEL_CONTRACT.filter_frame(empty, stock_codes=[], start_date=None, end_date=None) is empty
    panel = pd.concat([_raw_panel("AAA.SZ", "20240102"), _raw_panel("BBB.SZ", "20240103")], ignore_index=True)
    panel["trade_date"] = pd.to_datetime(panel["trade_date"])
    filtered = PANEL_CONTRACT.filter_frame(panel, stock_codes=["BBB.SZ"], start_date="20240103", end_date="20240103")
    assert filtered["stock_code"].tolist() == ["BBB.SZ"]

    calls: list[list[str]] = []

    def _read_parquet(_path, *, columns):
        calls.append(columns)
        if "volume" in columns:
            raise ValueError("missing volume")
        return pd.DataFrame({column: [] for column in columns})

    monkeypatch.setattr(pd, "read_parquet", _read_parquet)
    out = market_panel._read_parquet_with_pandas(
        panel_path=tmp_path / "panel.parquet", columns=["trade_date", "stock_code", "volume"]
    )
    assert out.empty
    assert calls[-1] == ["trade_date", "stock_code", "vol"]

    monkeypatch.setattr(pd, "read_parquet", lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("bad")))
    with pytest.raises(DataValidationError, match="缺少请求列或无法读取"):
        market_panel._read_parquet_with_pandas(panel_path=tmp_path / "panel.parquet", columns=["trade_date"])
    with pytest.raises(DataValidationError, match="缺少请求列或无法读取"):
        market_panel._read_parquet_with_pandas(panel_path=tmp_path / "panel.parquet", columns=["trade_date", "volume"])


def test_panel_source_dispatch_and_preload_facades(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    calls: list[str] = []
    monkeypatch.setattr(
        market_panel, "read_price_panel_from_parquet", lambda *_args, **_kwargs: calls.append("parquet") or _raw_panel()
    )
    assert not market_panel.read_price_panel(["AAA.SZ"], source="parquet", cfg=cfg).empty
    assert calls == ["parquet"]
    for source in ("auto", "summary_table", "off"):
        with pytest.raises(DataValidationError, match="only supports parquet"):
            market_panel.read_price_panel(["AAA.SZ"], source=source, cfg=cfg)

    monkeypatch.setattr(market_panel, "read_price_panel", lambda *_args, **_kwargs: _raw_panel())
    result = market_panel.preload_panel_ohlcv_result(["AAA.SZ"], cfg=cfg)
    assert list(result.frames_by_stock) == ["AAA.SZ"]
    assert set(result.stage_timings_sec or {}) == {"panel_read_price_panel", "panel_split_by_stock"}
    frames = market_panel.preload_panel_ohlcv_frames(["AAA.SZ"], cfg=cfg)
    assert list(frames) == ["AAA.SZ"]


def test_split_panel_rejects_missing_keys_and_skips_blank_codes() -> None:
    assert market_panel.split_panel_by_stock(pd.DataFrame()) == {}
    assert market_panel.split_panel_by_stock(None) == {}
    with pytest.raises(DataValidationError, match="stock_code/trade_date"):
        market_panel.split_panel_by_stock(pd.DataFrame({"stock_code": ["AAA.SZ"]}))
    normalized = pd.DataFrame(
        {"trade_date": pd.to_datetime(["2024-01-02", "2024-01-02"]), "stock_code": ["", "AAA.SZ"]}
    )
    assert list(market_panel.split_panel_by_stock(normalized, assume_normalized=True)) == ["AAA.SZ"]
