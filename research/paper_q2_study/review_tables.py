"""Render the executable tables and figures accompanying the JSS manuscript."""

from __future__ import annotations

import statistics


def render_figures(result, protocol, directory):
    from tools.paper_q2_study import build_presubmission_assets, build_replication_assets

    (directory / "figures").mkdir(exist_ok=True)
    old, uncertainty, new = (
        [],
        [],
        {"points": [], "primary_block_bootstrap": {"screening": []}, "fixed_family_sensitivity": {"screening": []}},
    )
    for judge in ("astra", "sol"):
        summary = {"input": "primary", "judgment": "original", "model": judge}
        for target in ("achieved", "active_achieved"):
            means = {
                cohort: statistics.mean(w[f"{judge}_joint"][target]["lift"] for w in windows.values())
                for cohort, windows in result["points"].items()
            }
            if target == "achieved":
                summary["mean_lift"] = means["original"]
            else:
                summary["activity_sensitivity"] = {"mean_lift": means["original"]}
            uncertainty.append(
                {
                    "score": f"original_{judge}_joint",
                    "endpoint": target,
                    "paired_family_percentile_interval": result["old_theme"]["lift_95"][judge][target],
                }
            )
            row = {"judge": judge, "endpoint": target, "generator_subset": "all"}
            new["points"].append({**row, "mean_lift": means["replication"]})
            for archived, key in (("primary_block_bootstrap", "new_block"), ("fixed_family_sensitivity", "new_theme")):
                new[archived]["screening"].append(
                    {**row, "percentile_95_interval": result[key]["lift_95"][judge][target]}
                )
        old.append(summary)
    grid = []
    ratios = {f"{value:g}": value for value in protocol["budget_replay"]["cost_ratios"]}
    for key, value in result["grid"].items():
        judge, window, mult, budget, policy = key.split("/")
        if judge != "astra" or budget == "120s":
            continue
        direct = result["grid"][f"astra/{window}/{mult}/{budget}/paired_batch_random_direct"][0]
        grid.append(
            {
                "judge": judge,
                "window": window,
                "endpoint": "achieved",
                "timing": "wall_sec",
                "policy": policy,
                "relative_cost_multiplier_ratio": ratios[mult],
                "normalized_budget": float(budget),
                "actual_mean_scoring_to_evaluation_cost_ratio": ratios[mult]
                * result["scoring_s"][judge]
                / result["evaluation_s"][window],
                "paired_yield_difference": value[0] - direct,
            }
        )
    original_path = build_replication_assets.SOURCE
    presub_path = build_presubmission_assets.SOURCE
    try:
        build_replication_assets.SOURCE = directory
        build_presubmission_assets.SOURCE = directory
        with build_replication_assets.plt.rc_context({"font.family": "DejaVu Sans", "pdf.fonttype": 42}):
            build_replication_assets.screening_figure(
                {"screening": old}, {"uncertainty": {"screening": uncertainty}}, {"screening": new}
            )
            build_presubmission_assets.numerical_cost_grid({"replay": {"relative_cost_budget_map": grid}})
    finally:
        build_replication_assets.SOURCE = original_path
        build_presubmission_assets.SOURCE = presub_path


def render_tables(result, output):
    output.mkdir(parents=True, exist_ok=True)
    periods = {"w2022_2023": "2022--23", "w2024_2025": "2024--25"}
    labels = {
        "return_pass": r"$R\geq0$",
        "drawdown_pass": r"$D\leq0.30$",
        "win_pass": r"$W\geq0.50$",
        "cycles12": r"At least 12 cycles",
        "achieved": "Joint target",
        "active_achieved": r"Joint and at least 12 cycles",
    }
    components = [
        r"\begin{table}[tb]\centering\small",
        r"\caption{Replication target components under Astra's locked joint-target ranking. Pool and top-quarter rates are percentages of 176 and 44 programs. Tied scores receive fractional weight. Gain is the difference in percentage points.}\label{tab:new_components}",
        r"\begin{tabular}{lrrrrrr}\toprule",
        r"& \multicolumn{3}{c}{2022--2023} & \multicolumn{3}{c}{2024--2025}\\",
        r"\cmidrule(lr){2-4}\cmidrule(lr){5-7}Condition & Pool & Top quarter & Gain & Pool & Top quarter & Gain\\\midrule",
    ]
    for field, label in labels.items():
        cells = [label]
        for window in periods:
            item = result["points"]["replication"][window]["astra_joint"][field]
            cells.extend([f"{100 * item['pool']:.1f}", f"{100 * item['selected']:.1f}", f"{100 * item['lift']:+.1f}"])
        components.append(" & ".join(cells) + r" \\")
    components.extend([r"\bottomrule\end{tabular}", r"\end{table}"])

    policies = {"direct": "Direct", "theme": "Theme baseline", "overlap": "Concurrent score"}
    trials = result["deadline_trials"]
    deadlines = [
        r"\begin{table}[tb]\centering\small",
        r"\caption{Programs completed and qualified within 120 elapsed seconds. Each triple follows the same three seeded queue orders within the period. Times are rounded to the nearest second. A dash denotes no qualification by the deadline. Gate wait measures time with pending programs and insufficient memory to launch the next financial worker.}\label{tab:deadline}",
        r"\setlength{\tabcolsep}{4pt}\begin{tabular}{llrrrr}\toprule",
        r"Period & Policy & Completed & Qualified & First success (s) & Gate wait (s)\\\midrule",
    ]
    pairs = []
    for window, period_label in periods.items():
        period = [r for r in trials if r["window"] == window]
        for policy, policy_label in policies.items():
            selected = sorted((r for r in period if r["policy"] == policy), key=lambda r: r["seed"])
            if len(selected) != 3:
                raise ValueError("incomplete deadline rotation")
            cells = [period_label, policy_label]
            for key in ("completed", "qualified", "first_success_s", "account_gate_wait_s"):
                cells.append(" / ".join("--" if r[key] is None else f"{r[key]:.0f}" for r in selected))
            deadlines.append(" & ".join(cells) + r" \\")
        for seed in sorted({r["seed"] for r in period}):
            found = {r["policy"]: r["qualified"] for r in period if r["seed"] == seed}
            pairs.append(found["overlap"] - found["direct"])
    deadlines.extend([r"\bottomrule\end{tabular}", r"\end{table}"])
    counts = {policy: [r["qualified"] for r in trials if r["policy"] == policy] for policy in policies}
    concurrent = [r for r in trials if r["policy"] == "overlap"]
    crossovers = result["new_block"]["crossover"]
    macros = {}
    for window, name in zip(periods, ("Early", "Late"), strict=True):
        marks = crossovers[window]["quantiles_among_positive_example_draws_including_infinity"]
        macros["Crossover" + name] = f"[{marks[0]['seconds']:.1f}, {marks[2]['seconds']:.1f}]"
        macros["Theme" + name] = (
            f"{100 * result['points']['replication'][window]['theme_rate']['achieved']['selected']:.1f}"
        )
    masses = [item["counts"] for item in (crossovers[w] for w in periods)]
    macros["CrossoverMass"] = (
        f"The two periods had {masses[0]['no_finite_positive_crossover']} and "
        f"{masses[1]['no_finite_positive_crossover']} infinite crossover draws, respectively, "
        f"and {sum(x['no_positive_examples'] for x in masses)} draws without a qualifying program across periods."
    )
    words = ("zero", "one", "two", "three", "four", "five", "six")
    descriptions = [
        (sum(x < 0 for x in pairs), "more qualifying programs"),
        (sum(x > 0 for x in pairs), "fewer"),
        (pairs.count(0), "the same number"),
    ]
    comparisons = [f"{text} in {words[count]}" for count, text in descriptions if count]
    macros["DeadlineAbstract"] = (
        "Six matched 120-second comparisons tested concurrent scoring on one workstation. Direct testing found "
        + " and ".join(comparisons)
        + "."
    )
    macros["DeadlineConclusion"] = (
        f"Over six runs per policy, direct testing averaged {statistics.mean(counts['direct']):.2f} qualifying "
        f"programs per 120 seconds, the theme baseline {statistics.mean(counts['theme']):.2f} and concurrent "
        f"scoring {statistics.mean(counts['overlap']):.2f}."
    )
    macros["DeadlineDetail"] = (
        f"In the six concurrent arms, {sum(r['timely_scores'] for r in concurrent)} of "
        f"{sum(r['judge_calls'] for r in concurrent)} scoring calls returned usable scores by the deadline. "
        f"Of the programs promoted, {sum(r['promoted_evaluations_completed'] for r in concurrent)} completed in time. "
        f"Scoring and evaluation workers overlapped for a median of {statistics.median(r['overlap_s'] for r in concurrent):.1f} "
        f"seconds per concurrent arm. Constructing the theme rankings and the common queue for the low-cost arm "
        f"took a median of {1000 * statistics.median(r['policy_setup_s'] for r in trials if r['policy'] == 'theme'):.1f} milliseconds. "
        f"Available memory at arm start ranged from {min(r['start_available_mib'] for r in trials) / 1024:.1f} to "
        f"{max(r['start_available_mib'] for r in trials) / 1024:.1f} GiB."
    )
    files = {
        "table_followup_components.tex": components,
        "table_followup_deadlines.tex": deadlines,
        "followup_values.tex": [rf"\newcommand{{\{k}}}{{{v}}}" for k, v in macros.items()],
    }
    for name, lines in files.items():
        (output / name).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
