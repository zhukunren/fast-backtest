"""Compatibility of the CLI exports and its pure feedback implementation."""

import pytest

from tools import agent_strategy_backtest as runner
from tools._support import agent_backtest_feedback as feedback


@pytest.mark.parametrize(
    "name",
    [
        "FIRST_CLASS_EVIDENCE",
        "_status_value",
        "_contract_has_errors",
        "_derive_iteration_suggestion",
        "_with_advisory_suggestion_fields",
        "_failure_iteration_suggestion",
        "parse_min_slots",
        "evaluate_objective",
    ],
)
def test_runner_preserves_feedback_exports(name):
    assert getattr(runner, name) is getattr(feedback, name)


def test_objective_json_contract():
    result = runner.evaluate_objective(
        metrics={"cum_return": 3.1, "actual_segment_win_rate": 0.61},
        strategy_spec={"portfolio_num_j": 3, "portfolio_num_i": 3},
        min_return=3,
        min_win_rate=0.6,
        min_slots=(3, 3),
    )
    assert result == {
        "requested": {"min_return": 3, "min_win_rate": 0.6, "min_slots": {"portfolio_num_j": 3, "portfolio_num_i": 3}},
        "checks": [
            {"name": "cum_return", "actual": 3.1, "operator": ">=", "threshold": 3, "passed": True},
            {"name": "actual_segment_win_rate", "actual": 0.61, "operator": ">=", "threshold": 0.6, "passed": True},
            {
                "name": "portfolio_slots",
                "actual": {"portfolio_num_j": 3, "portfolio_num_i": 3},
                "operator": ">=",
                "threshold": {"portfolio_num_j": 3, "portfolio_num_i": 3},
                "passed": True,
            },
        ],
        "passed": True,
        "unmet": [],
    }


def test_missing_metric_does_not_pass_and_no_target_is_not_qualified():
    assert runner.evaluate_objective(metrics={}, strategy_spec={}, min_return=3)["unmet"] == ["cum_return"]
    assert runner.evaluate_objective(metrics={}, strategy_spec={})["passed"] is None


def test_advisory_feedback_keeps_protocol_rejection():
    result = runner._derive_iteration_suggestion(
        runtime_ok=True,
        objective={"passed": True},
        contract_check={"status": "fail"},
        audit={"status": "pass"},
        robustness={"status": "pass"},
    )
    assert result["suggested_decision"] == "reject"
    assert result["promotable"] is False
    wrapped = runner._with_advisory_suggestion_fields(result)
    assert wrapped["decision_authority"] == "advisory"
