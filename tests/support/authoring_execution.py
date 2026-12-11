"""Resolve test input at the host boundary before calling pure authoring code."""

from backtest.engines.contracts import resolve_execution
from tools.agent_strategy_backtest import summary_execution


def execution_for_request(request):
    return resolve_execution(request.get("portfolio_engine"), request.get("run_mode", "curve"))


def execution_for_summary(summary, request=None):
    return execution_for_request(request) if request is not None else summary_execution(summary)
