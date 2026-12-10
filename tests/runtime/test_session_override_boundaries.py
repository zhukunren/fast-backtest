from __future__ import annotations

import inspect

from app.backtest_session_service import run_backtest_session


def test_backtest_session_service_accepts_one_request_and_explicit_execution_services() -> None:
    params = inspect.signature(run_backtest_session).parameters
    assert list(params) == [
        "request",
        "raw_print",
        "print_summary",
        "bootstrap",
        "summary",
        "diagnostics",
        "runtime_host",
        "engine_catalog",
    ]
    assert params["request"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert all(
        parameter.kind is inspect.Parameter.KEYWORD_ONLY for name, parameter in params.items() if name != "request"
    )
