from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from projects.factor_research.factors import get_factor_meta, get_factor_source_path, load_factor


def test_load_builtin_factor_module() -> None:
    module = load_factor("projects.factor_research.factors.builtin.price_volume_trend")
    meta = get_factor_meta(module)
    source_path = get_factor_source_path(module)

    assert meta.name == "price_volume_trend"
    assert meta.direction == "higher_better"
    assert source_path is not None
    assert source_path.name == "price_volume_trend.py"


def test_load_factor_rejects_unsafe_import() -> None:
    tmp_dir = ROOT / "_pytest_tmp" / "factor_loader"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    factor_path = tmp_dir / "unsafe_factor.py"
    factor_path.write_text(
        "import os\n"
        "FACTOR_META = {'name': 'unsafe_factor'}\n"
        "def build_factor(df):\n"
        "    return df.assign(factor_score=1.0)\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="factor_unsafe_import"):
        load_factor(str(factor_path))
