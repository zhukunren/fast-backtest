"""Prespecified paired screening estimates for the fresh replication cohort."""

from __future__ import annotations

import numpy as np

from tools.paper_q2_study.analyze_formal import fractional_top_weights, spearman_coefficient

ENDPOINTS = ("achieved", "active_achieved")
JUDGES = ("astra", "sol")


def selection_estimate(scores, labels, fraction=0.25):
    scores, labels = np.asarray(scores, dtype=float), np.asarray(labels, dtype=float)
    if len(scores) != len(labels) or not np.isfinite(labels).all() or not np.isin(labels, [0, 1]).all():
        raise ValueError("score/label pairs must be finite and aligned")
    if not len(scores):
        return {"status": "no_valid_candidates", "valid_n": 0, "lift": None}
    weights = fractional_top_weights(scores, fraction)
    successes = float(np.dot(weights, labels))
    total = float(labels.sum())
    precision, baseline = successes / weights.sum(), float(labels.mean())
    return {
        "status": "estimated",
        "valid_n": len(scores),
        "success_n": int(total),
        "selected_n": int(round(weights.sum())),
        "actual_selection_fraction": float(weights.sum() / len(scores)),
        "expected_selected_successes": successes,
        "base_rate": baseline,
        "precision": float(precision),
        "lift": float(precision - baseline),
        "recall": successes / total if total else None,
    }


def screening_estimate(frame, judge, endpoint, generator="all", fraction=0.25):
    windows = []
    for window, data in frame.groupby("window", sort=True):
        selected = data.loc[data.valid & ((data.generator_id == generator) | (generator == "all"))]
        windows.append(
            {"window": window, **selection_estimate(selected[f"{judge}_joint"], selected[endpoint], fraction)}
        )
    lifts = [row["lift"] for row in windows]
    defined = bool(lifts) and all(value is not None for value in lifts)
    return {
        "judge": judge,
        "endpoint": endpoint,
        "generator_subset": generator,
        "mean_lift": float(np.mean(lifts)) if defined else None,
        "windows": windows,
        "estimable": defined,
    }


def interval_summary(draws):
    values = np.asarray(draws, dtype=float)
    finite = values[np.isfinite(values)]
    return {
        "draws": len(values),
        "defined_draws": len(finite),
        "undefined_draws": len(values) - len(finite),
        "percentile_95_interval": np.quantile(finite, [0.025, 0.975]).tolist() if len(finite) else None,
        "bootstrap_sd": float(finite.std(ddof=1)) if len(finite) > 1 else None,
        "interval_conditioning": "all draws"
        if len(finite) == len(values)
        else "defined draws only; missing mass reported",
    }


def paired_block_bootstrap(frame, cluster, repetitions, seed, fraction=0.25):
    """Resample complete groups once per draw, sharing it across windows and judges."""
    if repetitions < 2:
        raise ValueError("at least two bootstrap repetitions are required")
    groups = sorted(frame[cluster].unique(), key=str.casefold)
    generators = ["all", *sorted(frame.generator_id.unique(), key=str.casefold)]
    keys = [(judge, endpoint, gen) for judge in JUDGES for endpoint in ENDPOINTS for gen in generators]
    values = {key: np.full(repetitions, np.nan) for key in keys}
    windows = []
    for _, data in frame.groupby("window", sort=True):
        data = data.sort_values("id", kind="mergesort").reset_index(drop=True)
        windows.append(
            {
                "positions": [np.flatnonzero(data[cluster].to_numpy() == name) for name in groups],
                "valid": data.valid.to_numpy(dtype=bool),
                "generator": data.generator_id.to_numpy(),
                "scores": {judge: data[f"{judge}_joint"].to_numpy(dtype=float) for judge in JUDGES},
                "labels": {endpoint: data[endpoint].to_numpy(dtype=float) for endpoint in ENDPOINTS},
            }
        )
    rng = np.random.default_rng(seed)
    for iteration in range(repetitions):
        sampled_groups = rng.integers(0, len(groups), len(groups))
        current = {key: [] for key in keys}
        for data in windows:
            positions = np.concatenate([data["positions"][index] for index in sampled_groups])
            positions = positions[data["valid"][positions]]
            for generator in generators:
                ix = positions if generator == "all" else positions[data["generator"][positions] == generator]
                if not len(ix):
                    continue
                for judge in JUDGES:
                    weights = fractional_top_weights(data["scores"][judge][ix], fraction)
                    for endpoint in ENDPOINTS:
                        labels = data["labels"][endpoint][ix]
                        current[(judge, endpoint, generator)].append(
                            float(np.dot(weights, labels) / weights.sum() - labels.mean())
                        )
        for key, lifts in current.items():
            if len(lifts) == len(windows):
                values[key][iteration] = float(np.mean(lifts))
    return {
        "cluster": cluster,
        "group_count": len(groups),
        "seed": seed,
        "repetitions": repetitions,
        "screening": [
            {"judge": judge, "endpoint": endpoint, "generator_subset": generator, **interval_summary(draws)}
            for (judge, endpoint, generator), draws in values.items()
        ],
        "paired_astra_minus_sol": [
            {
                "endpoint": endpoint,
                "generator_subset": generator,
                **interval_summary(values[("astra", endpoint, generator)] - values[("sol", endpoint, generator)]),
            }
            for endpoint in ENDPOINTS
            for generator in generators
        ],
    }


def auxiliary_scores(frame):
    rows = []
    for window, data in frame.groupby("window", sort=True):
        valid = data.loc[data.valid]
        observed = valid.loc[valid["return"].notna()]
        for judge in JUDGES:
            labels = valid.achieved.to_numpy(dtype=float)
            probability = valid[f"{judge}_joint"].to_numpy(dtype=float)
            positive = (observed["return"] > 0).to_numpy(dtype=float)
            positive_probability = observed[f"{judge}_positive"].to_numpy(dtype=float)
            rows.append(
                {
                    "window": window,
                    "judge": judge,
                    "valid_n": len(valid),
                    "return_available_n": len(observed),
                    "plausibility_return_spearman": spearman_coefficient(
                        observed[f"{judge}_plausibility"], observed["return"]
                    )
                    if len(observed) > 1
                    else None,
                    "joint_brier": float(np.mean((probability - labels) ** 2)) if len(labels) else None,
                    "joint_observed_base_rate_brier": float(np.mean((labels.mean() - labels) ** 2))
                    if len(labels)
                    else None,
                    "positive_return_brier": float(np.mean((positive_probability - positive) ** 2))
                    if len(positive)
                    else None,
                    "positive_return_screening": selection_estimate(positive_probability, positive),
                    "calibration_bins": calibration_bins(probability, labels),
                }
            )
    return rows


def calibration_bins(probabilities, labels):
    rows = []
    # Five fixed probability bins; zero-activity valid programs remain negative
    # for the joint endpoint and retain missing economic returns separately.
    boundaries = np.asarray([0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
    for lower, upper in zip(boundaries[:-1], boundaries[1:], strict=True):
        mask = (probabilities >= lower) & ((probabilities < upper) | ((upper >= 1) & (probabilities <= 1)))
        count = int(mask.sum())
        rows.append(
            {
                "lower_inclusive": float(lower),
                "upper": min(1.0, float(upper)),
                "n": count,
                "mean_probability": float(probabilities[mask].mean()) if count else None,
                "observed_frequency": float(labels[mask].mean()) if count else None,
            }
        )
    return rows


def analyze_screening(frame, protocol, repetitions=10000):
    seed = protocol["analysis"]["seed"]
    fraction = protocol["analysis"]["selection_fraction"]
    points = [
        screening_estimate(frame, judge, endpoint, generator, fraction)
        for judge in JUDGES
        for endpoint in ENDPOINTS
        for generator in ("all", *sorted(frame.generator_id.unique(), key=str.casefold))
    ]
    block = paired_block_bootstrap(frame, "block_id", repetitions, seed, fraction)
    family = paired_block_bootstrap(frame, "family_id", repetitions, seed + 1, fraction)
    main = next(
        row
        for row in points
        if (row["judge"], row["endpoint"], row["generator_subset"]) == ("astra", "achieved", "all")
    )
    primary_interval = next(
        row
        for row in block["screening"]
        if (row["judge"], row["endpoint"], row["generator_subset"]) == ("astra", "achieved", "all")
    )
    bounds = primary_interval["percentile_95_interval"]
    defined = main["estimable"] and bounds is not None and not primary_interval["undefined_draws"]
    return {
        "estimand": "mean of the two scenario-specific top-quarter valid-program precision lifts",
        "tie_rule": "ceil(n/4); expected inclusion under uniform random boundary ties",
        "points": points,
        "primary_block_bootstrap": block,
        "fixed_family_sensitivity": family,
        "positive_replication_criterion_evaluable": bool(defined),
        "positive_replication_criterion_met": bool(defined and main["mean_lift"] > 0 and bounds[0] > 0),
        "auxiliary": auxiliary_scores(frame),
        "base_rate_brier_note": "descriptive observed base rate, not an independently fitted predictor",
        "dependence_note": "fresh calls in 48 blocks; 16 mechanisms and the historical market remain fixed, not independently sampled populations",
    }
