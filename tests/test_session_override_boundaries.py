from __future__ import annotations

import inspect

from app.backtest_session_service import run_backtest_session_with_overrides


def test_backtest_session_service_exposes_small_override_signature() -> None:
    params = list(inspect.signature(run_backtest_session_with_overrides).parameters)
    assert params[:2] == ["base_cfg", "overrides"]
    assert "print_summary" in params
