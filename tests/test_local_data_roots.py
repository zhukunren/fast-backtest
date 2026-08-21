from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.local_source import _get_local_data_dir as get_local_source_dir
from tests_support import temporary_env


pytestmark = pytest.mark.unit


def test_local_data_dir_prefers_local_data_dir_env_over_sample_data_dir(tmp_path: Path) -> None:
    local_dir = tmp_path / "local_source_local"
    sample_dir = tmp_path / "local_source_sample"
    local_dir.mkdir(parents=True)
    sample_dir.mkdir(parents=True)

    with temporary_env(
        {
            "LOCAL_DATA_DIR": str(local_dir),
            "SAMPLE_DATA_DIR": str(sample_dir),
        },
        reload_config=False,
    ):
        assert get_local_source_dir() == local_dir.resolve()


def test_local_data_dir_uses_sample_data_dir_when_local_data_dir_absent(tmp_path: Path) -> None:
    sample_dir = tmp_path / "local_source_sample"
    sample_dir.mkdir(parents=True)

    with temporary_env(
        {
            "LOCAL_DATA_DIR": None,
            "SAMPLE_DATA_DIR": str(sample_dir),
        },
        reload_config=False,
    ):
        assert get_local_source_dir() == sample_dir.resolve()
