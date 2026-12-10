"""Common authoring requests, candidates and backtest summaries for Web tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from web.domains.codex.requests.contract import execution_overrides, normalize_request

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(name="request_data")
def codex_request_data():
    return normalize_request(
        {
            "requirement": "daily momentum",
            "start_date": "20240101",
            "end_date": "20250101",
            "iterations": 3,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "min_return": 1,
            "max_drawdown": 0.3,
            "min_win_rate": 0.5,
        }
    )


@pytest.fixture(name="candidate")
def codex_candidate():
    source = (ROOT / "strategies/templates/iterative_template.py").read_text(encoding="utf-8")
    explanation = {
        "summary": "Test explanation",
        "groups": [{"title": "Rules", "items": [{"title": "Signal", "description": "Daily signal"}]}],
    }
    description = {
        "profile": {
            key: "Test strategy"
            for key in ("title", "summary", "buy_logic", "sell_logic", "position_text", "style_label")
        },
        "runtime": {},
        "buy": ["signal"],
        "sell": ["signal"],
        "indicators": [{"name": "score", "formula": "close"}],
        "investor_explanation": {"buy": explanation, "sell": explanation},
    }
    return {"source": source, "description": json.dumps(description)}


@pytest.fixture(name="summary")
def codex_summary(request_data):
    return {
        "ok": True,
        "status": "completed",
        "objective": {"passed": True},
        "request": {"start_time": "20240101", "end_time": "20250101"},
        "strategy_spec": {"portfolio_num_j": 1, "portfolio_num_i": 1},
        "metrics": {"cum_return": 1.2, "max_drawdown": 0.2, "actual_segment_win_rate": 0.6},
        "execution_contract": execution_overrides(request_data),
        "audit": {"status": "pass"},
        "contract_check": {"ok": True},
    }


def selected_request(request_data, engine, mode="curve", **parameters):
    data = {**request_data, "portfolio_engine": engine, "run_mode": mode, "min_win_rate": None}
    if engine in {"fixed_rebalance", "target_weight"} or mode == "single":
        data.pop("portfolio_num_j")
        data.pop("portfolio_num_i")
    if mode in {"assess", "single"}:
        data.update(min_return=None, max_drawdown=None)
    return normalize_request({**data, **parameters})
