from __future__ import annotations

import inspect
from pathlib import Path

from app.backtest_session_service import run_backtest_session_with_overrides


ROOT = Path(__file__).resolve().parents[1]


def test_shared_price_cache_lives_under_core_not_research() -> None:
    assert (ROOT / "core" / "shared_price_cache.py").is_file()
    assert not (ROOT / "research" / "common" / "shared_price_cache.py").exists()


def test_backtest_session_service_exposes_small_override_signature() -> None:
    params = list(inspect.signature(run_backtest_session_with_overrides).parameters)
    assert params[:2] == ["base_cfg", "overrides"]
    assert "print_summary" in params
