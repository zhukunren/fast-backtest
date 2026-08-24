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


def test_get_all_stocks_local_accepts_case_insensitive_columns_and_drops_blank_codes(
    tmp_path: Path,
) -> None:
    local_dir = tmp_path / "sample"
    local_dir.mkdir(parents=True)
    pd.DataFrame(
        {
            "TS_CODE": [None, "bbb.sz", "AAA.SZ"],
            "NAME": ["missing", "BBB", None],
        }
    ).to_csv(local_dir / "stock_basic.csv", index=False)

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        df = get_all_stocks(cfg=None)

    assert df["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ"]
    assert df["stock_name"].tolist() == ["", "BBB"]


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


def _panel_cfg(tmp_path: Path, *, panel_path: str = "data/panel_cache/stock_daily.parquet") -> SimpleNamespace:
    return SimpleNamespace(
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(path=panel_path),
        performance=SimpleNamespace(debug_stock_list=False),
        tushare=SimpleNamespace(token=""),
    )


def test_get_all_stocks_reads_panel_sidecar_without_token(tmp_path: Path) -> None:
    path = tmp_path / "data" / "panel_cache" / "stock_basic.csv"
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "ts_code": ["BBB.SZ", "AAA.SZ"],
            "name": ["BBB", "AAA"],
            "industry": ["电子", "计算机"],
        }
    ).to_csv(path, index=False)

    with temporary_env(
        {"LOCAL_DATA_DIR": None, "SAMPLE_DATA_DIR": None, "STOCK_BASIC_PATH": None},
        reload_config=False,
    ):
        df = get_all_stocks(cfg=_panel_cfg(tmp_path))

    assert df["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ"]
    assert df["stock_name"].tolist() == ["AAA", "BBB"]


def test_get_all_stocks_reads_sidecar_inside_partitioned_panel_directory(tmp_path: Path) -> None:
    panel_dir = tmp_path / "data" / "panel_cache" / "stock_daily"
    panel_dir.mkdir(parents=True)
    pd.DataFrame(
        {
            "ts_code": ["BBB.SZ", "AAA.SZ"],
            "name": ["BBB", "AAA"],
        }
    ).to_csv(panel_dir / "stock_basic.csv", index=False)

    with temporary_env(
        {"LOCAL_DATA_DIR": None, "SAMPLE_DATA_DIR": None, "STOCK_BASIC_PATH": None},
        reload_config=False,
    ):
        df = get_all_stocks(
            cfg=_panel_cfg(tmp_path, panel_path="data/panel_cache/stock_daily")
        )

    assert df["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ"]


def test_get_all_stocks_uses_parent_for_existing_panel_file_without_suffix(tmp_path: Path) -> None:
    panel_path = tmp_path / "panel"
    panel_path.write_bytes(b"fixture")
    pd.DataFrame({"ts_code": ["AAA.SZ"], "name": ["AAA"]}).to_csv(
        tmp_path / "stock_basic.csv",
        index=False,
    )

    with temporary_env(
        {"LOCAL_DATA_DIR": None, "SAMPLE_DATA_DIR": None, "STOCK_BASIC_PATH": None},
        reload_config=False,
    ):
        df = get_all_stocks(
            cfg=_panel_cfg(tmp_path, panel_path="panel"),
        )

    assert df["stock_code"].tolist() == ["AAA.SZ"]


def test_get_all_stocks_accepts_injected_config_loader(tmp_path: Path) -> None:
    path = tmp_path / "data" / "panel_cache" / "stock_basic.csv"
    path.parent.mkdir(parents=True)
    pd.DataFrame({"ts_code": ["AAA.SZ"], "name": ["AAA"]}).to_csv(path, index=False)

    with temporary_env(
        {"LOCAL_DATA_DIR": None, "SAMPLE_DATA_DIR": None, "STOCK_BASIC_PATH": None},
        reload_config=False,
    ):
        df = get_all_stocks(cfg=None, config_loader=lambda: _panel_cfg(tmp_path))

    assert df["stock_code"].tolist() == ["AAA.SZ"]


def test_get_all_stocks_missing_sidecar_does_not_call_tushare(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    seen_token: list[object] = []
    fake_tushare = ModuleType("tushare")
    fake_tushare.pro_api = lambda token=None: seen_token.append(token) or SimpleNamespace()
    monkeypatch.setitem(sys.modules, "tushare", fake_tushare)

    with temporary_env(
        {"LOCAL_DATA_DIR": None, "SAMPLE_DATA_DIR": None, "STOCK_BASIC_PATH": None},
        reload_config=False,
    ), pytest.raises(DataSourceError, match="完整数据包"):
        get_all_stocks(cfg=_panel_cfg(tmp_path))

    assert seen_token == []
