from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import json

import pandas as pd
import pytest

from core.exceptions import DataValidationError, StrategyError
from data.market_panel import (
    _normalize_panel_frame,
    _panel_manifest_path,
    _read_parquet_with_pyarrow_dataset,
    panel_batch_codes_from_env,
    panel_path_from_env,
    panel_read_workers_from_env,
    panel_source_from_env,
    preload_panel_ohlcv_result,
    read_price_panel_from_parquet,
    split_panel_by_stock,
    summary_table_from_env,
)
from strategies.api import (
    apply_panel_features as _apply_panel_features,
    apply_panel_signals as _apply_panel_signals,
)


def _write_manifest(path, *, max_trade_date: str = "2024-01-03", columns=None) -> None:
    payload = {
        "rows": 3,
        "stocks": 2,
        "min_trade_date": "2024-01-01",
        "max_trade_date": max_trade_date,
        "duplicate_keys": 0,
        "columns": columns or ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    }
    _panel_manifest_path(path).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _cfg_for_panel_path(path) -> SimpleNamespace:
    return SimpleNamespace(
        paths=SimpleNamespace(repo_root=path.parent if Path(path).suffix else path),
        panel=SimpleNamespace(path=str(path)),
    )


def test_panel_source_from_env_accepts_summary_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    assert panel_source_from_env() == "summary_table"


def test_panel_helpers_prefer_config_object(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRICE_PANEL_SOURCE", "off")
    monkeypatch.setenv("PRICE_PANEL_BATCH_CODES", "bad-env-value")
    monkeypatch.setenv("PRICE_PANEL_READ_WORKERS", "bad-env-value")
    cfg = SimpleNamespace(
        panel=SimpleNamespace(
            source="summary_table",
            table="stock_daily_all_cfg",
            path="data/panel_cache/test_stock_daily",
            batch_codes=300,
            read_workers=3,
        )
    )

    assert panel_source_from_env(cfg) == "summary_table"
    assert panel_batch_codes_from_env(cfg=cfg) == 300
    assert panel_read_workers_from_env(cfg=cfg) == 3
    assert summary_table_from_env(cfg=cfg) == "stock_daily_all_cfg"
    assert panel_path_from_env(cfg=cfg) == "data/panel_cache/test_stock_daily"


def test_panel_source_accepts_parquet_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRICE_PANEL_SOURCE", "parquet")
    assert panel_source_from_env() == "parquet"


def test_read_price_panel_from_parquet_filters_and_normalizes(tmp_path) -> None:
    path = tmp_path / "stock_daily.parquet"
    pd.DataFrame(
        {
            "trade_date": ["20240103", "20240102", "20240102"],
            "stock_code": ["bbb.sz", "AAA.SZ", "bbb.sz"],
            "open": [2.0, 1.0, 3.0],
            "high": [2.1, 1.1, 3.1],
            "low": [1.9, 0.9, 2.9],
            "close": [2.0, 1.0, 3.0],
            "volume": [20, 10, 30],
        }
    ).to_parquet(path, index=False)
    _write_manifest(path)

    cfg = _cfg_for_panel_path(path)

    out = read_price_panel_from_parquet(
        ["bbb.sz", "missing.sz"],
        start_date="20240102",
        end_date="20240102",
        cfg=cfg,
    )

    assert out["stock_code"].tolist() == ["BBB.SZ"]
    assert out["trade_date"].tolist() == [pd.Timestamp("2024-01-02")]
    assert out["volume"].tolist() == [30]


def test_read_price_panel_from_parquet_drops_incomplete_ohlcv_rows(tmp_path) -> None:
    path = tmp_path / "stock_daily.parquet"
    pd.DataFrame(
        {
            "trade_date": ["20240102", "20240102", "20240103"],
            "stock_code": ["AAA.SZ", "BBB.SZ", "BBB.SZ"],
            "open": [None, 2.0, 3.0],
            "high": [1.1, 2.1, 3.1],
            "low": [0.9, 1.9, 2.9],
            "close": [1.0, 2.0, 3.0],
            "volume": [10, 20, None],
        }
    ).to_parquet(path, index=False)
    _write_manifest(path)

    out = read_price_panel_from_parquet(
        ["AAA.SZ", "BBB.SZ"],
        start_date="20240102",
        end_date="20240103",
        cfg=_cfg_for_panel_path(path),
    )

    assert out[["stock_code", "trade_date"]].to_dict(orient="records") == [
        {"stock_code": "BBB.SZ", "trade_date": pd.Timestamp("2024-01-02")}
    ]
    assert not out[["open", "high", "low", "close", "volume"]].isna().any().any()


def test_read_price_panel_from_partitioned_parquet_uses_dataset_filters(tmp_path) -> None:
    root = tmp_path / "stock_daily"
    for year, rows in {
        2023: [{"trade_date": "20231229", "stock_code": "BBB.SZ", "open": 9.0, "high": 9.1, "low": 8.9, "close": 9.0, "volume": 90}],
        2024: [
            {"trade_date": "20240102", "stock_code": "AAA.SZ", "open": 1.0, "high": 1.1, "low": 0.9, "close": 1.0, "volume": 10},
            {"trade_date": "20240103", "stock_code": "BBB.SZ", "open": 2.0, "high": 2.1, "low": 1.9, "close": 2.0, "volume": 20},
        ],
    }.items():
        year_dir = root / f"year={year}"
        year_dir.mkdir(parents=True)
        pd.DataFrame(rows).to_parquet(year_dir / "part-00000.parquet", index=False)
    _write_manifest(root)

    cfg = _cfg_for_panel_path(root)

    out = read_price_panel_from_parquet(
        ["aaa.sz", "bbb.sz"],
        start_date="20240102",
        end_date="20240102",
        cfg=cfg,
    )

    assert out["stock_code"].tolist() == ["AAA.SZ"]
    assert out["trade_date"].tolist() == [pd.Timestamp("2024-01-02")]


def test_pyarrow_dataset_reader_pushes_stock_code_filter(monkeypatch, tmp_path) -> None:
    import pyarrow as pa
    import pyarrow.dataset as ds

    captured: dict[str, object] = {}

    class _FakeSchema:
        names = ["trade_date", "stock_code", "open", "high", "low", "close", "volume"]

        def field(self, name):
            return pa.field(name, pa.string())

    class _FakeDataset:
        schema = _FakeSchema()

        def to_table(self, *, columns, filter=None):
            captured["filter"] = filter
            return pa.table({col: pa.array([], type=pa.string()) for col in columns})

    monkeypatch.setattr(ds, "dataset", lambda *args, **kwargs: _FakeDataset())

    _read_parquet_with_pyarrow_dataset(
        panel_path=tmp_path / "panel",
        columns=["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        stock_codes=["AAA.SZ", "BBB.SZ"],
        start_date=None,
        end_date=None,
    )

    filter_text = str(captured["filter"])
    assert "stock_code" in filter_text
    assert "AAA.SZ" in filter_text
    assert "BBB.SZ" in filter_text


def test_read_price_panel_from_parquet_rejects_missing_manifest(tmp_path) -> None:
    path = tmp_path / "stock_daily.parquet"
    pd.DataFrame(
        {
            "trade_date": ["20240102"],
            "stock_code": ["AAA.SZ"],
            "open": [1.0],
            "high": [1.1],
            "low": [0.9],
            "close": [1.0],
            "volume": [10],
        }
    ).to_parquet(path, index=False)

    with pytest.raises(DataValidationError, match="manifest"):
        read_price_panel_from_parquet(
            ["AAA.SZ"],
            start_date="20240102",
            end_date="20240102",
            path=path,
            cfg=_cfg_for_panel_path(path),
        )


def test_read_price_panel_from_parquet_rejects_stale_manifest(tmp_path) -> None:
    path = tmp_path / "stock_daily.parquet"
    pd.DataFrame(
        {
            "trade_date": ["20240102"],
            "stock_code": ["AAA.SZ"],
            "open": [1.0],
            "high": [1.1],
            "low": [0.9],
            "close": [1.0],
            "volume": [10],
        }
    ).to_parquet(path, index=False)
    _write_manifest(path, max_trade_date="2024-01-02")

    with pytest.raises(DataValidationError, match="已过期"):
        read_price_panel_from_parquet(
            ["AAA.SZ"],
            start_date="20240103",
            end_date="20240103",
            path=path,
            cfg=_cfg_for_panel_path(path),
        )


def test_read_price_panel_from_parquet_allows_end_date_beyond_manifest_for_offset_window(tmp_path) -> None:
    path = tmp_path / "stock_daily.parquet"
    pd.DataFrame(
        {
            "trade_date": ["20240102"],
            "stock_code": ["AAA.SZ"],
            "open": [1.0],
            "high": [1.1],
            "low": [0.9],
            "close": [1.0],
            "volume": [10],
        }
    ).to_parquet(path, index=False)
    _write_manifest(path, max_trade_date="2024-01-02")

    out = read_price_panel_from_parquet(
        ["AAA.SZ"],
        start_date="20240102",
        end_date="20241231",
        path=path,
        cfg=_cfg_for_panel_path(path),
    )

    assert len(out) == 1


def test_panel_batch_codes_from_env_rejects_invalid_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRICE_PANEL_BATCH_CODES", "many")
    with pytest.raises(Exception, match="PRICE_PANEL_BATCH_CODES"):
        panel_batch_codes_from_env()


def test_panel_read_workers_from_env_rejects_invalid_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRICE_PANEL_READ_WORKERS", "many")
    with pytest.raises(Exception, match="PRICE_PANEL_READ_WORKERS"):
        panel_read_workers_from_env()


def test_split_panel_by_stock_normalizes_and_sorts() -> None:
    panel = pd.DataFrame(
        {
            "trade_date": ["20240103", "20240102", "20240102"],
            "stock_code": ["bbb.sz", "AAA.SZ", "bbb.sz"],
            "close": [2.0, 1.0, 3.0],
            "vol": [20, 10, 30],
        }
    )

    out = split_panel_by_stock(panel)

    assert sorted(out) == ["AAA.SZ", "BBB.SZ"]
    assert out["BBB.SZ"]["trade_date"].tolist() == [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]
    assert out["BBB.SZ"]["volume"].tolist() == [30, 20]


def test_normalize_panel_frame_rejects_duplicate_normalized_price_keys() -> None:
    panel = pd.DataFrame(
        {
            "trade_date": ["20240102", "20240102"],
            "stock_code": ["aaa.sz", "AAA.SZ"],
            "open": [1.0, 1.0],
            "high": [1.1, 1.1],
            "low": [0.9, 0.9],
            "close": [1.0, 1.0],
            "volume": [10.0, 10.0],
        }
    )

    with pytest.raises(DataValidationError, match="重复主键.*stock_code.*trade_date"):
        _normalize_panel_frame(panel)


def test_build_panel_features_hook_runs_before_split() -> None:
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-02"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "close": [10.0, 20.0],
            "volume": [100.0, 300.0],
        }
    )

    def _build_panel_features(raw: pd.DataFrame) -> pd.DataFrame:
        out = raw.copy()
        out["volume_rank_pct"] = out.groupby("trade_date")["volume"].rank(
            ascending=False,
            pct=True,
            method="min",
        )
        return out

    enriched = _apply_panel_features(
        panel,
        strategy=SimpleNamespace(build_panel_features=_build_panel_features),
        normalize_panel=_normalize_panel_frame,
    )
    split = split_panel_by_stock(enriched)

    assert split["BBB.SZ"]["volume_rank_pct"].tolist() == [0.5]
    assert split["AAA.SZ"]["volume_rank_pct"].tolist() == [1.0]


def test_preload_panel_ohlcv_result_can_skip_split(monkeypatch: pytest.MonkeyPatch) -> None:
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-02"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "open": [1.0, 2.0],
            "high": [1.1, 2.1],
            "low": [0.9, 1.9],
            "close": [1.0, 2.0],
            "volume": [100.0, 200.0],
        }
    )

    monkeypatch.setattr(
        "data.market_panel.read_price_panel",
        lambda *args, **kwargs: panel,
    )

    result = preload_panel_ohlcv_result(
        ["AAA.SZ", "BBB.SZ"],
        split_frames=False,
        cfg=SimpleNamespace(),
    )

    assert result.panel is panel
    assert result.frames_by_stock == {}
    assert result.stage_timings_sec["panel_split_by_stock"] == 0.0


def test_build_panel_features_hook_rejects_missing_keys() -> None:
    def _bad_hook(raw: pd.DataFrame) -> pd.DataFrame:
        return pd.DataFrame({"close": [1.0]})

    with pytest.raises(StrategyError, match="missing key columns"):
        _apply_panel_features(
            pd.DataFrame({"trade_date": ["20240102"], "stock_code": ["AAA.SZ"]}),
            strategy=SimpleNamespace(build_panel_features=_bad_hook),
            normalize_panel=_normalize_panel_frame,
        )


def test_build_panel_features_hook_rejects_filtered_rows_and_rewritten_prices() -> None:
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "close": [10.0, 11.0],
            "volume": [100.0, 120.0],
        }
    )

    with pytest.raises(StrategyError, match="preserve input row count"):
        _apply_panel_features(
            panel,
            strategy=SimpleNamespace(build_panel_features=lambda raw: raw.iloc[:1].copy()),
            normalize_panel=_normalize_panel_frame,
        )

    def _rewrite_close(raw: pd.DataFrame) -> pd.DataFrame:
        out = raw.copy()
        out["close"] = 999.0
        return out

    with pytest.raises(StrategyError, match="preserve input OHLCV"):
        _apply_panel_features(
            panel,
            strategy=SimpleNamespace(build_panel_features=_rewrite_close),
            normalize_panel=_normalize_panel_frame,
        )


def test_build_panel_signals_hook_defers_signal_column_validation_to_engine() -> None:
    def _projection(raw: pd.DataFrame) -> pd.DataFrame:
        return raw.loc[:, ["trade_date", "stock_code"]].copy()

    out = _apply_panel_signals(
        pd.DataFrame({"trade_date": ["20240102"], "stock_code": ["AAA.SZ"]}),
        strategy=SimpleNamespace(build_panel_signals=_projection),
        normalize_panel=_normalize_panel_frame,
    )

    assert out is not None
    assert out.columns.tolist() == ["trade_date", "stock_code"]


def test_build_panel_signals_hook_accepts_raw_projection_and_preserves_rows() -> None:
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "close": [10.0, 11.0],
        }
    )

    def _raw_projection(raw: pd.DataFrame) -> pd.DataFrame:
        out = raw.loc[:, ["trade_date", "stock_code"]].copy()
        out["buy_signal_raw"] = [True, False]
        out["sell_signal_raw"] = [False, True]
        return out

    out = _apply_panel_signals(
        panel,
        strategy=SimpleNamespace(build_panel_signals=_raw_projection),
        normalize_panel=_normalize_panel_frame,
    )

    assert out is not None
    assert "direction" not in out.columns
    assert out["buy_signal_raw"].tolist() == [True, False]

    with pytest.raises(StrategyError, match="preserve input row count"):
        _apply_panel_signals(
            panel,
            strategy=SimpleNamespace(
                build_panel_signals=lambda raw: _raw_projection(raw).iloc[:1].copy()
            ),
            normalize_panel=_normalize_panel_frame,
        )

    with pytest.raises(StrategyError, match="preserve input trade_date/stock_code"):
        _apply_panel_signals(
            panel,
            strategy=SimpleNamespace(
                build_panel_signals=lambda raw: _raw_projection(raw.iloc[::-1])
            ),
            normalize_panel=_normalize_panel_frame,
        )

    def _rewrite_projected_close(raw: pd.DataFrame) -> pd.DataFrame:
        projected = _raw_projection(raw)
        projected["close"] = 999.0
        return projected

    with pytest.raises(StrategyError, match="preserve input OHLCV"):
        _apply_panel_signals(
            panel,
            strategy=SimpleNamespace(build_panel_signals=_rewrite_projected_close),
            normalize_panel=_normalize_panel_frame,
        )


def test_build_panel_signals_hook_normalizes_result() -> None:
    def _hook(raw: pd.DataFrame) -> pd.DataFrame:
        return raw.assign(direction=["buy", ""])

    out = _apply_panel_signals(
        pd.DataFrame(
            {
                "trade_date": ["20240103", "20240102"],
                "stock_code": ["bbb.sz", "AAA.SZ"],
            }
        ),
        strategy=SimpleNamespace(build_panel_signals=_hook),
        normalize_panel=_normalize_panel_frame,
    )

    assert out is not None
    assert out["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ"]
    assert out["direction"].tolist() == ["", "buy"]
