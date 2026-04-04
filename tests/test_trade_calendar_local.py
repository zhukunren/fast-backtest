from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.exceptions import DataValidationError
from data.trade_calendar import get_trade_calendar
from tests_support import temporary_env


pytestmark = pytest.mark.unit


def test_get_trade_calendar_reads_local_csv_with_trade_date_alias_and_sorts(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    local_dir.mkdir(parents=True)
    pd.DataFrame({"trade_date": ["20240103", "20240102"]}).to_csv(local_dir / "trade_calendar.csv", index=False)

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        cal = get_trade_calendar("20240101", "20240131")

    assert cal["cal_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]


def test_get_trade_calendar_rejects_local_csv_without_supported_date_column(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    local_dir.mkdir(parents=True)
    pd.DataFrame({"not_a_date": ["20240102"]}).to_csv(local_dir / "trade_calendar.csv", index=False)

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        with pytest.raises(DataValidationError, match="trade_calendar.csv 缺少 cal_date 列"):
            get_trade_calendar("20240101", "20240131")


def test_get_trade_calendar_reads_local_csv_with_date_alias(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    local_dir.mkdir(parents=True)
    pd.DataFrame({"date": ["20240105", "20240102", "20240103"]}).to_csv(local_dir / "trade_calendar.csv", index=False)

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        cal = get_trade_calendar("20240101", "20240131")

    assert cal.columns.tolist() == ["cal_date"]
    assert cal["cal_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103", "20240105"]
