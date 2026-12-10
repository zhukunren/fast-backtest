import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

from tests_support.env import temporary_env

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.caching.price_l2 import PriceParquetL2Cache
from core.exceptions import PriceCacheError
from core.runtime.artifact_paths import pytest_workspace_root
from data import market_data
from data.market_data_frames import _build_ohlcv_keep_columns
from tests_support import build_price_frame


@pytest.fixture
def default_cfg(tmp_path: Path) -> SimpleNamespace:
    return SimpleNamespace(
        panel=SimpleNamespace(daily_fields=()),
        paths=SimpleNamespace(data_root=tmp_path, stock_data=tmp_path / "stock_data"),
    )


def test_build_ohlcv_keep_columns_preserves_base_then_optional_output_columns() -> None:
    df = pd.DataFrame(
        {
            "trade_date": ["2024-01-02"],
            "stock_code": ["AAA.SZ"],
            "open": [10.0],
            "high": [10.5],
            "low": [9.8],
            "close": [10.2],
            "stock_name": ["AAA"],
            "volume": [1000],
            "vol": [1000],
        }
    )

    assert _build_ohlcv_keep_columns(df, ["trade_date", "stock_code", "open", "high", "low", "close"]) == [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "stock_name",
        "volume",
        "vol",
    ]


def test_try_read_local_ohlcv_frame_reads_full_local_frame_then_applies_finalizer(default_cfg: SimpleNamespace) -> None:
    local_df = pd.DataFrame({"trade_date": ["2024-01-02"], "stock_code": ["AAA.SZ"]})
    finalized = pd.DataFrame({"trade_date": ["2024-01-02"], "stock_code": ["AAA.SZ"], "close": [10.2]})
    base_cols = ["trade_date", "stock_code", "open", "high", "low", "close"]

    with (
        patch("data.market_data._try_read_local_market_daily", return_value=local_df) as local_mock,
        patch("data.market_data._finalize_ohlcv_frame", return_value=finalized) as finalize_mock,
        patch("data.market_data._get_local_data_dir", return_value=pytest_workspace_root() / "fake_local_data"),
        patch("data.market_data._read_local_daily", return_value=local_df) as read_local_mock,
        patch("data.market_data._build_local_l2_cache_bundle", return_value=(None, False, False)),
    ):
        df = market_data.read_ohlcv("AAA.SZ", start_date="20240101", end_date="20240131", cfg=default_cfg)

    assert df is finalized
    local_mock.assert_not_called()
    read_local_mock.assert_called_once_with(
        pytest_workspace_root() / "fake_local_data", "AAA.SZ", start_date="20240101", end_date="20240131", columns=None
    )
    finalize_mock.assert_called_once_with(local_df, base_cols, incomplete_ohlcv_policy="drop_warn")


def _make_df() -> pd.DataFrame:
    return build_price_frame(
        ["2024-01-02", "2024-01-03"],
        stock_code="AAA.SZ",
        open_=[10.0, 11.0],
        high=[10.5, 11.5],
        low=[9.8, 10.8],
        close=[10.2, 11.2],
        volume=[1000, 1200],
    )


def test_read_ohlcv_local_source_reads_once_without_column_probe(default_cfg: SimpleNamespace) -> None:
    calls: list[dict[str, object]] = []

    def _fake_read_local(local_dir, symbol_code, *, start_date=None, end_date=None, columns=None):
        calls.append(
            {
                "local_dir": str(local_dir),
                "symbol_code": symbol_code,
                "start_date": start_date,
                "end_date": end_date,
                "columns": columns,
            }
        )
        return _make_df()

    with temporary_env({"LOCAL_DATA_DIR": str(pytest_workspace_root() / "fake_local_data")}, reload_config=False):
        with patch("data.market_data._build_local_l2_cache_bundle", return_value=(None, False, False)):
            with patch("data.market_data._read_local_daily", side_effect=_fake_read_local):
                df = market_data.read_ohlcv("AAA.SZ", start_date="20240101", end_date="20240131", cfg=default_cfg)

    assert len(calls) == 1
    assert calls[0]["symbol_code"] == "AAA.SZ"
    assert calls[0]["columns"] is None
    assert "stock_name" not in df.columns
    assert df["volume"].tolist() == [1000, 1200]


def test_read_ohlcv_local_source_uses_parquet_l2_when_fresh(tmp_path: Path, default_cfg: SimpleNamespace) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True)
    source_path = prices_dir / "AAA.SZ.csv"
    frame = _make_df()
    frame.to_csv(source_path, index=False)
    l2_cache = PriceParquetL2Cache(tmp_path / "l2")
    l2_cache.write("AAA.SZ", frame.assign(direction=""), source_csv_path=source_path)

    def _fail_read_local(*args, **kwargs):
        raise AssertionError("should read from L2 before CSV")

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        with patch("data.market_data._build_local_l2_cache_bundle", return_value=(l2_cache, True, False)):
            with patch("data.market_data._read_local_daily", side_effect=_fail_read_local):
                df = market_data.read_ohlcv("AAA.SZ", start_date="20240103", end_date="20240103", cfg=default_cfg)

    assert df["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240103"]
    assert df["close"].tolist() == [11.2]


def test_read_ohlcv_local_l2_uses_injected_config_loader(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True)
    source_path = prices_dir / "AAA.SZ.csv"
    frame = _make_df()
    frame.to_csv(source_path, index=False)
    l2_root = tmp_path / "l2"
    l2_cache = PriceParquetL2Cache(l2_root)
    l2_cache.write("AAA.SZ", frame.assign(direction=""), source_csv_path=source_path)
    loaded: list[str] = []

    def _load_cfg():
        loaded.append("called")
        return type(
            "Cfg", (), {"paths": type("Paths", (), {"data_root": tmp_path, "stock_data": tmp_path / "stock_data"})()}
        )()

    with temporary_env(
        {"LOCAL_DATA_DIR": str(local_dir), "PRICE_L2_CACHE": "1", "PRICE_L2_CACHE_DIR": str(l2_root)},
        reload_config=False,
    ):
        df = market_data.read_ohlcv(
            "AAA.SZ", start_date="20240103", end_date="20240103", cfg=None, config_loader=_load_cfg
        )

    assert loaded == ["called"]
    assert df["close"].tolist() == [11.2]


def test_read_ohlcv_local_l2_parse_error_logs_and_falls_back(
    tmp_path: Path, caplog, default_cfg: SimpleNamespace
) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True)
    source_path = prices_dir / "AAA.SZ.csv"
    frame = _make_df()
    frame.to_csv(source_path, index=False)

    class _BrokenL2:
        def read_if_fresh(self, *args, **kwargs):
            raise ValueError("bad parquet")

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        with patch("data.market_data._build_local_l2_cache_bundle", return_value=(_BrokenL2(), True, False)):
            with caplog.at_level("WARNING", logger="data.market_data"):
                df = market_data.read_ohlcv("AAA.SZ", start_date="20240103", end_date="20240103", cfg=default_cfg)

    assert df["close"].tolist() == [11.2]
    assert "L2 cache local_ohlcv failed for AAA.SZ; falling back: bad parquet" in caplog.text


def test_read_ohlcv_local_l2_permission_error_raises_price_cache_error(
    tmp_path: Path, default_cfg: SimpleNamespace
) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True)
    source_path = prices_dir / "AAA.SZ.csv"
    _make_df().to_csv(source_path, index=False)

    class _PermissionDeniedL2:
        def read_if_fresh(self, *args, **kwargs):
            raise PermissionError(13, "denied")

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        with patch("data.market_data._build_local_l2_cache_bundle", return_value=(_PermissionDeniedL2(), True, False)):
            with pytest.raises(PriceCacheError, match="local_ohlcv L2 缓存读取失败 AAA\\.SZ"):
                market_data.read_ohlcv("AAA.SZ", start_date="20240103", end_date="20240103", cfg=default_cfg)


def test_read_ohlcv_local_source_writes_parquet_l2_after_csv_read(tmp_path: Path, default_cfg: SimpleNamespace) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True)
    source_path = prices_dir / "AAA.SZ.csv"
    frame = _make_df()
    frame.to_csv(source_path, index=False)
    l2_cache = PriceParquetL2Cache(tmp_path / "l2")

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        with patch("data.market_data._build_local_l2_cache_bundle", return_value=(l2_cache, False, True)):
            df = market_data.read_ohlcv("AAA.SZ", start_date="20240101", end_date="20240131", cfg=default_cfg)

    assert df["volume"].tolist() == [1000, 1200]
    assert l2_cache.parquet_path("AAA.SZ").exists()
    assert l2_cache.read_manifest("AAA.SZ")["rows"] == 2


def test_read_ohlcv_local_source_writes_full_l2_even_when_request_window_is_short(
    tmp_path: Path, default_cfg: SimpleNamespace
) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True)
    source_path = prices_dir / "AAA.SZ.csv"
    pd.DataFrame(
        {
            "trade_date": ["20240102", "20240103", "20240104"],
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "open": [10.0, 11.0, 12.0],
            "high": [10.5, 11.5, 12.5],
            "low": [9.8, 10.8, 11.8],
            "close": [10.2, 11.2, 12.2],
            "volume": [1000, 1200, 1300],
        }
    ).to_csv(source_path, index=False)
    l2_cache = PriceParquetL2Cache(tmp_path / "l2")

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        with patch("data.market_data._build_local_l2_cache_bundle", return_value=(l2_cache, False, True)):
            df = market_data.read_ohlcv("AAA.SZ", start_date="20240103", end_date="20240103", cfg=default_cfg)

    assert df["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240103"]
    assert l2_cache.read_manifest("AAA.SZ")["rows"] == 3


def test_read_ohlcv_local_source_promotes_vol_and_preserves_stock_name(default_cfg: SimpleNamespace) -> None:
    local_df = _make_df().rename(columns={"volume": "vol"})
    local_df["stock_name"] = ["AAA", "AAA"]

    with temporary_env({"LOCAL_DATA_DIR": str(pytest_workspace_root() / "fake_local_data")}, reload_config=False):
        with patch("data.market_data._build_local_l2_cache_bundle", return_value=(None, False, False)):
            with patch("data.market_data._read_local_daily", return_value=local_df):
                df = market_data.read_ohlcv("AAA.SZ", start_date="20240101", end_date="20240131", cfg=default_cfg)

    assert df.columns.tolist() == [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "stock_name",
        "volume",
        "vol",
    ]
    assert df["stock_name"].tolist() == ["AAA", "AAA"]
    assert df["volume"].tolist() == [1000, 1200]
    assert df["vol"].tolist() == [1000, 1200]
