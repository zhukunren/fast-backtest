from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.exceptions import DataValidationError
from data.universe_utils import _promote_local_stock_basic_aliases, get_all_stocks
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
        df = get_all_stocks()

    assert df.columns.tolist() == ["stock_code", "stock_name", "industry"]
    assert df["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ"]
    assert df["stock_name"].tolist() == ["AAA", "BBB"]


def test_get_all_stocks_local_rejects_missing_normalized_columns(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    local_dir.mkdir(parents=True)
    pd.DataFrame({"ts_code": ["AAA.SZ"]}).to_csv(local_dir / "stock_basic.csv", index=False)

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        with pytest.raises(DataValidationError, match="stock_basic.csv 缺少列"):
            get_all_stocks()
