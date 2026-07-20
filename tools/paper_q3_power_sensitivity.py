"""Deterministic power sensitivity for the prospective Q3 paired design.

This module does not analyze formal model outcomes.  It evaluates the operating
characteristics of the frozen task-cluster support rule under an explicit
synthetic, monotone bounded-repair model.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "paper" / "control_plane" / "evidence" / "q3_power_sensitivity.json"
DEFAULT_SEED = 20260721
DEFAULT_SIMULATION_DRAWS = 10_000
DEFAULT_BASELINE_RATES = (0.10, 0.30, 0.50)
DEFAULT_MEAN_IMPROVEMENTS = (0.0, 0.01, 0.02, 0.025, 0.03, 0.04, 0.05, 0.075, 0.10)
DEFAULT_SESOI = 0.05
DEFAULT_TARGET_SUPPORT = 0.80
TASK_CLUSTERS = 60
PROVIDERS = 2
REPLICATES = 2
CONFIDENCE_LEVEL = 0.95


class PowerSensitivityError(ValueError):
    """Raised when the sensitivity design violates its declared contract."""


@dataclass(frozen=True)
class HeterogeneityProfile:
    profile_id: str
    description: str
    baseline_amplitude_fraction: float
    baseline_task_share: float
    effect_mode: str
    effect_dispersion: float
    effect_task_share: float
    provider_effect_spread: float
    responsive_task_fraction: float | None = None


PROFILES = {
    "homogeneous": HeterogeneityProfile(
        profile_id="homogeneous",
        description="Identical baseline and marginal repair-improvement probabilities in every task-provider cell.",
        baseline_amplitude_fraction=0.0,
        baseline_task_share=1.0,
        effect_mode="continuous",
        effect_dispersion=0.0,
        effect_task_share=1.0,
        provider_effect_spread=0.0,
    ),
    "moderate_task_provider": HeterogeneityProfile(
        profile_id="moderate_task_provider",
        description=(
            "Bounded task and provider variation with exact preservation of the pooled baseline and "
            "marginal mean improvement."
        ),
        baseline_amplitude_fraction=0.50,
        baseline_task_share=0.80,
        effect_mode="continuous",
        effect_dispersion=0.60,
        effect_task_share=0.75,
        provider_effect_spread=0.25,
    ),
    "concentrated_one_third": HeterogeneityProfile(
        profile_id="concentrated_one_third",
        description=(
            "All marginal repair benefit is concentrated in one randomly ranked third of task clusters; "
            "the two fixed providers receive 0.7 and 1.3 times the responsive-task mean."
        ),
        baseline_amplitude_fraction=0.75,
        baseline_task_share=0.80,
        effect_mode="responsive_subset",
        effect_dispersion=1.0,
        effect_task_share=1.0,
        provider_effect_spread=0.30,
        responsive_task_fraction=1.0 / 3.0,
    ),
}


DESIGN_PATHS = (
    Path("paper/control_plane/q3_confirmatory_protocol.json"),
    Path("paper/control_plane/q3_analysis_plan.json"),
    Path("paper/control_plane/q3_official_api_analysis_addendum_002.json"),
    Path("paper/control_plane/q3_tasks.json"),
)


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PowerSensitivityError(f"cannot load design artifact {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise PowerSensitivityError(f"design artifact is not a JSON object: {path}")
    return value


def load_and_validate_design(repo_root: str | Path = ROOT) -> dict[str, Any]:
    """Bind the sensitivity calculation to the existing prospective design."""

    root = Path(repo_root).resolve()
    protocol_path, plan_path, addendum_path, tasks_path = [root / path for path in DESIGN_PATHS]
    protocol = _load_json(protocol_path)
    plan = _load_json(plan_path)
    addendum = _load_json(addendum_path)
    tasks = _load_json(tasks_path)

    planned = plan.get("planned_sample", {})
    official_planned = addendum.get("planned_sample", {})
    primary = plan.get("estimands", {}).get("primary", {})
    uncertainty = plan.get("uncertainty", {})
    official_primary = addendum.get("primary_estimand_replacement", {})
    checks = {
        "task_clusters": int(planned.get("task_clusters", -1)) == TASK_CLUSTERS,
        "providers": int(official_planned.get("providers", -1)) == PROVIDERS,
        "replicates": int(official_planned.get("replicates_per_task_provider", -1)) == REPLICATES,
        "task_file_count": int(tasks.get("task_count", -1)) == TASK_CLUSTERS
        and len(tasks.get("tasks", [])) == TASK_CLUSTERS,
        "comparison": primary.get("comparison") == "contract_bounded_repair minus contract_one_shot"
        and official_primary.get("comparison") == "contract_bounded_repair minus contract_one_shot",
        "cluster_bootstrap": uncertainty.get("primary_interval")
        == "Paired task-cluster percentile bootstrap",
        "support_rule": "lower bound is greater than zero"
        in str(uncertainty.get("primary_support_rule", "")),
        "task_equal_weighting": "average the 60 task contributions with equal task weight"
        in str(primary.get("unit_contribution", "")),
    }
    failed = sorted(name for name, passed in checks.items() if not passed)
    if failed:
        raise PowerSensitivityError("Q3 design binding failed: " + ", ".join(failed))

    return {
        "checks": checks,
        "files": [
            {
                "path": relative.as_posix(),
                "sha256": _file_sha256(root / relative),
            }
            for relative in DESIGN_PATHS
        ],
        "formal_bootstrap_draws": int(uncertainty.get("bootstrap_draws", 20_000)),
        "formal_bootstrap_seed": int(uncertainty.get("bootstrap_seed", 20260719)),
        "official_addendum_status": str(addendum.get("status", "")),
        "official_addendum_self_hash_status": str(addendum.get("addendum_sha256", "")),
        "protocol_status": str(protocol.get("protocol_status", "")),
    }


def minimum_positive_clusters_for_support(
    task_clusters: int = TASK_CLUSTERS,
    confidence: float = CONFIDENCE_LEVEL,
) -> dict[str, Any]:
    """Return the exact lower-tail threshold for nonnegative task contributions."""

    if isinstance(task_clusters, bool) or task_clusters < 1:
        raise PowerSensitivityError("task_clusters must be a positive integer")
    if not 0.0 < confidence < 1.0:
        raise PowerSensitivityError("confidence must be between zero and one")
    alpha = (1.0 - confidence) / 2.0
    for positive_clusters in range(1, task_clusters + 1):
        zero_mass = ((task_clusters - positive_clusters) / task_clusters) ** task_clusters
        if zero_mass < alpha:
            previous_mass = (
                ((task_clusters - positive_clusters + 1) / task_clusters) ** task_clusters
                if positive_clusters > 1
                else 1.0
            )
            return {
                "alpha_lower_tail": alpha,
                "minimum_positive_task_clusters": positive_clusters,
                "zero_mass_at_threshold": zero_mass,
                "zero_mass_one_cluster_below_threshold": previous_mass,
            }
    raise AssertionError("a positive-cluster support threshold must exist")


def _wilson_interval(successes: int, total: int, confidence: float = 0.95) -> list[float]:
    if total < 1:
        raise PowerSensitivityError("Wilson interval requires at least one draw")
    z = 1.959963984540054 if confidence == 0.95 else statistics_normal_quantile(confidence)
    probability = successes / total
    denominator = 1.0 + z * z / total
    center = (probability + z * z / (2.0 * total)) / denominator
    half = z * math.sqrt(
        probability * (1.0 - probability) / total + z * z / (4.0 * total * total)
    ) / denominator
    return [max(0.0, center - half), min(1.0, center + half)]


def statistics_normal_quantile(confidence: float) -> float:
    from statistics import NormalDist

    return NormalDist().inv_cdf(0.5 + confidence / 2.0)


def _rounded(value: float, digits: int = 10) -> float:
    return round(float(value), digits)


def _rounded_values(values: Sequence[float], digits: int = 10) -> list[float]:
    return [_rounded(value, digits) for value in values]


def _normalized_task_score(raw: np.ndarray) -> np.ndarray:
    centered = raw - raw.mean(axis=1, keepdims=True)
    scale = np.max(np.abs(centered), axis=1, keepdims=True)
    return np.divide(centered, scale, out=np.zeros_like(centered), where=scale > 0.0)


def _combined_score(task_score: np.ndarray, task_share: float) -> np.ndarray:
    provider_score = np.asarray([-1.0, 1.0], dtype=np.float64)
    return task_share * task_score[:, :, None] + (1.0 - task_share) * provider_score[None, None, :]


def _effect_weights(
    profile: HeterogeneityProfile,
    effect_rank: np.ndarray,
    effect_task_score: np.ndarray,
) -> np.ndarray:
    draws, tasks = effect_rank.shape
    if profile.effect_mode == "continuous":
        score = _combined_score(effect_task_score, profile.effect_task_share)
        weights = 1.0 + profile.effect_dispersion * score
    elif profile.effect_mode == "responsive_subset":
        fraction = float(profile.responsive_task_fraction or 0.0)
        responsive_count = max(1, int(round(tasks * fraction)))
        order = np.argsort(effect_rank, axis=1, kind="stable")
        responsive = np.zeros((draws, tasks), dtype=bool)
        rows = np.arange(draws)[:, None]
        responsive[rows, order[:, -responsive_count:]] = True
        task_weight = responsive.astype(np.float64) * (tasks / responsive_count)
        provider_weight = np.asarray(
            [1.0 - profile.provider_effect_spread, 1.0 + profile.provider_effect_spread],
            dtype=np.float64,
        )
        weights = task_weight[:, :, None] * provider_weight[None, None, :]
    else:
        raise PowerSensitivityError(f"unsupported effect_mode: {profile.effect_mode}")
    if np.min(weights) < 0.0:
        raise PowerSensitivityError(f"negative effect weight in profile {profile.profile_id}")
    means = weights.mean(axis=(1, 2))
    if not np.allclose(means, 1.0, atol=1e-12, rtol=0.0):
        raise PowerSensitivityError(f"effect weights do not preserve the mean in {profile.profile_id}")
    return weights


def _baseline_probabilities(
    *,
    baseline_rate: float,
    maximum_improvement: float,
    effect_weights: np.ndarray,
    baseline_task_score: np.ndarray,
    profile: HeterogeneityProfile,
) -> np.ndarray:
    baseline_score = _combined_score(baseline_task_score, profile.baseline_task_share)
    maximum_effect_probability = maximum_improvement * float(np.max(effect_weights))
    available_amplitude = min(baseline_rate, 1.0 - baseline_rate - maximum_effect_probability)
    if available_amplitude < -1e-12:
        raise PowerSensitivityError(
            f"infeasible scenario for {profile.profile_id}: baseline={baseline_rate}, "
            f"maximum_improvement={maximum_improvement}"
        )
    amplitude = profile.baseline_amplitude_fraction * max(0.0, available_amplitude)
    probabilities = baseline_rate + amplitude * baseline_score
    if np.min(probabilities) < -1e-12 or np.max(probabilities) > 1.0 + 1e-12:
        raise PowerSensitivityError("baseline probability is outside [0, 1]")
    if np.max(probabilities + maximum_improvement * effect_weights) > 1.0 + 1e-12:
        raise PowerSensitivityError("baseline plus improvement probability exceeds one")
    return probabilities


def _scenario_result(
    *,
    uniforms: np.ndarray,
    baseline_probabilities: np.ndarray,
    effect_weights: np.ndarray,
    baseline_rate: float,
    mean_improvement: float,
    profile: HeterogeneityProfile,
    support_threshold: int,
) -> dict[str, Any]:
    improvement_probabilities = mean_improvement * effect_weights
    baseline_threshold = baseline_probabilities[:, :, :, None]
    improvement_threshold = baseline_threshold + improvement_probabilities[:, :, :, None]
    one_shot_pass = uniforms < baseline_threshold
    recovered = (uniforms >= baseline_threshold) & (uniforms < improvement_threshold)
    repair_pass = one_shot_pass | recovered

    observed_effects = recovered.mean(axis=(1, 2, 3))
    positive_task_clusters = recovered.any(axis=(2, 3)).sum(axis=1)
    supported = positive_task_clusters >= support_threshold
    support_count = int(np.count_nonzero(supported))
    simulation_draws = int(uniforms.shape[0])
    interval = _wilson_interval(support_count, simulation_draws)
    quantile_probabilities = [0.05, 0.50, 0.95]
    effect_quantiles = np.quantile(observed_effects, quantile_probabilities)
    cluster_quantiles = np.quantile(positive_task_clusters, quantile_probabilities)

    provider_baseline_targets = baseline_probabilities.mean(axis=(0, 1))
    provider_improvement_targets = improvement_probabilities.mean(axis=(0, 1))
    provider_observed_baselines = one_shot_pass.mean(axis=(0, 1, 3))
    provider_observed_improvements = recovered.mean(axis=(0, 1, 3))
    support_probability = support_count / simulation_draws
    return {
        "baseline_pass_rate": _rounded(baseline_rate),
        "conditional_recovery_fraction_from_pooled_margins": _rounded(
            mean_improvement / (1.0 - baseline_rate) if baseline_rate < 1.0 else 0.0
        ),
        "heterogeneity_profile": profile.profile_id,
        "mean_improvement": _rounded(mean_improvement),
        "mean_observed_contract_one_shot_rate": _rounded(float(one_shot_pass.mean())),
        "mean_observed_repair_rate": _rounded(float(repair_pass.mean())),
        "mean_observed_rate_difference": _rounded(float(observed_effects.mean())),
        "observed_rate_difference_quantiles_05_50_95": _rounded_values(effect_quantiles),
        "positive_task_cluster_count_mean": _rounded(float(positive_task_clusters.mean())),
        "positive_task_cluster_count_quantiles_05_50_95": _rounded_values(cluster_quantiles),
        "probability_bounds": {
            "baseline_max": _rounded(float(np.max(baseline_probabilities))),
            "baseline_min": _rounded(float(np.min(baseline_probabilities))),
            "improvement_max": _rounded(float(np.max(improvement_probabilities))),
            "improvement_min": _rounded(float(np.min(improvement_probabilities))),
        },
        "provider_stratified": [
            {
                "provider_index": provider_index,
                "target_baseline_rate": _rounded(provider_baseline_targets[provider_index]),
                "target_mean_improvement": _rounded(provider_improvement_targets[provider_index]),
                "mean_observed_baseline_rate": _rounded(provider_observed_baselines[provider_index]),
                "mean_observed_improvement": _rounded(provider_observed_improvements[provider_index]),
            }
            for provider_index in range(PROVIDERS)
        ],
        "support_count": support_count,
        "support_probability": _rounded(support_probability),
        "support_probability_monte_carlo_se": _rounded(
            math.sqrt(support_probability * (1.0 - support_probability) / simulation_draws)
        ),
        "support_probability_wilson_95_ci": _rounded_values(interval),
    }


def _validate_grid(
    *,
    simulation_draws: int,
    baseline_rates: Sequence[float],
    mean_improvements: Sequence[float],
    sesoi: float,
    target_support: float,
    profile_ids: Sequence[str],
) -> None:
    if isinstance(simulation_draws, bool) or simulation_draws < 100:
        raise PowerSensitivityError("simulation_draws must be an integer of at least 100")
    if not baseline_rates or any(not 0.0 <= float(value) < 1.0 for value in baseline_rates):
        raise PowerSensitivityError("baseline rates must be nonempty and in [0, 1)")
    if not mean_improvements or any(not 0.0 <= float(value) <= 1.0 for value in mean_improvements):
        raise PowerSensitivityError("mean improvements must be nonempty and in [0, 1]")
    if tuple(sorted(set(float(value) for value in mean_improvements))) != tuple(mean_improvements):
        raise PowerSensitivityError("mean improvements must be unique and sorted")
    if not 0.0 <= sesoi <= 1.0 or not any(math.isclose(float(value), sesoi) for value in mean_improvements):
        raise PowerSensitivityError("sesoi must appear in the mean-improvement grid")
    if not 0.0 < target_support < 1.0:
        raise PowerSensitivityError("target_support must be between zero and one")
    unknown = sorted(set(profile_ids) - set(PROFILES))
    if unknown:
        raise PowerSensitivityError("unknown heterogeneity profiles: " + ", ".join(unknown))


def run_power_sensitivity(
    *,
    seed: int = DEFAULT_SEED,
    simulation_draws: int = DEFAULT_SIMULATION_DRAWS,
    baseline_rates: Sequence[float] = DEFAULT_BASELINE_RATES,
    mean_improvements: Sequence[float] = DEFAULT_MEAN_IMPROVEMENTS,
    profile_ids: Sequence[str] = tuple(PROFILES),
    sesoi: float = DEFAULT_SESOI,
    target_support: float = DEFAULT_TARGET_SUPPORT,
    repo_root: str | Path = ROOT,
) -> dict[str, Any]:
    """Run the fixed-seed synthetic operating-characteristic calculation."""

    baseline_rates = tuple(float(value) for value in baseline_rates)
    mean_improvements = tuple(float(value) for value in mean_improvements)
    profile_ids = tuple(str(value) for value in profile_ids)
    _validate_grid(
        simulation_draws=simulation_draws,
        baseline_rates=baseline_rates,
        mean_improvements=mean_improvements,
        sesoi=float(sesoi),
        target_support=float(target_support),
        profile_ids=profile_ids,
    )
    design_binding = load_and_validate_design(repo_root)
    support_derivation = minimum_positive_clusters_for_support()
    support_threshold = int(support_derivation["minimum_positive_task_clusters"])

    generator = np.random.default_rng(int(seed))
    baseline_rank = generator.standard_normal((simulation_draws, TASK_CLUSTERS))
    effect_rank = generator.standard_normal((simulation_draws, TASK_CLUSTERS))
    uniforms = generator.random((simulation_draws, TASK_CLUSTERS, PROVIDERS, REPLICATES))
    baseline_task_score = _normalized_task_score(np.tanh(baseline_rank))
    effect_task_score = _normalized_task_score(np.tanh(effect_rank))
    maximum_improvement = max(mean_improvements)

    rows: list[dict[str, Any]] = []
    for profile_id in profile_ids:
        profile = PROFILES[profile_id]
        effect_weights = _effect_weights(profile, effect_rank, effect_task_score)
        for baseline_rate in baseline_rates:
            baseline_probabilities = _baseline_probabilities(
                baseline_rate=baseline_rate,
                maximum_improvement=maximum_improvement,
                effect_weights=effect_weights,
                baseline_task_score=baseline_task_score,
                profile=profile,
            )
            for mean_improvement in mean_improvements:
                rows.append(
                    _scenario_result(
                        uniforms=uniforms,
                        baseline_probabilities=baseline_probabilities,
                        effect_weights=effect_weights,
                        baseline_rate=baseline_rate,
                        mean_improvement=mean_improvement,
                        profile=profile,
                        support_threshold=support_threshold,
                    )
                )

    sensitivity: list[dict[str, Any]] = []
    for profile_id in profile_ids:
        for baseline_rate in baseline_rates:
            selected = [
                row
                for row in rows
                if row["heterogeneity_profile"] == profile_id
                and math.isclose(row["baseline_pass_rate"], baseline_rate)
            ]
            at_sesoi = next(row for row in selected if math.isclose(row["mean_improvement"], sesoi))
            qualifying = [
                row["mean_improvement"]
                for row in selected
                if row["support_probability"] >= target_support
            ]
            sensitivity.append(
                {
                    "baseline_pass_rate": _rounded(baseline_rate),
                    "heterogeneity_profile": profile_id,
                    "minimum_grid_improvement_reaching_target_support": min(qualifying)
                    if qualifying
                    else None,
                    "sesoi_mean_improvement": _rounded(sesoi),
                    "sesoi_support_probability": at_sesoi["support_probability"],
                    "sesoi_support_probability_wilson_95_ci": at_sesoi[
                        "support_probability_wilson_95_ci"
                    ],
                    "target_support_probability": _rounded(target_support),
                }
            )

    script_path = Path(__file__).resolve()
    report: dict[str, Any] = {
        "artifact_type": "q3_paired_binary_power_sensitivity",
        "schema_version": "q3-power-sensitivity.v1",
        "status": "prospective_synthetic_design_sensitivity_not_confirmatory_outcomes",
        "design_binding": design_binding,
        "design": {
            "arms": ["contract_one_shot", "contract_bounded_repair"],
            "comparison": "contract_bounded_repair minus contract_one_shot",
            "confidence_level": CONFIDENCE_LEVEL,
            "providers": PROVIDERS,
            "replicates_per_task_provider": REPLICATES,
            "task_clusters": TASK_CLUSTERS,
            "task_contribution": (
                "Mean of four paired binary differences across two fixed providers and two replicates."
            ),
            "task_weighting": "Equal weight for each of 60 fixed task clusters.",
        },
        "generative_model": {
            "cell_distribution": (
                "Each provider-task-replicate draw has three mutually exclusive outcomes: both arms pass "
                "with probability p0, one-shot fails and repair passes with probability delta, or both fail."
            ),
            "monotonicity": (
                "Repair never changes a passing shared initial source into a failure. Therefore paired "
                "differences and task contributions are nonnegative."
            ),
            "conditional_independence": (
                "Replicate outcomes are independent conditional on the simulated task and provider "
                "probabilities; task-level latent scores induce within-task dependence."
            ),
            "mean_preservation": (
                "Every simulated design draw preserves the pooled target baseline probability and pooled "
                "marginal percentage-point improvement in its probability array."
            ),
            "heterogeneity_profiles": [asdict(PROFILES[profile_id]) for profile_id in profile_ids],
        },
        "primary_support_implementation": {
            "decision": (
                "Positive point estimate and two-sided 95 percent ordinary task-cluster percentile "
                "bootstrap lower bound greater than zero."
            ),
            "exact_bootstrap_target": (
                "Because task contributions are nonnegative, the lower bound is positive exactly when "
                "the bootstrap probability of drawing only zero-contribution tasks is below alpha/2. "
                "This exact empirical-bootstrap target avoids nested finite-bootstrap Monte Carlo noise."
            ),
            "formal_analysis_draws_and_seed_retained_for_eventual_outcomes": {
                "draws": design_binding["formal_bootstrap_draws"],
                "seed": design_binding["formal_bootstrap_seed"],
            },
            **{key: _rounded(value) if isinstance(value, float) else value for key, value in support_derivation.items()},
        },
        "simulation": {
            "baseline_pass_rates": _rounded_values(baseline_rates),
            "common_random_numbers_across_scenarios": True,
            "mean_improvements": _rounded_values(mean_improvements),
            "minimal_meaningful_effect": _rounded(sesoi),
            "seed": int(seed),
            "simulation_draws_per_scenario": int(simulation_draws),
            "target_support_probability": _rounded(target_support),
        },
        "results_at_n_60": rows,
        "minimal_effect_sensitivity": sensitivity,
        "interpretation": (
            "The reported power is the probability that the frozen support rule is met under the stated "
            "synthetic paired-binary model. It is not an observed treatment effect."
        ),
        "limitations": [
            "The fixed 60 tasks and two provider configurations are not sampled from model or strategy populations.",
            "The monotone model excludes repair-induced harm and evidence-pipeline failures that could create negative paired differences.",
            "The three probability-heterogeneity profiles are stipulated sensitivities, not estimates from formal Q3 outcomes.",
            "The exact empirical-bootstrap target removes finite 20000-draw bootstrap noise; the eventual formal analysis must still use its frozen draws and seed.",
            "Power to pass an executable-conformance oracle is not profitability, economic value, semantic completeness, or hostile-code safety.",
        ],
        "prohibited_interpretations": [
            "The generated strategies are profitable or investment-ready.",
            "The two providers represent a population of code-generation models.",
            "A supported pooled effect establishes cross-provider or future-model generality.",
            "The synthetic support probabilities are formal Q3 experiment results.",
        ],
        "runtime_identity": {
            "numpy": np.__version__,
            "platform": platform.platform(),
            "python": platform.python_version(),
            "python_implementation": platform.python_implementation(),
        },
        "script_path": script_path.relative_to(Path(repo_root).resolve()).as_posix(),
        "script_sha256": _file_sha256(script_path),
    }
    report["deterministic_results_sha256"] = canonical_sha256(report)
    return report


def _parse_float_csv(value: str) -> tuple[float, ...]:
    try:
        parsed = tuple(float(item.strip()) for item in value.split(",") if item.strip())
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid comma-separated float list: {value}") from exc
    if not parsed:
        raise argparse.ArgumentTypeError("comma-separated float list must not be empty")
    return parsed


def _parse_profile_csv(value: str) -> tuple[str, ...]:
    parsed = tuple(item.strip() for item in value.split(",") if item.strip())
    if not parsed:
        raise argparse.ArgumentTypeError("profile list must not be empty")
    return parsed


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--simulation-draws", type=int, default=DEFAULT_SIMULATION_DRAWS)
    parser.add_argument("--baseline-rates", type=_parse_float_csv, default=DEFAULT_BASELINE_RATES)
    parser.add_argument("--mean-improvements", type=_parse_float_csv, default=DEFAULT_MEAN_IMPROVEMENTS)
    parser.add_argument("--profiles", type=_parse_profile_csv, default=tuple(PROFILES))
    parser.add_argument("--sesoi", type=float, default=DEFAULT_SESOI)
    parser.add_argument("--target-support", type=float, default=DEFAULT_TARGET_SUPPORT)
    parser.add_argument("--repo-root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    report = run_power_sensitivity(
        seed=args.seed,
        simulation_draws=args.simulation_draws,
        baseline_rates=args.baseline_rates,
        mean_improvements=args.mean_improvements,
        profile_ids=args.profiles,
        sesoi=args.sesoi,
        target_support=args.target_support,
        repo_root=args.repo_root,
    )
    output = args.output if args.output.is_absolute() else Path(args.repo_root) / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "deterministic_results_sha256": report["deterministic_results_sha256"],
                "output": str(output),
                "scenario_count": len(report["results_at_n_60"]),
            },
            ensure_ascii=True,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
