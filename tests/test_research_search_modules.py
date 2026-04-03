from __future__ import annotations

import importlib
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_research_search_modules_live_under_research_package() -> None:
    module_names = [
        "research.search_broad_template_candidates",
        "research.search_focus_medium_frontier",
        "research.search_ge2_highwin_reversal_candidates",
        "research.search_gen1005_return_extension",
        "research.search_portfolio_ge2_candidates",
    ]
    imported = [importlib.import_module(name) for name in module_names]

    assert sorted((ROOT / "tools").glob("search_*.py"), key=lambda p: str(p).casefold()) == []
    assert "research\\_runs" in str(imported[0].OUTPUT_ROOT)
    assert "research\\_runs" in str(imported[1].PROBE_ROOT)
    assert "research\\_runs" in str(imported[2].OUTPUT_ROOT)
    assert "research\\_runs" in str(imported[3].OUTPUT_ROOT)
    assert "research\\_runs" in str(imported[4].OUTPUT_ROOT)
