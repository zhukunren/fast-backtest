"""Build the revised paper's figures and tables from retained numerical evidence."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.build_manuscript_assets import (
    DOC,
    PALETTE,
    STUDY,
    WINDOWS,
    benchmark_summary,
    save_figure,
    table,
)
from tools.paper_q2_study.common import read_json, sha256_file


def rows_matching(rows, **filters):
    return [x for x in rows if all(x[k] == v for k, v in filters.items())]


def number(value, digits=2):
    return f"{value:.{digits}f}"


def cost_figure(original):
    jobs = original["model_costs"]["judgments"]
    successes = [sum(x["successful_wall_sec"] for x in jobs if x["model_id"] == m) for m in ("astra", "sol")]
    failures = [
        sum(x["wall_sec"] - x["successful_wall_sec"] for x in jobs if x["model_id"] == m) for m in ("astra", "sol")
    ]
    evaluations = [x["wall_sec_total"] for x in original["cohorts"] if x["input"] == "primary"]
    values, failed = successes + evaluations, failures + [0, 0]
    labels = ["Astra scoring", "Sol scoring", "Evaluate 2022-2023", "Evaluate 2024-2025"]
    fig, axes = plt.subplots(1, 2, figsize=(7.1, 2.8), sharey=True, gridspec_kw={"width_ratios": [1.2, 1]})
    for axis, with_failure in zip(axes, (True, False), strict=True):
        axis.barh(range(4), values, color=PALETTE[0], height=0.62)
        if with_failure:
            axis.barh(range(4), failed, left=values, color=PALETTE[1], hatch="///", height=0.62)
        for i, value in enumerate(values):
            total = value + (failed[i] if with_failure else 0)
            axis.text(total + (65 if with_failure else 9), i, f"{total:,.1f}", va="center", fontsize=8)
        axis.set_xlim(0, 5500 if with_failure else 650)
        axis.set_title("All observed attempts" if with_failure else "Successful calls only", fontsize=10)
        axis.set_xlabel("Complete-pool seconds")
        axis.grid(axis="x", alpha=0.2)
    axes[0].set_yticks(range(4), labels)
    axes[0].invert_yaxis()
    axes[0].text(0.98, -0.27, "Hatched: failed Astra call", transform=axes[0].transAxes, ha="right", fontsize=8)
    fig.tight_layout()
    save_figure(fig, "revision_cost")


def paired_figure(revision):
    rows = revision["replay"]["paired"]
    fig, axes = plt.subplots(2, 2, figsize=(7.1, 5.0), sharex=True)
    options = [
        ("batch_random_direct", "wall_sec", "Paired direct", PALETTE[0], "-"),
        ("streaming_top_quarter", "wall_sec", "Stream / all attempts", PALETTE[1], "-"),
        ("streaming_top_quarter", "successful_wall_sec", "Stream / successful only", PALETTE[2], "--"),
    ]
    for column, window in enumerate(WINDOWS):
        for policy, timing, label, color, line in options:
            data = rows_matching(
                rows, judge="astra", window=window, batch_order="permuted", policy=policy, timing=timing
            )
            data = sorted(
                [x for x in data if x["budget_sec"] / x["direct_pool_sec"] <= 1.00001], key=lambda x: x["budget_sec"]
            )
            xx = [x["budget_sec"] / x["direct_pool_sec"] for x in data]
            for row, key in enumerate(("mean_achievements", "probability_any_achievement")):
                axes[row, column].plot(
                    xx, [x[key] for x in data], label=label, color=color, linestyle=line, marker="o", markersize=2.5
                )
        axes[0, column].set_title(window[1:].replace("_", "-"))
        axes[1, column].set_xlabel("Budget / full direct-pool cost")
        axes[1, column].set_ylim(-0.03, 1.05)
        for ax in axes[:, column]:
            ax.set_xlim(0, 1.02)
            ax.grid(alpha=0.2)
    axes[0, 0].set_ylabel("Expected qualifications")
    axes[1, 0].set_ylabel("Probability of at least one")
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="lower center", ncol=3, fontsize=8, frameon=False)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    save_figure(fig, "revision_paired")


def frontier_figure(revision):
    data = pd.DataFrame(revision["replay"]["cost_grid"])
    data = data.loc[(data.policy == "streaming_top_quarter") & (data.normalized_budget == 0.25)]
    fig, axes = plt.subplots(2, 2, figsize=(7.1, 5.7), sharex=True, sharey=True)
    limit = max(abs(data.paired_yield_difference.min()), abs(data.paired_yield_difference.max()))
    for row, window in enumerate(WINDOWS):
        for column, timing in enumerate(("wall_sec", "successful_wall_sec")):
            cohort = data.loc[(data.window == window) & (data.timing == timing)]
            grid = cohort.pivot(
                index="scoring_scale", columns="evaluation_scale", values="paired_yield_difference"
            ).sort_index(ascending=False)
            im = axes[row, column].imshow(grid.to_numpy(), cmap="RdBu", vmin=-limit, vmax=limit, aspect="auto")
            axes[row, column].set_xticks(range(len(grid.columns)), [f"{x:g}" for x in grid.columns])
            axes[row, column].set_yticks(range(len(grid.index)), [f"{x:g}" for x in grid.index])
            for i in range(len(grid)):
                for j in range(len(grid.columns)):
                    value = grid.iloc[i, j]
                    axes[row, column].text(
                        j,
                        i,
                        f"{value:+.1f}",
                        ha="center",
                        va="center",
                        fontsize=7,
                        color="white" if abs(value) > limit * 0.6 else "black",
                    )
            if row == 0:
                axes[row, column].set_title(
                    "All observed attempts" if column == 0 else "Successful-call scenario", fontsize=10
                )
            if column == 0:
                axes[row, column].set_ylabel(window[1:].replace("_", "-") + "\nScoring-cost multiplier")
            if row == 1:
                axes[row, column].set_xlabel("Evaluation-cost multiplier")
    fig.subplots_adjust(left=0.12, right=0.97, bottom=0.22, top=0.94, hspace=0.22, wspace=0.12)
    bar = fig.colorbar(im, cax=fig.add_axes([0.25, 0.075, 0.55, 0.035]), orientation="horizontal")
    bar.set_label("Streaming minus paired direct: expected qualification count", fontsize=9)
    save_figure(fig, "revision_frontier")


def main_tables(original, revision):
    paired = revision["replay"]["paired"]
    paired_rows = []
    for window in WINDOWS:
        for mode in ("frozen", "permuted"):
            chosen = rows_matching(
                paired, judge="astra", window=window, batch_order=mode, timing="wall_sec", budget_sec=120.0
            )
            direct = rows_matching(chosen, policy="batch_random_direct")[0]
            stream = rows_matching(chosen, policy="streaming_top_quarter")[0]
            paired_rows.append(
                [
                    window[1:].replace("_", "--"),
                    mode.capitalize(),
                    number(direct["probability_any_achievement"], 3),
                    number(stream["probability_any_achievement"], 3),
                    number(direct["mean_achievements"]),
                    number(stream["mean_achievements"]),
                ]
            )
    table(
        DOC / "table_revision_paired.tex",
        ["Scenario", "Batch order", r"$P_D(\geq1)$", r"$P_S(\geq1)$", "$E[N_D]$", "$E[N_S]$"],
        paired_rows,
        "Post hoc paired controls at 120 seconds. Direct (D) evaluates all batch members; streaming (S) evaluates the top two after scoring. Both use the same batch order. Full scoring costs are charged; successful-call-only values happen to coincide at this budget. These are conditional schedule averages, not market-population probabilities.",
        "tab:paired",
        "llrrrr",
    )
    cross_rows = []
    for window in WINDOWS:
        full = rows_matching(revision["crossovers"], judge="astra", window=window, timing="wall_sec")[0]
        success = rows_matching(revision["crossovers"], judge="astra", window=window, timing="successful_wall_sec")[0]
        cross_rows.append(
            [
                window[1:].replace("_", "--"),
                number(100 * full["base_rate"]),
                number(100 * full["precision"]),
                number(full["a_over_e_upper_bound"], 3),
                number(full["observed_e_sec"]),
                number(success["evaluation_break_even_sec"]),
                number(full["evaluation_break_even_sec"]),
            ]
        )
    table(
        DOC / "table_revision_crossover.tex",
        ["Scenario", r"$p$ (\%)", r"$q$ (\%)", "$a/e$ bound", "Observed $e$", r"$e^*_{\rm succ}$", r"$e^*_{\rm full}$"],
        cross_rows,
        "Original-cohort stationary crossover from Equation~\\ref{eq:break_even}; times are seconds per candidate. The top-quarter fraction is 0.25. Equality is the crossover; screening requires evaluation cost above it, holding precision and scoring cost fixed. This is not a measured engine speed comparison.",
        "tab:crossover",
        "lrrrrrr",
    )
    names = {
        "nonnegative_return": r"$R\geq0$",
        "drawdown_at_most_30pct": r"$D\leq0.30$",
        "segment_win_rate_at_least_50pct": r"$W\geq0.50$",
        "at_least_12_segments": r"$n_{\rm seg}\geq12$",
        "joint": "Joint target",
        "joint_and_12_segments": r"Joint and $n_{\rm seg}\geq12$",
    }
    rows = []
    for key, label in names.items():
        entry = [label]
        for window in WINDOWS:
            row = rows_matching(revision["screening"]["label_components"], window=window, endpoint=key)[0]
            entry += [f"{100 * row['base_rate']:.1f} / {100 * row['selected_rate']:.1f}", f"{100 * row['lift']:+.1f}"]
        rows.append(entry)
    table(
        DOC / "table_revision_components.tex",
        ["Condition", "2022--23 base / top", "Lift", "2024--25 base / top", "Lift"],
        rows,
        "Post hoc component analysis of the original cohort, ranked by Astra's joint-target score. "
        "Base rates use all 64 programs. "
        "Top-quarter rates use 16 selections, with fractional weights for scores tied at the cutoff. "
        "Missing metrics count as failures for the corresponding condition. "
        "Rates are percentages and lift is their difference in percentage points.",
        "tab:components",
        "lrrrr",
    )
    screen_rows = []
    for row in original["screening"]:
        low, high = row["family_bootstrap_ci"]
        screen_rows.append(
            [
                row["input"].capitalize(),
                "Original" if row["judgment"] == "original" else "Alt. prompt",
                row["model"].capitalize(),
                f"{100 * row['mean_lift']:.1f}",
                f"[{100 * low:.1f}, {100 * high:.1f}]",
                f"{100 * row['activity_sensitivity']['mean_lift']:.1f}",
            ]
        )
    table(
        DOC / "table_screening.tex",
        ["Prices", "Context", "Judge", r"$\Delta$ (pp)", r"95\% family CI", r"Active $\Delta$"],
        screen_rows,
        "The original primary endpoint is unchanged. Alternate prompts were issued before outcomes but incorrectly described residual-segment valuation; they are not a validated clarification treatment. Active enrichment adds the frozen 12-segment requirement.",
        "tab:screening",
        "lllrrr",
    )


def appendix_tables(original, revision):
    activities = [x for x in revision["activity"] if x["achieved"]]
    rows = [
        [
            x["id"],
            x["window"][1:].replace("_", "--"),
            x["closed_segments"],
            x["cost_projected_open_segments"],
            f"{100 * x['return']:.1f}",
            f"{100 * x['drawdown']:.1f}",
            f"{100 * x['win_rate']:.1f}",
            f"{100 * x['mean_exposure']:.1f}",
            f"{x['holding_calendar_days_mean']:.1f}",
        ]
        for x in activities
    ]
    table(
        DOC / "table_revision_activity.tex",
        ["ID", "Scenario", "Closed", "Open", r"$R$\%", r"$D$\%", r"$W$\%", r"Expo.\%", "Days"],
        rows,
        "Every qualifying primary outcome in the original 64-program cohort. Open denotes a residual cycle projected at cost; none of these qualifying outcomes has one. Exposure is the mean daily invested-value/equity ratio. Days is mean calendar holding duration across cycles; for any residual cycle the activity audit uses window end, not its reported segment end date.",
        "tab:activity",
        "llrrrrrrr",
    )
    calls = [x for x in revision["calls"] if x["category"] == "judgments"]
    rows = [
        [
            x["job_id"].replace("judge_", "").replace("_", "-"),
            x["attempt"].split("_")[-1],
            "OK" if x["status"] == "completed" else "Failed",
            f"{x['elapsed_sec']:.2f}",
            f"{x['thread_start_sec']:.2f}",
            "--" if x["turn_wall_sec"] is None else f"{x['turn_wall_sec']:.2f}",
        ]
        for x in calls
    ]
    table(
        DOC / "table_revision_calls.tex",
        ["Judge batch", "Attempt", "Status", "Outer s", "Thread s", "Turn-event s"],
        rows,
        "All original scoring calls. Outer cost includes fresh-thread setup and attempt handling. Turn-event time is not server-only compute; missing completion is retained as missing. The per-call CSV also includes generation and alternate-prompt calls, timestamps, diagnostics, and source hashes.",
        "tab:calls",
        "lllrrr",
    )
    joint_rows = []
    for target, label in (
        ("any_scenario", "Either scenario"),
        ("both_scenarios", "Both scenarios"),
        ("program_scenario_pairs", "Program--scenario pairs"),
    ):
        data = rows_matching(revision["replay"]["joint_tasks"], judge="astra", target=target, budget_sec=600.0)
        direct = rows_matching(data, policy="batch_random_direct", timing="wall_sec")[0]
        full = rows_matching(data, policy="streaming_top_quarter", timing="wall_sec")[0]
        success = rows_matching(data, policy="streaming_top_quarter", timing="successful_wall_sec")[0]
        global_success = rows_matching(data, policy="global_top_quarter", timing="successful_wall_sec")[0]
        joint_rows.append(
            [
                label,
                direct["pool_reward"],
                number(direct["mean_achievements"]),
                number(full["mean_achievements"]),
                number(success["mean_achievements"]),
                number(global_success["mean_achievements"]),
            ]
        )
    table(
        DOC / "table_revision_joint.tex",
        ["Reward definition", "Pool", "Direct", "Stream full", "Stream succ.", "Global succ."],
        joint_rows,
        "Amortized joint tasks at 600 seconds, with randomly permuted batches. Each evaluated program pays both scenarios' costs; scoring is paid once. Entries are expected reward counts. The full direct pool costs 1,024.43 seconds and is not exhausted at this budget. Full-cost global Astra completes no evaluation.",
        "tab:joint",
        "lrrrrr",
    )
    manifest = read_json(STUDY / "formal/candidate_manifest.json")
    themes = {}
    for c in manifest["candidates"]:
        themes.setdefault(c["family_id"], {"name": c["family"], "ids": []})["ids"].append(c["id"])
    table(
        DOC / "table_revision_themes.tex",
        ["Family", "Assigned mechanism theme", "Candidate IDs"],
        [[key.replace("family_", ""), val["name"], ", ".join(val["ids"])] for key, val in sorted(themes.items())],
        "Original-cohort assignments for the 16 predefined themes, with two variants per generating profile. Replication repeats these themes in three blocks each. The themes are not a random sample of all economic mechanisms.",
        "tab:themes",
        "lp{8.3cm}l",
    )
    influence = revision["screening"]["influence"]
    table(
        DOC / "table_revision_influence.tex",
        ["Omitted grouping", "Number of groups", "Minimum lift (pp)", "Maximum lift (pp)"],
        [
            [
                label,
                len(chosen := [x for x in influence if x["group"] == key]),
                f"{100 * min(x['mean_lift'] for x in chosen):.1f}",
                f"{100 * max(x['mean_lift'] for x in chosen):.1f}",
            ]
            for key, label in (
                ("family_id", "Mechanism family"),
                ("generation_job", "Generation job"),
                ("judge_astra_batch", "Scoring batch"),
            )
        ],
        "Leave-one-group-out influence on the primary mean precision lift. Each remaining cohort is reranked with the same top-quarter and tie rules. Positive ranges do not establish independence among the crossed groups.",
        "tab:influence",
        "lrrr",
    )


def benchmark_tables():
    old = benchmark_summary()
    names = {"jshs": "JSHS", "backtrader": "Backtrader", "vectorbt_numba": "VBT Numba", "vectorbt_rust": "VBT Rust"}

    def cell(values):
        return f"{np.median(values):.2f} [{min(values):.2f}, {max(values):.2f}]"

    rows = []
    for case in ("s64_d252", "s64_d756", "s256_d756"):
        for method in names:
            chosen = rows_matching(old["measurements"], case=case, method=method)
            rows.append(
                [
                    case[1:].replace("_d", "$\\times$"),
                    names[method],
                    *[cell([x[key] for x in chosen]) for key in ("first_including_setup_sec", "warm", "modified")],
                ]
            )
    table(
        DOC / "table_benchmark.tex",
        [r"Stocks $\times$ days", "Pipeline", "Setup + first", "Repeat", "Changed"],
        rows,
        "Original corrected native series: median [minimum, maximum] seconds across three processes. Changed means a source edit for JSHS and a rotation-period parameter edit for external adapters; they are different modification workloads. All five account comparisons passed exactly.",
        "tab:benchmark",
        "llrrr",
    )
    plan_path = STUDY / "revision01/benchmarks/plan.json"
    if not plan_path.exists():
        return {"status": "pending"}
    plan = read_json(plan_path)
    collected = []
    for job in plan["jobs"]:
        folder = STUDY / "revision01/benchmarks" / job["case"] / f"repeat_{job['repeat']:02}" / job["method"]
        path = folder / "worker/measurement.json"
        if not path.exists():
            return {"status": "pending", "completed": len(collected)}
        value = read_json(path)
        if value["status"] != "completed" or not all(all(r["exact"].values()) for r in value["runs"]):
            raise ValueError("incomplete benchmark parity")
        collected.append(
            {**job, "setup": value["setup_sec"], "runs": value["runs"], "source_sha256": sha256_file(path)}
        )
    summaries, rows = [], []
    for case in ("s64_d252", "s64_d756"):
        for method in names:
            chosen = rows_matching(collected, case=case, method=method)
            phases = {
                label: [next(r for r in x["runs"] if r["label"] == label) for x in chosen]
                for label in ("first", "warm", "modified")
            }
            first = [x["setup"] + r["wall_sec"] for x, r in zip(chosen, phases["first"], strict=True)]
            warm, changed = ([r["wall_sec"] for r in phases[label]] for label in ("warm", "modified"))
            ratios = [r["stage_timings_sec"]["process_cpu_sec"] / r["wall_sec"] for r in phases["warm"]]
            rows.append([case[1:].replace("_d", "$\\times$"), names[method], cell(first), cell(warm), cell(changed)])
            summaries.append(
                {
                    "case": case,
                    "method": method,
                    "first": first,
                    "warm": warm,
                    "changed": changed,
                    "warm_cpu_wall_ratios": ratios,
                    "stages": {label: [r["stage_timings_sec"] for r in phases[label]] for label in phases},
                }
            )
    table(
        DOC / "table_revision_benchmark.tex",
        [r"Stocks $\times$ days", "Pipeline", "Setup + first", "Repeat", "Changed"],
        rows,
        "Post hoc timing diagnostic: five new processes per cell with randomized implementation order, reported as median [minimum, maximum] seconds. The original series remains separate in Appendix~\\ref{app:benchmark}. Every run still passes exact common-task account checks; CPU and Backtrader phase times are included in the artifact.",
        "tab:revision_benchmark",
        "llrrr",
    )
    report = {
        "status": "completed",
        "processes": len(collected),
        "evaluations": sum(len(x["runs"]) for x in collected),
        "summaries": summaries,
        "measurements": collected,
    }
    (STUDY / "revision01/benchmark_summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    original = read_json(STUDY / "formal/analysis/results.json")
    revision = read_json(STUDY / "revision01/results.json")
    if revision["repetitions"] != 10000:
        raise ValueError("manuscript requires the full declared replay count")
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 9,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "pdf.fonttype": 42,
        }
    )
    cost_figure(original)
    paired_figure(revision)
    frontier_figure(revision)
    main_tables(original, revision)
    appendix_tables(original, revision)
    benchmark = benchmark_tables()
    print(
        json.dumps(
            {
                "revision_sha256": sha256_file(STUDY / "revision01/results.json"),
                "benchmark_status": benchmark["status"],
                "benchmark_processes": benchmark.get("processes", benchmark.get("completed")),
            }
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
