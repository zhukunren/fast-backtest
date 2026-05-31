from __future__ import annotations

import pytest

from tools.v2_rule_acceptance_matrix import run_matrix, run_rule_profile_smoke
from engine_v2.rules import build_cn_a_share_cash_v1_template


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


def test_v2_rule_acceptance_matrix_can_smoke_external_rule_profile() -> None:
    profile = build_cn_a_share_cash_v1_template()

    record = run_rule_profile_smoke(profile, rule_reference="unit_test_rule")
    payload = run_matrix(rule_profile=profile, rule_reference="unit_test_rule")
    cases = {item["case_id"]: item for item in payload["cases"]}

    assert record["case_id"] == "external_rule_profile"
    assert record["rule_reference"] == "unit_test_rule"
    assert record["rule_profile_summary"]["template_id"] == "cn_a_share_cash_v1"
    assert payload["case_count"] == 4
    assert cases["external_rule_profile"]["rule_reference"] == "unit_test_rule"
