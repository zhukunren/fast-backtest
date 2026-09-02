import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest
# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests_support import build_price_frame
from core.exceptions import DataValidationError, PriceCacheError
from core.local_artifact_paths import pytest_workspace_root
from core.caching.price_l2 import PriceParquetL2Cache
from data import market_data
from data.market_data_frames import (
    _build_ohlcv_keep_columns,
    _build_ohlcv_mysql_probe_columns,
)
from tests_support.env import temporary_env


@pytest.fixture
def default_cfg(tmp_path: Path) -> SimpleNamespace:
    return SimpleNamespace(
        mysql=SimpleNamespace(stock_db="stock_data", index_db="index_data", daily_fields=()),
        paths=SimpleNamespace(data_root=tmp_path, stock_data=tmp_path / "stock_data"),
    )


def test_read_ohlcv_mysql_fallback_drops_stock_name_when_column_missing(default_cfg: SimpleNamespace) -> None:
    calls: list[list[str]] = []

    def fake_read_daily(
        symbol_code: str,
        symbol_type: str = "stock",
        start_date: str | None = None,
        end_date: str | None = None,
        columns: list[str] | None = None,
        *,
        cfg=None,
    ) -> pd.DataFrame:
        calls.append(list(columns or []))
        if columns and "stock_name" in columns:
            raise DataValidationError(
                "MySQL 查询列不存在: db='stock_data' table='AAA_SZ' wanted_cols=['stock_name']"
            )
        return _make_df()

    with patch("data.market_data._build_mysql_l2_cache_bundle", return_value=(None, "off", False)):
        with patch("data.market_data.read_daily_from_mysql", side_effect=fake_read_daily):
            df = market_data.read_ohlcv_from_mysql(
                "AAA.SZ",
                start_date="20240101",
                end_date="20240131",
                cfg=default_cfg,
            )

    assert calls == [
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "volume"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "vol"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    ]
    assert "stock_name" not in df.columns
    assert df["volume"].tolist() == [1000, 1200]


def test_probe_ohlcv_availability_reads_mysql_row_counts() -> None:
    queries = []

    def fake_read_query(**kwargs):
        queries.append((kwargs["table_name"], kwargs["query"], dict(kwargs["params"] or {})))
        if kwargs["table_name"] == "BBB_SZ":
            raise FileNotFoundError("missing table")
        count = 2 if kwargs["table_name"] == "AAA_SZ" else 0
        return pd.DataFrame({"row_count": [count]})

    cfg = SimpleNamespace(
        mysql=SimpleNamespace(stock_db="stock_data", index_db="index_data", daily_fields=()),
        paths=SimpleNamespace(data_root=ROOT, stock_data=ROOT / "stock_data"),
    )

    with patch("data.market_data._get_local_data_dir", return_value=None):
        with patch("data.market_data._build_mysql_l2_cache_bundle", return_value=(None, "off", False)):
            with patch("data.market_data._require_mysql_engine", return_value=object()):
                with patch("data.market_data._read_mysql_query_frame", side_effect=fake_read_query):
                    availability = market_data.probe_ohlcv_availability(
                        ["AAA.SZ", "BBB.SZ", "CCC.SZ"],
                        start_date="20240101",
                        end_date="20240131",
                        cfg=cfg,
                    )

    assert availability == {"AAA.SZ": True, "BBB.SZ": False, "CCC.SZ": False}
    assert queries[0][0] == "AAA_SZ"
    assert "COUNT(*) AS row_count" in queries[0][1]
    assert queries[0][2] == {"start_date": "20240101", "end_excl": "20240201"}


def test_build_ohlcv_mysql_probe_columns_preserves_stock_name_then_volume_fallback_order() -> None:
    assert _build_ohlcv_mysql_probe_columns(
        ["trade_date", "stock_code", "open", "high", "low", "close"]
    ) == [
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "volume"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "vol"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "vol"],
    ]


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

    assert _build_ohlcv_keep_columns(
        df,
        ["trade_date", "stock_code", "open", "high", "low", "close"],
    ) == [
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


def test_read_ohlcv_uses_configured_mysql_daily_fields() -> None:
    calls: list[list[str]] = []
    cfg = SimpleNamespace(
        mysql=SimpleNamespace(
            stock_db="stock_data",
            index_db="index_data",
            daily_fields=("amount", "net_amount", "net_amount_rate", "pct_chg", "pre_close"),
        ),
        paths=SimpleNamespace(data_root=ROOT, stock_data=ROOT / "stock_data"),
    )

    def fake_read_daily(
        symbol_code: str,
        symbol_type: str = "stock",
        start_date: str | None = None,
        end_date: str | None = None,
        columns: list[str] | None = None,
        *,
        cfg=None,
    ) -> pd.DataFrame:
        calls.append(list(columns or []))
        return _make_df().assign(
            amount=[900000.0, 950000.0],
            net_amount=[1200.0, 1500.0],
            net_amount_rate=[11.0, 12.0],
            pct_chg=[2.0, 3.0],
            pre_close=[10.0, 10.2],
        )

    with patch("data.market_data._try_read_local_ohlcv_frame", return_value=None):
        with patch("data.market_data._build_mysql_l2_cache_bundle", return_value=(None, "off", False)):
            with patch("data.market_data.read_daily_from_mysql", side_effect=fake_read_daily):
                df = market_data.read_ohlcv_from_mysql("AAA.SZ", start_date="20240101", end_date="20240131", cfg=cfg)

    assert calls[:1] == [
        [
            "trade_date",
            "stock_code",
            "open",
            "high",
            "low",
            "close",
            "amount",
            "net_amount",
            "net_amount_rate",
            "pct_chg",
            "pre_close",
            "stock_name",
            "volume",
        ]
    ]
    assert df.columns.tolist() == [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "amount",
        "net_amount",
        "net_amount_rate",
        "pct_chg",
        "pre_close",
        "volume",
    ]
    assert df["net_amount_rate"].tolist() == [11.0, 12.0]


def test_read_ohlcv_mysql_l2_read_stale_uses_cache_when_window_covered(
    tmp_path: Path,
    default_cfg: SimpleNamespace,
) -> None:
    l2_cache = PriceParquetL2Cache(tmp_path / "mysql_l2")
    l2_cache.write("AAA.SZ", _make_df().assign(direction=""), source_csv_path=None)

    with patch("data.market_data._build_mysql_l2_cache_bundle", return_value=(l2_cache, "read_stale", True)):
        with patch("data.market_data.read_daily_from_mysql", side_effect=AssertionError("should not hit mysql")):
            df = market_data.read_ohlcv_from_mysql(
                "AAA.SZ",
                start_date="20240102",
                end_date="20240103",
                cfg=default_cfg,
            )

    assert df["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]
    assert df["close"].tolist() == [10.2, 11.2]


def test_read_ohlcv_mysql_l2_read_stale_falls_back_when_window_not_covered(
    tmp_path: Path,
    default_cfg: SimpleNamespace,
) -> None:
    l2_cache = PriceParquetL2Cache(tmp_path / "mysql_l2")
    l2_cache.write("AAA.SZ", _make_df().assign(direction=""), source_csv_path=None)
    calls: list[list[str]] = []

    def fake_read_daily(
        symbol_code: str,
        symbol_type: str = "stock",
        start_date: str | None = None,
        end_date: str | None = None,
        columns: list[str] | None = None,
        *,
        cfg=None,
    ) -> pd.DataFrame:
        calls.append(list(columns or []))
        return _make_df()

    with patch("data.market_data._build_mysql_l2_cache_bundle", return_value=(l2_cache, "read_stale", False)):
        with patch("data.market_data.read_daily_from_mysql", side_effect=fake_read_daily):
            df = market_data.read_ohlcv_from_mysql(
                "AAA.SZ",
                start_date="20240101",
                end_date="20240103",
                cfg=default_cfg,
            )

    assert calls[:1] == [["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "volume"]]
    assert df["close"].tolist() == [10.2, 11.2]


def test_read_ohlcv_mysql_l2_write_through_populates_cache(
    tmp_path: Path,
    default_cfg: SimpleNamespace,
) -> None:
    l2_cache = PriceParquetL2Cache(tmp_path / "mysql_l2")

    def fake_read_daily(
        symbol_code: str,
        symbol_type: str = "stock",
        start_date: str | None = None,
        end_date: str | None = None,
        columns: list[str] | None = None,
        *,
        cfg=None,
    ) -> pd.DataFrame:
        return _make_df()

    with patch("data.market_data._build_mysql_l2_cache_bundle", return_value=(l2_cache, "write_through", True)):
        with patch("data.market_data.read_daily_from_mysql", side_effect=fake_read_daily):
            df = market_data.read_ohlcv_from_mysql(
                "AAA.SZ",
                start_date="20240102",
                end_date="20240103",
                cfg=default_cfg,
            )

    assert df["close"].tolist() == [10.2, 11.2]
    assert l2_cache.parquet_path("AAA.SZ").exists()
    assert l2_cache.read_manifest("AAA.SZ")["rows"] == 2


def test_read_ohlcv_drops_incomplete_mysql_rows(default_cfg: SimpleNamespace) -> None:
    dirty = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "open": [10.0, None, 12.0],
            "high": [10.5, None, 12.5],
            "low": [9.8, None, 11.8],
            "close": [10.2, 11.2, 12.2],
            "volume": [1000.0, None, 1300.0],
        }
    )

    with patch("data.market_data._try_read_local_ohlcv_frame", return_value=None):
        with patch("data.market_data._build_mysql_l2_cache_bundle", return_value=(None, "off", False)):
            with patch("data.market_data.read_daily_from_mysql", return_value=dirty):
                df = market_data.read_ohlcv_from_mysql(
                    "AAA.SZ",
                    start_date="20240101",
                    end_date="20240131",
                    cfg=default_cfg,
                )

    assert df["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240104"]
    assert df["open"].tolist() == [10.0, 12.0]
    assert df["close"].tolist() == [10.2, 12.2]
    assert df["volume"].tolist() == [1000.0, 1300.0]


def test_build_mysql_l2_cache_bundle_requires_explicit_stale_policy_and_global_l2_flag(tmp_path: Path) -> None:
    cfg = type(
        "Cfg",
        (),
        {"paths": type("Paths", (), {"data_root": tmp_path, "stock_data": tmp_path / "stock_data"})()},
    )()

    with temporary_env({"PRICE_L2_CACHE": "1", "PRICE_L2_MYSQL_MODE": "read_stale"}, reload_config=False):
        cache, mode, write_l2 = market_data._build_mysql_l2_cache_bundle(cfg, db_name="stock/db")

    assert cache is not None
    assert mode == "read_stale"
    assert write_l2 is True
    assert cache.root == tmp_path / "_price_l2_cache" / "mysql_ohlcv" / "stock_db"

    with temporary_env({"PRICE_L2_CACHE": "1", "PRICE_L2_MYSQL_MODE": None}, reload_config=False):
        cache, mode, write_l2 = market_data._build_mysql_l2_cache_bundle(cfg, db_name="stock_data")

    assert cache is None
    assert mode == "off"
    assert write_l2 is False

    with temporary_env({"PRICE_L2_CACHE": "0", "PRICE_L2_MYSQL_MODE": "read_stale"}, reload_config=False):
        cache, mode, write_l2 = market_data._build_mysql_l2_cache_bundle(cfg, db_name="stock_data")

    assert cache is None
    assert mode == "off"
    assert write_l2 is False


def test_read_ohlcv_mysql_fallback_promotes_vol_alias_to_volume(default_cfg: SimpleNamespace) -> None:
    calls: list[list[str]] = []

    def fake_read_daily(
        symbol_code: str,
        symbol_type: str = "stock",
        start_date: str | None = None,
        end_date: str | None = None,
        columns: list[str] | None = None,
        *,
        cfg=None,
    ) -> pd.DataFrame:
        calls.append(list(columns or []))
        if columns and "volume" in columns:
            raise DataValidationError(
                "MySQL 查询列不存在: db='stock_data' table='AAA_SZ' wanted_cols=['volume']"
            )
        df = _make_df().rename(columns={"volume": "vol"})
        return df

    with patch("data.market_data._build_mysql_l2_cache_bundle", return_value=(None, "off", False)):
        with patch("data.market_data.read_daily_from_mysql", side_effect=fake_read_daily):
            df = market_data.read_ohlcv_from_mysql(
                "AAA.SZ",
                start_date="20240101",
                end_date="20240131",
                cfg=default_cfg,
            )

    assert calls == [
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "volume"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "vol"],
    ]
    assert df.columns.tolist() == ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "vol"]
    assert df["volume"].tolist() == [1000, 1200]
    assert df["vol"].tolist() == [1000, 1200]


def test_read_ohlcv_mysql_fallback_reraises_last_missing_column_error(default_cfg: SimpleNamespace) -> None:
    calls: list[list[str]] = []

    def fake_read_daily(
        symbol_code: str,
        symbol_type: str = "stock",
        start_date: str | None = None,
        end_date: str | None = None,
        columns: list[str] | None = None,
        *,
        cfg=None,
    ) -> pd.DataFrame:
        calls.append(list(columns or []))
        raise DataValidationError(
            f"MySQL 查询列不存在: db='stock_data' table='AAA_SZ' wanted_cols={list(columns or [])!r}"
        )

    with patch("data.market_data._build_mysql_l2_cache_bundle", return_value=(None, "off", False)):
        with patch("data.market_data.read_daily_from_mysql", side_effect=fake_read_daily):
            with pytest.raises(
                DataValidationError,
                match=r"wanted_cols=\['trade_date', 'stock_code', 'open', 'high', 'low', 'close', 'vol'\]",
            ):
                market_data.read_ohlcv_from_mysql(
                    "AAA.SZ",
                    start_date="20240101",
                    end_date="20240131",
                    cfg=default_cfg,
                )

    assert calls == [
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "volume"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "vol"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "vol"],
    ]


def test_try_read_local_ohlcv_frame_reads_full_local_frame_then_applies_finalizer(
    default_cfg: SimpleNamespace,
) -> None:
    local_df = pd.DataFrame({"trade_date": ["2024-01-02"], "stock_code": ["AAA.SZ"]})
    finalized = pd.DataFrame({"trade_date": ["2024-01-02"], "stock_code": ["AAA.SZ"], "close": [10.2]})
    base_cols = ["trade_date", "stock_code", "open", "high", "low", "close"]

    with patch("data.market_data._try_read_local_market_daily", return_value=local_df) as local_mock, patch(
        "data.market_data._finalize_ohlcv_frame",
        return_value=finalized,
    ) as finalize_mock, patch("data.market_data._get_local_data_dir", return_value=pytest_workspace_root() / "fake_local_data"), patch(
        "data.market_data._read_local_daily",
        return_value=local_df,
    ) as read_local_mock, patch(
        "data.market_data._build_local_l2_cache_bundle",
        return_value=(None, False, False),
    ):
        df = market_data.read_ohlcv_from_mysql(
            "AAA.SZ",
            start_date="20240101",
            end_date="20240131",
            cfg=default_cfg,
        )

    assert df is finalized
    local_mock.assert_not_called()
    read_local_mock.assert_called_once_with(
        pytest_workspace_root() / "fake_local_data",
        "AAA.SZ",
        start_date="20240101",
        end_date="20240131",
        columns=None,
    )
    finalize_mock.assert_called_once_with(
        local_df,
        base_cols,
        incomplete_ohlcv_policy="drop_warn",
    )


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


def _fake_read_daily(
    symbol_code: str,
    symbol_type: str = "stock",
    start_date: str | None = None,
    end_date: str | None = None,
    columns: list[str] | None = None,
    *,
    cfg=None,
) -> pd.DataFrame:
    if columns and "stock_name" in columns:
        raise DataValidationError(
            "MySQL 查询列不存在: db='stock_data' table='AAA_SZ' wanted_cols=['stock_name']"
        )
    return _make_df()


def main() -> None:
    cfg = SimpleNamespace(
        mysql=SimpleNamespace(stock_db="stock_data", index_db="index_data", daily_fields=()),
        paths=SimpleNamespace(data_root=ROOT, stock_data=ROOT / "stock_data"),
    )
    with patch("data.market_data.read_daily_from_mysql", side_effect=_fake_read_daily):
        df = market_data.read_ohlcv_from_mysql(
            "AAA.SZ",
            start_date="20240101",
            end_date="20240131",
            cfg=cfg,
        )

    if "stock_name" in df.columns:
        raise AssertionError("stock_name should be dropped when missing")
    for col in ("trade_date", "stock_code", "open", "high", "low", "close", "volume"):
        if col not in df.columns:
            raise AssertionError(f"missing column: {col}")

    print("[OK] read_ohlcv fallback")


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

    with patch.dict(os.environ, {"LOCAL_DATA_DIR": str(pytest_workspace_root() / "fake_local_data")}, clear=False):
        with patch("data.market_data._build_local_l2_cache_bundle", return_value=(None, False, False)):
            with patch("data.market_data._read_local_daily", side_effect=_fake_read_local):
                df = market_data.read_ohlcv_from_mysql(
                    "AAA.SZ",
                    start_date="20240101",
                    end_date="20240131",
                    cfg=default_cfg,
                )

    assert len(calls) == 1
    assert calls[0]["symbol_code"] == "AAA.SZ"
    assert calls[0]["columns"] is None
    assert "stock_name" not in df.columns
    assert df["volume"].tolist() == [1000, 1200]


def test_read_ohlcv_local_source_uses_parquet_l2_when_fresh(
    tmp_path: Path,
    default_cfg: SimpleNamespace,
) -> None:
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

    with patch.dict(os.environ, {"LOCAL_DATA_DIR": str(local_dir)}, clear=False):
        with patch("data.market_data._build_local_l2_cache_bundle", return_value=(l2_cache, True, False)):
            with patch("data.market_data._read_local_daily", side_effect=_fail_read_local):
                df = market_data.read_ohlcv_from_mysql(
                    "AAA.SZ",
                    start_date="20240103",
                    end_date="20240103",
                    cfg=default_cfg,
                )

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
            "Cfg",
            (),
            {"paths": type("Paths", (), {"data_root": tmp_path, "stock_data": tmp_path / "stock_data"})()},
        )()

    with patch.dict(
        os.environ,
        {"LOCAL_DATA_DIR": str(local_dir), "PRICE_L2_CACHE": "1", "PRICE_L2_CACHE_DIR": str(l2_root)},
        clear=False,
    ):
        df = market_data.read_ohlcv_from_mysql(
            "AAA.SZ",
            start_date="20240103",
            end_date="20240103",
            cfg=None,
            config_loader=_load_cfg,
        )

    assert loaded == ["called"]
    assert df["close"].tolist() == [11.2]


def test_read_ohlcv_local_l2_parse_error_logs_and_falls_back(
    tmp_path: Path,
    caplog,
    default_cfg: SimpleNamespace,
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

    with patch.dict(os.environ, {"LOCAL_DATA_DIR": str(local_dir)}, clear=False):
        with patch("data.market_data._build_local_l2_cache_bundle", return_value=(_BrokenL2(), True, False)):
            with caplog.at_level("WARNING", logger="data.market_data"):
                df = market_data.read_ohlcv_from_mysql(
                    "AAA.SZ",
                    start_date="20240103",
                    end_date="20240103",
                    cfg=default_cfg,
                )

    assert df["close"].tolist() == [11.2]
    assert "L2 cache local_ohlcv failed for AAA.SZ; falling back: bad parquet" in caplog.text


def test_read_ohlcv_local_l2_permission_error_raises_price_cache_error(
    tmp_path: Path,
    default_cfg: SimpleNamespace,
) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True)
    source_path = prices_dir / "AAA.SZ.csv"
    _make_df().to_csv(source_path, index=False)

    class _PermissionDeniedL2:
        def read_if_fresh(self, *args, **kwargs):
            raise PermissionError(13, "denied")

    with patch.dict(os.environ, {"LOCAL_DATA_DIR": str(local_dir)}, clear=False):
        with patch("data.market_data._build_local_l2_cache_bundle", return_value=(_PermissionDeniedL2(), True, False)):
            with pytest.raises(PriceCacheError, match="local_ohlcv L2 缓存读取失败 AAA\\.SZ"):
                market_data.read_ohlcv_from_mysql(
                    "AAA.SZ",
                    start_date="20240103",
                    end_date="20240103",
                    cfg=default_cfg,
                )


def test_read_ohlcv_local_source_writes_parquet_l2_after_csv_read(
    tmp_path: Path,
    default_cfg: SimpleNamespace,
) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True)
    source_path = prices_dir / "AAA.SZ.csv"
    frame = _make_df()
    frame.to_csv(source_path, index=False)
    l2_cache = PriceParquetL2Cache(tmp_path / "l2")

    with patch.dict(os.environ, {"LOCAL_DATA_DIR": str(local_dir)}, clear=False):
        with patch("data.market_data._build_local_l2_cache_bundle", return_value=(l2_cache, False, True)):
            df = market_data.read_ohlcv_from_mysql(
                "AAA.SZ",
                start_date="20240101",
                end_date="20240131",
                cfg=default_cfg,
            )

    assert df["volume"].tolist() == [1000, 1200]
    assert l2_cache.parquet_path("AAA.SZ").exists()
    assert l2_cache.read_manifest("AAA.SZ")["rows"] == 2


def test_read_ohlcv_local_source_writes_full_l2_even_when_request_window_is_short(
    tmp_path: Path,
    default_cfg: SimpleNamespace,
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

    with patch.dict(os.environ, {"LOCAL_DATA_DIR": str(local_dir)}, clear=False):
        with patch("data.market_data._build_local_l2_cache_bundle", return_value=(l2_cache, False, True)):
            df = market_data.read_ohlcv_from_mysql(
                "AAA.SZ",
                start_date="20240103",
                end_date="20240103",
                cfg=default_cfg,
            )

    assert df["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240103"]
    assert l2_cache.read_manifest("AAA.SZ")["rows"] == 3


def test_read_ohlcv_local_source_promotes_vol_and_preserves_stock_name(default_cfg: SimpleNamespace) -> None:
    local_df = _make_df().rename(columns={"volume": "vol"})
    local_df["stock_name"] = ["AAA", "AAA"]

    with patch.dict(os.environ, {"LOCAL_DATA_DIR": str(pytest_workspace_root() / "fake_local_data")}, clear=False):
        with patch("data.market_data._build_local_l2_cache_bundle", return_value=(None, False, False)):
            with patch("data.market_data._read_local_daily", return_value=local_df):
                df = market_data.read_ohlcv_from_mysql(
                    "AAA.SZ",
                    start_date="20240101",
                    end_date="20240131",
                    cfg=default_cfg,
                )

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


if __name__ == "__main__":
    main()
