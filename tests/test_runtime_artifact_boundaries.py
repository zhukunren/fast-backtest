from __future__ import annotations

import sys
from pathlib import Path

from core.runtime_layout import (
    get_output_root,
    get_strategy_library_root,
)


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FORBIDDEN_SOURCE_DIRS = (
    ROOT / "ai",
    ROOT / "research",
    ROOT / "projects" / "factor_research",
    ROOT / "strategies" / "_probe_runtime",
    ROOT / "strategies" / "_tmp_reversal_probe",
)


def test_runtime_layout_roots_are_under_output() -> None:
    assert get_output_root(repo_root=ROOT) == ROOT / "output"
    assert get_strategy_library_root(repo_root=ROOT) == ROOT / "output" / "library"


def test_source_tree_runtime_dirs_are_absent() -> None:
    offenders = [
        str(path.relative_to(ROOT)).replace("\\", "/")
        for path in FORBIDDEN_SOURCE_DIRS
        if path.exists()
    ]
    assert offenders == [], f"runtime artifacts leaked into source tree: {offenders}"


def test_active_python_files_do_not_reference_legacy_runtime_dirs() -> None:
    scan_roots = [
        ROOT / "app",
        ROOT / "backtest",
        ROOT / "core",
        ROOT / "strategies",
        ROOT / "tests",
        ROOT / "tools",
        ROOT / "web",
    ]
    legacy_ai_prefix = "a" + "i/"
    forbidden_tokens = [
        legacy_ai_prefix + "frontend" + "_dist",
        legacy_ai_prefix + "output" + "/logs",
        "strategies/_probe" + "_runtime",
        "strategies/_tmp" + "_reversal_probe",
    ]
    offenders: list[str] = []
    current_test = Path(__file__).resolve()
    for scan_root in scan_roots:
        for path in sorted(scan_root.rglob("*.py"), key=lambda item: str(item).casefold()):
            if path.resolve() == current_test:
                continue
            text = path.read_text(encoding="utf-8")
            if any(token in text for token in forbidden_tokens):
                offenders.append(str(path.relative_to(ROOT)).replace("\\", "/"))
    assert offenders == [], f"legacy runtime paths found in active python files: {offenders}"
