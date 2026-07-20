from __future__ import annotations

import json
import math

import pytest

from tools.paper_q3_power_sensitivity import (
    PowerSensitivityError,
    canonical_sha256,
    main,
    minimum_positive_clusters_for_support,
    run_power_sensitivity,
)


def _small_report(**overrides):
    parameters = {
        "seed": 91,
        "simulation_draws": 1_500,
        "baseline_rates": (0.20,),
        "mean_improvements": (0.0, 0.025, 0.05),
        "profile_ids": ("homogeneous",),
        "sesoi": 0.05,
    }
    parameters.update(overrides)
    return run_power_sensitivity(**parameters)


def test_exact_cluster_bootstrap_support_threshold_matches_frozen_rule() -> None:
    threshold = minimum_positive_clusters_for_support(task_clusters=60, confidence=0.95)

    assert threshold["minimum_positive_task_clusters"] == 4
    assert threshold["zero_mass_at_threshold"] < threshold["alpha_lower_tail"]
    assert threshold["zero_mass_one_cluster_below_threshold"] >= threshold["alpha_lower_tail"]


def test_power_report_is_deterministic_hash_bound_and_monotone() -> None:
    first = _small_report()
    second = _small_report()
    changed_seed = _small_report(seed=92)

    assert first == second
    assert first["deterministic_results_sha256"] != changed_seed["deterministic_results_sha256"]
    unhashed = dict(first)
    expected_hash = unhashed.pop("deterministic_results_sha256")
    assert canonical_sha256(unhashed) == expected_hash

    rows = first["results_at_n_60"]
    powers = [row["support_probability"] for row in rows]
    assert powers == sorted(powers)
    assert rows[0]["mean_improvement"] == 0.0
    assert rows[0]["support_probability"] == 0.0
    assert rows[-1]["support_probability"] > rows[1]["support_probability"]
    assert math.isclose(rows[-1]["mean_observed_rate_difference"], 0.05, abs_tol=0.01)


def test_profiles_preserve_means_and_report_minimal_effect_sensitivity() -> None:
    report = run_power_sensitivity(
        seed=77,
        simulation_draws=1_000,
        baseline_rates=(0.30,),
        mean_improvements=(0.0, 0.025, 0.05),
        profile_ids=("homogeneous", "moderate_task_provider", "concentrated_one_third"),
        sesoi=0.05,
    )

    assert report["design"] == {
        "arms": ["contract_one_shot", "contract_bounded_repair"],
        "comparison": "contract_bounded_repair minus contract_one_shot",
        "confidence_level": 0.95,
        "providers": 2,
        "replicates_per_task_provider": 2,
        "task_clusters": 60,
        "task_contribution": "Mean of four paired binary differences across two fixed providers and two replicates.",
        "task_weighting": "Equal weight for each of 60 fixed task clusters.",
    }
    at_sesoi = [row for row in report["results_at_n_60"] if row["mean_improvement"] == 0.05]
    assert len(at_sesoi) == 3
    for row in at_sesoi:
        target_provider_mean = sum(
            provider["target_mean_improvement"] for provider in row["provider_stratified"]
        ) / 2
        assert math.isclose(target_provider_mean, 0.05, abs_tol=1e-10)
        assert len(row["support_probability_wilson_95_ci"]) == 2

    concentrated = next(
        row for row in at_sesoi if row["heterogeneity_profile"] == "concentrated_one_third"
    )
    provider_effects = [
        provider["target_mean_improvement"] for provider in concentrated["provider_stratified"]
    ]
    assert provider_effects[0] < provider_effects[1]
    assert len(report["minimal_effect_sensitivity"]) == 3
    assert "not profitability" in " ".join(report["limitations"])
    assert "population" in " ".join(report["prohibited_interpretations"])


def test_cli_writes_the_same_validated_artifact(tmp_path) -> None:
    output = tmp_path / "power.json"
    returncode = main(
        [
            "--seed",
            "19",
            "--simulation-draws",
            "200",
            "--baseline-rates",
            "0.2",
            "--mean-improvements",
            "0,0.05",
            "--profiles",
            "homogeneous",
            "--sesoi",
            "0.05",
            "--output",
            str(output),
        ]
    )

    assert returncode == 0
    payload = json.loads(output.read_text(encoding="utf-8"))
    unhashed = dict(payload)
    expected_hash = unhashed.pop("deterministic_results_sha256")
    assert canonical_sha256(unhashed) == expected_hash
    assert payload["design_binding"]["checks"]["providers"] is True


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"simulation_draws": 99}, "at least 100"),
        ({"baseline_rates": ()}, "baseline rates"),
        ({"mean_improvements": (0.05, 0.0)}, "unique and sorted"),
        ({"mean_improvements": (0.0, 0.025), "sesoi": 0.05}, "sesoi must appear"),
        ({"profile_ids": ("unknown",)}, "unknown heterogeneity"),
        ({"target_support": 1.0}, "target_support"),
    ],
)
def test_invalid_sensitivity_design_is_rejected(overrides, message: str) -> None:
    with pytest.raises(PowerSensitivityError, match=message):
        _small_report(**overrides)
