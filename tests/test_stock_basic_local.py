from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.exceptions import DataSourceError, DataValidationError
from data.universe_utils import _finalize_stock_basic_aliases, _promote_local_stock_basic_aliases, get_all_stocks
from tests_support import temporary_env


pytestmark = pytest.mark.unit


def test_promote_local_stock_basic_aliases_maps_legacy_column_names() -> None:
    df = _promote_local_stock_basic_aliases(
        pd.DataFrame(
            {
                "ts_code": ["AAA.SZ"],
                "name": ["AAA"],
                "industry": ["计算机"],
            }
        )
    )

    assert df.columns.tolist() == ["stock_code", "stock_name", "industry"]


def test_finalize_stock_basic_aliases_stringifies_columns_before_alias_promotion() -> None:
    df = _finalize_stock_basic_aliases(
        pd.DataFrame(
            {
                "ts_code": ["AAA.SZ"],
                "name": ["AAA"],
                1: ["kept"],
            }
        )
    )

    assert df.columns.tolist() == ["stock_code", "stock_name", "1"]


def test_get_all_stocks_local_normalizes_ts_code_and_name_aliases(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    local_dir.mkdir(parents=True)
    pd.DataFrame(
        {
            "ts_code": ["AAA.SZ", "BBB.SZ"],
            "name": ["AAA", "BBB"],
            "industry": ["计算机", "电子"],
        }
    ).to_csv(local_dir / "stock_basic.csv", index=False)

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        df = get_all_stocks(cfg=None)

    assert df.columns.tolist() == ["stock_code", "stock_name", "industry"]
    assert df["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ"]
    assert df["stock_name"].tolist() == ["AAA", "BBB"]


def test_get_all_stocks_local_rejects_missing_normalized_columns(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    local_dir.mkdir(parents=True)
    pd.DataFrame({"ts_code": ["AAA.SZ"]}).to_csv(local_dir / "stock_basic.csv", index=False)

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        with pytest.raises(DataValidationError, match="stock_basic.csv 缺少列"):
            get_all_stocks(cfg=None)


def test_get_all_stocks_local_requires_stock_basic_csv_path(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    local_dir.mkdir(parents=True)

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        with pytest.raises(DataSourceError, match="stock_basic.csv 不存在") as exc_info:
            get_all_stocks(cfg=None)

    assert str(local_dir / "stock_basic.csv") in str(exc_info.value)


def test_get_all_stocks_tushare_reuses_stock_basic_alias_promotion() -> None:
    seen_token: list[object] = []

    class _FakePro:
        def stock_basic(self, **kwargs):
            assert kwargs["fields"] == "ts_code,symbol,name,area,industry,list_date"
            return pd.DataFrame(
                {
                    "ts_code": ["AAA.SZ", "BBB.SZ"],
                    "name": ["AAA", "BBB"],
                    "industry": ["计算机", "电子"],
                }
            )

    fake_tushare = ModuleType("tushare")

    def _fake_pro_api(token=None):
        seen_token.append(token)
        return _FakePro()

    fake_tushare.pro_api = _fake_pro_api
    cfg = SimpleNamespace(
        tushare=SimpleNamespace(token="fake-token"),
        performance=SimpleNamespace(debug_stock_list=False),
    )

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("data.universe_utils._get_local_data_dir", lambda: None)
        mp.setitem(sys.modules, "tushare", fake_tushare)
        df = get_all_stocks(cfg=cfg)

    assert seen_token == ["fake-token"]
    assert df.columns.tolist() == ["stock_code", "stock_name", "industry"]
    assert df["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ"]
    assert df["stock_name"].tolist() == ["AAA", "BBB"]


def test_get_all_stocks_tushare_accepts_injected_config_loader() -> None:
    seen_token: list[object] = []

    class _FakePro:
        def stock_basic(self, **kwargs):
            return pd.DataFrame({"ts_code": ["AAA.SZ"], "name": ["AAA"]})

    fake_tushare = ModuleType("tushare")
    fake_tushare.pro_api = lambda token=None: seen_token.append(token) or _FakePro()
    cfg = SimpleNamespace(
        tushare=SimpleNamespace(token="loader-token"),
        performance=SimpleNamespace(debug_stock_list=False),
    )

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("data.universe_utils._get_local_data_dir", lambda: None)
        mp.setitem(sys.modules, "tushare", fake_tushare)
        df = get_all_stocks(cfg=None, config_loader=lambda: cfg)

    assert seen_token == ["loader-token"]
    assert df["stock_code"].tolist() == ["AAA.SZ"]


def test_get_all_stocks_tushare_without_token_uses_default_client() -> None:
    seen_token: list[object] = []

    class _FakePro:
        def stock_basic(self, **kwargs):
            assert kwargs["fields"] == "ts_code,symbol,name,area,industry,list_date"
            return pd.DataFrame(
                {
                    "ts_code": ["AAA.SZ"],
                    "name": ["AAA"],
                    "industry": ["计算机"],
                }
            )

    fake_tushare = ModuleType("tushare")

    def _fake_pro_api(token=None):
        seen_token.append(token)
        return _FakePro()

    fake_tushare.pro_api = _fake_pro_api
    cfg = SimpleNamespace(
        tushare=SimpleNamespace(token=""),
        performance=SimpleNamespace(debug_stock_list=False),
    )

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("data.universe_utils._get_local_data_dir", lambda: None)
        mp.setitem(sys.modules, "tushare", fake_tushare)
        df = get_all_stocks(cfg=cfg)

    assert seen_token == [None]
    assert df.columns.tolist() == ["stock_code", "stock_name", "industry"]
    assert df["stock_code"].tolist() == ["AAA.SZ"]
    assert df["stock_name"].tolist() == ["AAA"]
