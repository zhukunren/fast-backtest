from __future__ import annotations

import sys
from pathlib import Path

from core.runtime_layout import (
    get_ai_frontend_dist_root,
    get_ai_log_root,
    get_output_root,
    get_research_runs_root,
    get_strategy_library_root,
)


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FORBIDDEN_SOURCE_DIRS = (
    ROOT / "web" / "strategy_library",
    ROOT / "ai" / "frontend_dist",
    ROOT / "ai" / "output" / "logs",
    ROOT / "strategies" / "_probe_runtime",
    ROOT / "strategies" / "_tmp_reversal_probe",
)


def test_runtime_layout_roots_are_under_output_or_research() -> None:
    assert get_output_root(repo_root=ROOT) == ROOT / "output"
    assert get_strategy_library_root(repo_root=ROOT) == ROOT / "output" / "library"
    assert get_ai_frontend_dist_root(repo_root=ROOT) == ROOT / "output" / "ui" / "ai_frontend_dist"
    assert get_ai_log_root(repo_root=ROOT) == ROOT / "output" / "logs" / "ai"
    assert get_research_runs_root(repo_root=ROOT) == ROOT / "research" / "_runs"


def test_source_tree_runtime_dirs_are_absent() -> None:
    offenders = [
        str(path.relative_to(ROOT)).replace("\\", "/")
        for path in FORBIDDEN_SOURCE_DIRS
        if path.exists()
    ]
    assert offenders == [], f"runtime artifacts leaked into source tree: {offenders}"


def test_active_python_files_do_not_reference_legacy_runtime_dirs() -> None:
    scan_roots = [
        ROOT / "ai",
        ROOT / "app",
        ROOT / "backtest",
        ROOT / "core",
        ROOT / "research",
        ROOT / "strategies",
        ROOT / "tests",
        ROOT / "tools",
        ROOT / "web",
    ]
    forbidden_tokens = [
        "web/strategy" + "_library",
        "ai/frontend" + "_dist",
        "ai/output" + "/logs",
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
