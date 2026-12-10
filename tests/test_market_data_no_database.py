from __future__ import annotations

import json
import subprocess
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from core.exceptions import DataSourceError, DataValidationError, PriceDataError
from data import market_data
from data.panel_contract import PANEL_CONTRACT

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[1]


def test_installation_manifests_do_not_require_sql_drivers():
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = metadata["project"]
    declarations = list(project["dependencies"])
    for dependencies in project["optional-dependencies"].values():
        declarations.extend(dependencies)
    for filename in ("requirements.txt", "constraints-ci.txt"):
        declarations.extend((ROOT / filename).read_text(encoding="utf-8").splitlines())
    forbidden = ("sqlalchemy", "pymysql", "mysqlclient", "mysql-connector", "mariadb")
    assert not any(line.strip().lower().startswith(forbidden) for line in declarations)


@pytest.fixture
def panel_cfg(tmp_path, monkeypatch):
    monkeypatch.delenv("LOCAL_DATA_DIR", raising=False)
    monkeypatch.delenv("SAMPLE_DATA_DIR", raising=False)
    path = tmp_path / "stock_daily.parquet"
    frame = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "BBB.SZ", "AAA.SZ"],
            "trade_date": ["20240103", "20240102", "20240102"],
            "open": [11.0, 20.0, 10.0],
            "high": [12.0, 21.0, 11.0],
            "low": [10.0, 19.0, 9.0],
            "close": [11.5, 20.5, 10.5],
            "volume": [1000, 2000, 1100],
            "amount": [11500.0, 41000.0, 11550.0],
        }
    )
    frame.to_parquet(path, index=False)
    path.with_suffix(".manifest.json").write_text(
        json.dumps(
            {
                "rows": 3,
                "stocks": 2,
                "min_trade_date": "2024-01-02",
                "max_trade_date": "2024-01-03",
                "duplicate_keys": 0,
                "columns": list(frame.columns),
            }
        ),
        encoding="utf-8",
    )
    return SimpleNamespace(
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(source="parquet", path=str(path), daily_fields=("amount",)),
    )


def test_single_stock_reads_panel_and_preserves_fields_window_and_order(panel_cfg):
    frame = market_data.read_ohlcv("AAA.SZ", start_date="20240102", end_date="20240103", cfg=panel_cfg)
    assert frame["trade_date"].tolist() == [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]
    assert frame["close"].tolist() == [10.5, 11.5]
    assert frame["amount"].tolist() == [11550.0, 11500.0]
    assert frame["volume"].tolist() == [1100, 1000]


def test_etf_reads_the_same_prepared_panel(panel_cfg):
    frame = market_data.read_ohlcv("AAA.SZ", symbol_type="etf", cfg=panel_cfg)
    assert frame["close"].tolist() == [10.5, 11.5]


def test_single_stock_retains_optional_historical_names(panel_cfg):
    path = Path(panel_cfg.panel.path)
    frame = pd.read_parquet(path)
    frame["stock_name"] = ["ST测试", "普通股票", "ST测试"]
    frame.to_parquet(path, index=False)
    manifest_path = path.with_suffix(".manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["columns"].append("stock_name")
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    result = market_data.read_ohlcv("AAA.SZ", cfg=panel_cfg)
    assert result["stock_name"].tolist() == ["ST测试", "ST测试"]


def test_checked_in_default_fields_are_available_from_the_online_collector():
    from config import load_config
    from tools._support.data.panel_daily_sources import DEFAULT_STOCK_COLUMNS

    assert set(load_config().panel.daily_fields).issubset(DEFAULT_STOCK_COLUMNS)


def test_stock_availability_uses_one_panel_read(panel_cfg, monkeypatch):
    import data.market_panel as panel

    original = panel.read_price_panel
    calls = []

    def read(*args, **kwargs):
        calls.append(args[0])
        return original(*args, **kwargs)

    monkeypatch.setattr(panel, "read_price_panel", read)
    result = market_data.probe_ohlcv_availability(
        ["aaa.sz", "BBB.SZ", "MISSING.SZ", "BBB.SZ"], start_date="20240103", end_date="20240103", cfg=panel_cfg
    )
    assert result == {"aaa.sz": True, "BBB.SZ": False, "MISSING.SZ": False}
    assert len(calls) == 1


def test_missing_stock_and_missing_panel_fail_explicitly(panel_cfg):
    with pytest.raises(PriceDataError, match="没有请求区间"):
        market_data.read_ohlcv("MISSING.SZ", cfg=panel_cfg)
    Path(panel_cfg.panel.path).unlink()
    with pytest.raises(DataSourceError, match="路径不存在"):
        market_data.read_ohlcv("AAA.SZ", cfg=panel_cfg)


def test_missing_configured_field_is_not_silently_dropped(panel_cfg):
    panel_cfg.panel.daily_fields = ("missing_field",)
    with pytest.raises(DataValidationError, match="缺少请求列"):
        market_data.read_ohlcv("AAA.SZ", cfg=panel_cfg)


@pytest.mark.parametrize("field", ["a b", "a;b", "a`b", "../column", "close--comment"])
def test_panel_column_validation_retains_identifier_boundary(field):
    with pytest.raises(DataValidationError, match="非法 panel column"):
        PANEL_CONTRACT.normalize_requested_columns([field])


def test_offline_engine_chain_runs_with_all_sql_drivers_blocked():
    script = """
import importlib.abc
import sys

attempts = []
class NoSQLDrivers(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in {"sqlalchemy", "pymysql", "MySQLdb", "mysql", "mariadb"}:
            attempts.append(fullname)
            raise AssertionError("Removed database dependency: " + fullname)

sys.meta_path.insert(0, NoSQLDrivers())
from config import get_config
from app.offline_smoke_service import run_offline_smoke_backtest
assert not hasattr(get_config(), "mysql")
run = run_offline_smoke_backtest()
assert not run.result.payload.equity_curve.empty
assert not attempts, attempts
print("DATABASE_FREE_OFFLINE_PASS")
"""
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "DATABASE_FREE_OFFLINE_PASS" in result.stdout
