from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.local_source import _get_local_data_dir as get_local_source_dir
from data.trade_calendar import _get_local_data_dir as get_trade_calendar_dir
from tests_support import temporary_env


pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("resolver", "label"),
    [
        (get_local_source_dir, "local_source"),
        (get_trade_calendar_dir, "trade_calendar"),
    ],
)
def test_local_data_dir_prefers_local_data_dir_env_over_sample_data_dir(resolver, label: str, tmp_path: Path) -> None:
    local_dir = tmp_path / f"{label}_local"
    sample_dir = tmp_path / f"{label}_sample"
    local_dir.mkdir(parents=True)
    sample_dir.mkdir(parents=True)

    with temporary_env(
        {
            "LOCAL_DATA_DIR": str(local_dir),
            "SAMPLE_DATA_DIR": str(sample_dir),
        },
        reload_config=False,
    ):
        assert resolver() == local_dir.resolve()


@pytest.mark.parametrize(
    ("resolver", "label"),
    [
        (get_local_source_dir, "local_source"),
        (get_trade_calendar_dir, "trade_calendar"),
    ],
)
def test_local_data_dir_uses_sample_data_dir_when_local_data_dir_absent(resolver, label: str, tmp_path: Path) -> None:
    sample_dir = tmp_path / f"{label}_sample"
    sample_dir.mkdir(parents=True)

    with temporary_env(
        {
            "LOCAL_DATA_DIR": None,
            "SAMPLE_DATA_DIR": str(sample_dir),
        },
        reload_config=False,
    ):
        assert resolver() == sample_dir.resolve()
