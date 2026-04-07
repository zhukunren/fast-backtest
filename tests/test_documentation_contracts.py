from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


pytestmark = pytest.mark.unit


DOC_CONTRACTS = {
    ROOT / "docs" / "README.md": {
        "active_plan": "`docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md`",
        "current_architecture": "`docs/architecture/CURRENT_ARCHITECTURE.md`",
        "curated_runner": "`tools/run_curated_regression.py`",
        "archive_index": "`docs/archive/README.md`",
        "quick_regression_heading": "当前固定快速回归入口建议分三组维护：",
    },
    ROOT / "docs" / "architecture" / "README.md": {
        "active_plan": "`docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md`",
        "current_architecture": "`docs/architecture/CURRENT_ARCHITECTURE.md`",
        "curated_runner": "`tools/run_curated_regression.py`",
        "archive_index": "`docs/archive/README.md`",
        "quick_regression_heading": "固定快速回归清单建议分三组执行：",
    },
    ROOT / "docs" / "architecture" / "MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md": {
        "curated_runner": "`tools/run_curated_regression.py`",
        "quick_regression_heading": "当前固定快速回归入口建议分三组维护：",
    },
}


def _extract_powershell_block(path: Path, heading: str) -> str:
    text = path.read_text(encoding="utf-8")
    heading_index = text.index(heading)
    block_start = text.index("```powershell", heading_index)
    block_end = text.index("```", block_start + len("```powershell"))
    return text[block_start:block_end + 3].strip()


def test_docs_indexes_keep_current_source_of_truth_links() -> None:
    for path, contract in DOC_CONTRACTS.items():
        text = path.read_text(encoding="utf-8")
        active_plan = contract.get("active_plan")
        current_architecture = contract.get("current_architecture")
        curated_runner = contract.get("curated_runner")
        archive_index = contract.get("archive_index")
        if active_plan is not None:
            assert active_plan in text, f"{path.relative_to(ROOT)} should point to the active maintainability plan"
        if current_architecture is not None:
            assert current_architecture in text, f"{path.relative_to(ROOT)} should point to CURRENT_ARCHITECTURE.md"
        if curated_runner is not None:
            assert curated_runner in text, f"{path.relative_to(ROOT)} should mention the curated regression runner"
        if archive_index is not None:
            assert archive_index in text, f"{path.relative_to(ROOT)} should point to the archive index"


def test_quick_regression_blocks_stay_in_sync_across_docs() -> None:
    expected_block: str | None = None
    for path in (
        ROOT / "docs" / "README.md",
        ROOT / "docs" / "architecture" / "README.md",
        ROOT / "docs" / "architecture" / "MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md",
    ):
        heading = DOC_CONTRACTS[path]["quick_regression_heading"]
        block = _extract_powershell_block(path, heading)
        if expected_block is None:
            expected_block = block
            continue
        assert block == expected_block, f"{path.relative_to(ROOT)} quick regression block drifted from the canonical list"


def test_claude_md_tracks_current_strategy_and_result_paths() -> None:
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")

    assert "strategies/qualified/" not in text
    assert "qualified/" not in text
    assert "backtest/portfolio_stage.py" not in text
    assert "backtest/run_result.py" not in text
    assert "strategies/validated/" in text
    assert "results.py" in text
