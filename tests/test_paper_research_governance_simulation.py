from __future__ import annotations

import json
import math
import random
import statistics
from copy import deepcopy
from pathlib import Path

import pytest

from tools.paper_research_governance_simulation import (
    POLICIES,
    _canonical_sha256,
    _evaluate_policy,
    _generate_campaign,
    _replay_audit_ledger,
    _serialize_report,
    main,
    run_simulation,
)


@pytest.fixture(scope="module")
def simulation_report() -> dict:
    return run_simulation(seed=20260719, campaigns=3_000)


def test_common_draws_preserve_equal_candidate_and_request_opportunity_budgets(
    simulation_report: dict,
) -> None:
    assert simulation_report["schema_version"] == "paper-research-governance-simulation.v2"
    assert simulation_report["design"]["common_random_numbers"] is True
    expected_policies = {policy.name for policy in POLICIES}

    for scenario in simulation_report["scenarios"].values():
        assert set(scenario["policy_results"]) == expected_policies
        assert len(scenario["common_campaign_draws_sha256"]) == 64
        candidate_budgets = {
            result["candidate_search_budget"]["total_candidate_evaluations"]
            for result in scenario["policy_results"].values()
        }
        attempted_query_budgets = {
            result["holdout_queries"]["attempted_total"]
            for result in scenario["policy_results"].values()
        }
        assert candidate_budgets == {3_000 * 20}
        assert attempted_query_budgets == {3_000 * 20 * 3}


def test_clean_all_null_fwer_matches_query_reuse_mechanism(simulation_report: dict) -> None:
    results = simulation_report["scenarios"]["all_null"]["policy_results"]
    theoretical = simulation_report["theoretical_clean_references"]

    assert results["ungoverned"]["holdout_queries"]["allowed_mean_per_campaign"] == 60.0
    assert results["static_only"]["holdout_queries"]["allowed_mean_per_campaign"] == 60.0
    assert results["provenance_only"]["holdout_queries"]["allowed_mean_per_campaign"] == 60.0
    assert results["governance_only"]["holdout_queries"]["allowed_mean_per_campaign"] == 20.0
    assert results["full_control_plane"]["holdout_queries"]["allowed_mean_per_campaign"] == 20.0

    ungoverned_fwer = results["ungoverned"]["family_wise_error_rate"]["rate"]
    full_fwer = results["full_control_plane"]["family_wise_error_rate"]["rate"]
    assert ungoverned_fwer > full_fwer
    assert results["static_only"]["family_wise_error_rate"]["rate"] == ungoverned_fwer
    assert results["provenance_only"]["family_wise_error_rate"]["rate"] == ungoverned_fwer
    assert results["governance_only"]["family_wise_error_rate"]["rate"] == full_fwer
    assert results["full_control_plane"]["family_wise_error_rate"]["wilson_95_ci"][1] < 0.065
    reused_interval = results["ungoverned"]["family_wise_error_rate"]["wilson_95_ci"]
    governed_interval = results["full_control_plane"]["family_wise_error_rate"]["wilson_95_ci"]
    assert reused_interval[0] <= theoretical["reused_holdout_all_null_fwer"] <= reused_interval[1]
    assert governed_interval[0] <= theoretical["governed_all_null_fwer"] <= governed_interval[1]


def test_one_signal_power_and_null_co_promotion_are_separate(simulation_report: dict) -> None:
    results = simulation_report["scenarios"]["one_honest_signal"]["policy_results"]
    theoretical = simulation_report["theoretical_clean_references"]

    assert results["ungoverned"]["power"]["rate"] > results["full_control_plane"]["power"]["rate"]
    assert results["ungoverned"]["null_co_promotion_rate"]["rate"] > results["full_control_plane"][
        "null_co_promotion_rate"
    ]["rate"]
    assert results["static_only"]["power"] == results["ungoverned"]["power"]
    assert results["provenance_only"]["power"] == results["ungoverned"]["power"]
    assert results["governance_only"]["power"] == results["full_control_plane"]["power"]
    assert len(results["full_control_plane"]["power"]["wilson_95_ci"]) == 2
    reused_interval = results["ungoverned"]["power"]["wilson_95_ci"]
    governed_interval = results["full_control_plane"]["power"]["wilson_95_ci"]
    assert reused_interval[0] <= theoretical["reused_holdout_signal_power"] <= reused_interval[1]
    assert governed_interval[0] <= theoretical["governed_signal_power"] <= governed_interval[1]


def test_forced_integrity_stress_separates_leak_static_and_binding_gates(
    simulation_report: dict,
) -> None:
    results = simulation_report["scenarios"]["integrity_stress"]["policy_results"]

    for name in ("ungoverned", "static_only", "provenance_only"):
        assert results[name]["holdout_reuse_leak_promotion"]["per_campaign"]["rate"] == 1.0
    for name in ("governance_only", "full_control_plane"):
        assert results[name]["holdout_reuse_leak_promotion"]["per_campaign"]["rate"] == 0.0

    for name in ("ungoverned", "provenance_only", "governance_only"):
        assert results[name]["invalid_source_promotion"]["per_campaign"]["rate"] == 1.0
    for name in ("static_only", "full_control_plane"):
        assert results[name]["invalid_source_promotion"]["per_campaign"]["rate"] == 0.0

    for name in ("ungoverned", "static_only", "governance_only"):
        assert results[name]["wrong_source_promotion"]["per_campaign"]["rate"] == 1.0
    for name in ("provenance_only", "full_control_plane"):
        assert results[name]["wrong_source_promotion"]["per_campaign"]["rate"] == 0.0
        assert results[name]["source_swap_blocking"]["rate"] == 1.0
    assert results["governance_only"]["source_swap_blocking"]["rate"] == 0.0
    assert results["full_control_plane"]["wrong_source_promotion"]["per_campaign"]["interval"] is None


def test_audit_reconstruction_reports_exact_and_component_success(simulation_report: dict) -> None:
    results = simulation_report["scenarios"]["integrity_stress"]["policy_results"]

    assert results["full_control_plane"]["audit_reconstruction_success"]["rate"] == 1.0
    for name in ("ungoverned", "static_only", "provenance_only", "governance_only"):
        assert results[name]["audit_reconstruction_success"]["rate"] == 0.0
    assert results["static_only"]["audit_component_availability"]["static_assessments"]["rate"] == 1.0
    assert results["provenance_only"]["audit_component_availability"]["promotion_bindings"]["rate"] == 1.0
    assert results["governance_only"]["audit_component_availability"]["authorization_state"]["rate"] == 1.0
    assert results["governance_only"]["audit_component_availability"]["static_assessments"]["rate"] == 0.0


def test_audit_replay_rejects_tampered_transition_and_blocked_swap_is_not_promoted() -> None:
    familywise_alpha = 0.05
    candidate_budget = 20
    critical_z = statistics.NormalDist().inv_cdf(1.0 - familywise_alpha / candidate_budget)
    full_policy = next(policy for policy in POLICIES if policy.name == "full_control_plane")
    draw = _generate_campaign(
        random.Random(17),
        scenario="integrity_stress",
        campaign_index=0,
        candidate_budget=candidate_budget,
        holdout_requests=3,
        honest_effect=3.0,
        critical_z=critical_z,
        stress_margin_z=0.5,
    )
    outcome = _evaluate_policy(
        draw,
        policy=full_policy,
        familywise_alpha=familywise_alpha,
        critical_z=critical_z,
        holdout_requests=3,
    )

    promotion_decisions = outcome["_audit_expected_snapshot"]["promotion_decisions"]
    blocked = [item for item in promotion_decisions if item["decision"] == "BLOCKED"]
    accepted = [item for item in promotion_decisions if item["decision"] == "ACCEPTED"]
    assert len(blocked) == 1
    assert outcome["promoted_candidate_count"] == len(accepted)
    assert outcome["audit_reconstruction"] is True

    tampered = deepcopy(outcome["_audit_ledger"])
    tampered["authorization_state"]["freeze_event"]["to_status"] = "open"
    assert not _replay_audit_ledger(
        tampered,
        expected_snapshot=outcome["_audit_expected_snapshot"],
    )


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"honest_effect": math.inf}, "honest_effect must be finite"),
        ({"honest_effect": math.nan}, "honest_effect must be finite"),
        ({"stress_margin_z": math.nan}, "stress_margin_z must be finite"),
        ({"familywise_alpha": 1e-20}, "below floating-point resolution"),
    ],
)
def test_non_finite_or_unresolvable_parameters_fail_closed(overrides: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        run_simulation(campaigns=1, **overrides)
    with pytest.raises(ValueError):
        _serialize_report({"not_json": math.nan})


def test_simulation_and_cli_json_are_deterministic(tmp_path: Path, capsys) -> None:
    first = run_simulation(seed=91, campaigns=80)
    second = run_simulation(seed=91, campaigns=80)
    changed = run_simulation(seed=92, campaigns=80)

    assert first == second
    assert first["deterministic_results_sha256"] != changed["deterministic_results_sha256"]
    assert first["design_sha256"] == _canonical_sha256(first["design"])
    unhashed = dict(first)
    expected_hash = unhashed.pop("deterministic_results_sha256")
    assert expected_hash == _canonical_sha256(unhashed)
    assert (
        first["scenarios"]["all_null"]["common_campaign_draws_sha256"]
        != changed["scenarios"]["all_null"]["common_campaign_draws_sha256"]
    )

    output = tmp_path / "simulation.json"
    rc = main(["--seed", "91", "--campaigns", "80", "--output", str(output)])
    stdout_report = json.loads(capsys.readouterr().out)
    file_report = json.loads(output.read_text(encoding="utf-8"))

    assert rc == 0
    assert stdout_report == file_report == first
