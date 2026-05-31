from __future__ import annotations

import pytest

from tools.v2_rule_acceptance_matrix import run_matrix


pytestmark = pytest.mark.unit


def test_v2_rule_acceptance_matrix_covers_weighting_and_managed_exit() -> None:
    payload = run_matrix()
    cases = {item["case_id"]: item for item in payload["cases"]}

    assert payload["summary"]["completed"] == 3
    assert cases["score_weighted_topn"]["orders"][0]["source"] == "score_weighted_topn_policy"
    assert cases["score_weighted_topn"]["orders"][0]["target_weight"] == pytest.approx(0.375)
    managed_orders = cases["managed_exit_take_profit"]["orders"]
    assert any(order["reason"] == "managed_exit" for order in managed_orders)
    assert any(order["managed_exit_reasons"] == ("take_profit",) for order in managed_orders)
