"""Render bounded reviewer diagnostics and numerical-coordinate decision grids."""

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

from tools.paper_q2_study import build_replication_assets
from tools.paper_q2_study.common import read_json, sha256_file

STUDY = ROOT / "output/paper_q2_20261028"
PRESUB = STUDY / "presubmission_20261031"
SOURCE = ROOT / "research/papers/paper_submission/current_q2"


def table(filename, caption, label, columns, header, rows):
    lines = [
        r"\begin{table}[tb]",
        r"\centering\small",
        "\\caption{" + caption + "}\\label{" + label + "}",
        "\\begin{tabular}{" + columns + "}",
        r"\toprule",
        header,
        r"\midrule",
        *rows,
        r"\bottomrule",
        r"\end{tabular}",
        r"\end{table}",
    ]
    (SOURCE / filename).write_text("\n".join(lines) + "\n", encoding="utf-8")


def cohort_table(inputs):
    frame = pd.DataFrame(inputs["replication_records"])
    windows = [data for _, data in frame.groupby("window", sort=True)]
    first = windows[0]
    by_model = {
        model: int(((first.generator_id == model) & (first.assembly_status == "completed")).sum())
        for model in ("astra", "sol")
    }
    requested, assembled = len(first), int((first.assembly_status == "completed").sum())
    rows = [
        f"Requested programs (shared pool) & \\multicolumn{{2}}{{c}}{{{requested} (96 per generator)}} " + r"\\",
        f"Assembled programs (shared pool) & \\multicolumn{{2}}{{c}}{{{assembled} (Astra {by_model['astra']}; Sol {by_model['sol']})}} "
        + r"\\",
        f"Unavailable after generation & \\multicolumn{{2}}{{c}}{{{requested - assembled} (Astra {96 - by_model['astra']}; Sol {96 - by_model['sol']})}} "
        + r"\\",
    ]
    for name, count in (
        ("Valid financial evaluations", lambda d: int(d.valid.sum())),
        ("Joint qualifications", lambda d: int(d.achieved.sum())),
        (r"Joint + $\geq12$ reported cycles", lambda d: int(d.active_achieved.sum())),
        ("Zero-cycle valid outcomes", lambda d: int((d.loc[d.valid, "segments"] == 0).sum())),
    ):
        rows.append(f"{name} & {count(windows[0])} & {count(windows[1])} " + r"\\")
    table(
        "table_presubmission_cohort.tex",
        "Prospective replication funnel. Requested and assembled programs are shared across scenarios, not added across columns. Eight generation startup failures account for 16 unavailable proposals; none was replaced. Zero-cycle outcomes retain missing economic returns and fail the joint label.",
        "tab:replication_cohort",
        "lcc",
        r"Stage or outcome & 2022--23 & 2024--25 \\",
        rows,
    )


def selection_table(result):
    source = result["selection_quality"]["rows"]
    rows = []
    choices = [
        ("astra", "global_quarter", "Astra: global quarter"),
        ("astra", "one_best_per_block", "Astra: one best per block"),
        ("sol", "global_quarter", "Sol: global quarter"),
        ("sol", "one_best_per_block", "Sol: one best per block"),
        ("astra", "one_random_per_block", "One random per block"),
    ]
    for judge, policy, label in choices:
        pair = sorted(
            [row for row in source if row["judge"] == judge and row["selection"] == policy],
            key=lambda row: row["window"],
        )
        retained = f"{pair[0]['selected_n']} ({pair[0]['retained_fraction'] * 100:.2f})"
        cells = [f"{row['expected_precision'] * 100:.2f} & {row['expected_recall'] * 100:.2f}" for row in pair]
        rows.append(label + " & " + retained + " & " + " & ".join(cells) + r" \\")
    table(
        "table_presubmission_selection.tex",
        "Post hoc selection quality without a time budget. Precision and recall are expectations under uniform score ties; the random comparator selects one member uniformly in each of the same 48 blocks. It is a constraint-matched diagnostic, not a deployment policy charged for scoring. The matched-cardinality global-48 comparison is supplied separately.",
        "tab:selection_constraints",
        "llrrrr",
        r"Selection & Kept $n$ (\%) & \multicolumn{2}{c}{2022--23 (\%)} & \multicolumn{2}{c}{2024--25 (\%)} \\"
        + "\n"
        + r" & & Precision & Recall & Precision & Recall \\",
        rows,
    )


def crossover_table(result):
    rows = []
    data = [row for row in result["stationary_crossovers"] if row["judge"] == "astra"]
    for cohort, label in (("replication", "Replication"), ("original", "Original")):
        for window in sorted({row["window"] for row in data if row["cohort"] == cohort}):
            pair = {row["timing"]: row for row in data if row["cohort"] == cohort and row["window"] == window}
            success, full = pair["successful_wall_sec"], pair["wall_sec"]
            if success["kind"] != "finite" or full["kind"] != "finite":
                raise ValueError("unexpected nonfinite displayed crossover")
            rows.append(
                f"{label} & {window.removeprefix('w').replace('_', '--')} & {success['mean_evaluation_sec']:.2f} & "
                f"{success['mean_scoring_sec']:.2f} & {success['seconds']:.2f} & {full['seconds']:.2f} " + r"\\"
            )
    table(
        "table_presubmission_crossover.tex",
        r"Illustrative stationary diagnostics for Astra using unrounded observations and global retention $f=0.25$. All times are seconds per program. $a_{\rm succ}$ excludes failed calls; $e^*$ is the evaluation-cost crossover from Equation~\ref{eq:break_even}. Replication full and successful scoring costs coincide. These are conditional point estimates, not portable thresholds or engine speedups.",
        "tab:crossover",
        "llrrrr",
        r"Cohort & Scenario & Observed $e$ & $a_{\rm succ}$ & $e^*_{\rm succ}$ & $e^*_{\rm full}$ \\",
        rows,
    )


def time_tables(result, inputs):
    accounting = result["cost_accounting"]
    names = {"judge": "Scoring: 96 calls, both judges", "outcomes": "Evaluation: 352 outcomes"}
    rows = [
        f"{names[row['stage']]} & {row['charged_process_sec']:,.2f} & {row['elapsed_stage_sec']:,.2f} & {row['outside_charged_boundary_sec']:,.2f} "
        + r"\\"
        for row in accounting["stages"]
    ]
    table(
        "table_presubmission_time.tex",
        "Replication time boundaries, in seconds. Scoring process time partitions into Astra 1,403.83 and Sol 1,217.17; evaluation process time partitions into 653.06 and 642.10 for the two scenarios. Stage gaps include resource-gate waiting and supervisory work, not identified pure inference. Generation total is incomplete and excluded from this summary.",
        "tab:time_boundaries",
        "lrrr",
        r"Observed series & Charged processes & Elapsed stage & Outside charged \\",
        rows,
    )
    rows = []
    for row in accounting["by_model"]:
        residual = sum(
            row[key]
            for key in (
                "other_measured_call_sec",
                "other_worker_and_cleanup_sec",
                "interpreter_finalization_and_poll_sec",
            )
        )
        rows.append(
            f"{row['model'].title()} & {row['process_sec']:,.2f} & {row['server_initialization_sec']:.2f} & {row['thread_setup_sec']:.2f} & {row['recorded_turn_elapsed_sec']:,.2f} & {residual:.2f} "
            + r"\\"
        )
    table(
        "table_presubmission_time_components.tex",
        "Recorded judging-process components in the replication (48 calls per model; seconds). The disjoint intervals sum to the process total. Residual includes other client work, cleanup, interpreter/finalization and polling. Turn elapsed includes transport and waiting and is not server-only inference; residual time is not proven wholly removable startup.",
        "tab:time_components",
        "lrrrrr",
        r"Judge & Full process & Server setup & Thread setup & Turn elapsed & Residual \\",
        rows,
    )


def numerical_cost_grid(replication):
    rows = [
        row
        for row in replication["replay"]["relative_cost_budget_map"]
        if row["judge"] == "astra" and row["endpoint"] == "achieved" and row["timing"] == "wall_sec"
    ]
    policies = ("streaming_top_quarter", "global_top_quarter")
    limit = max(abs(row["paired_yield_difference"]) for row in rows if row["policy"] in policies)
    positive_ratios = [
        row["actual_mean_scoring_to_evaluation_cost_ratio"]
        for row in rows
        if row["actual_mean_scoring_to_evaluation_cost_ratio"] > 0
    ]
    shared_threshold, shared_maximum = min(positive_ratios), max(positive_ratios)
    fig, axes = plt.subplots(2, 2, figsize=(6.6, 5.6), layout="constrained")
    for row_index, window in enumerate(sorted({row["window"] for row in rows})):
        for column, policy in enumerate(policies):
            data = [row for row in rows if row["window"] == window and row["policy"] == policy]
            ratios = sorted({row["relative_cost_multiplier_ratio"] for row in data})
            betas = sorted({row["normalized_budget"] for row in data})
            z = np.full((len(betas), len(ratios)), np.nan)
            x = np.zeros(len(ratios))
            for row in data:
                i, j = betas.index(row["normalized_budget"]), ratios.index(row["relative_cost_multiplier_ratio"])
                z[i, j] = row["paired_yield_difference"]
                x[j] = row["actual_mean_scoring_to_evaluation_cost_ratio"]
            if not np.isfinite(z).all():
                raise ValueError("cost-grid cell missing")
            xx, yy = np.meshgrid(x, betas)
            ax = axes[row_index, column]
            ax.set_xscale("symlog", linthresh=shared_threshold, linscale=0.65)
            plot = ax.scatter(
                xx.ravel(),
                yy.ravel(),
                c=z.ravel(),
                marker="s",
                s=16,
                cmap="RdBu",
                vmin=-limit,
                vmax=limit,
                edgecolors="none",
            )
            ax.axvline(x[ratios.index(1)], color="#111827", ls="--", lw=0.8)
            if z.min() < 0 < z.max():
                ax.contour(x, betas, z, levels=[0], colors="#475467", linewidths=0.6)
            ax.set_xlim(-0.15 * shared_threshold, shared_maximum * 1.1)
            ax.set_ylim(0.025, 1.025)
            ax.set_xticks([0, 0.05, 0.2, 1, 5, 15], ["0", ".05", ".2", "1", "5", "15"])
            ax.set_yticks([0.05, 0.25, 0.5, 0.75, 1], ["5%", "25%", "50%", "75%", "100%"])
            ax.minorticks_off()
            ax.tick_params(labelsize=7)
            ax.set_xlabel("Scoring/evaluation cost ratio", fontsize=7.5)
            ax.set_ylabel("Budget / direct-pool cost", fontsize=7.5)
            name = "Streaming" if column == 0 else "Global quarter"
            ax.set_title(window.removeprefix("w").replace("_", "-") + " / " + name, fontsize=8.5)
    bar = fig.colorbar(plot, ax=axes, shrink=0.83, pad=0.02)
    bar.set_label("Screening minus direct expected count", fontsize=7.5)
    bar.ax.tick_params(labelsize=7)
    fig.savefig(SOURCE / "figures/replication_cost_budget.pdf", metadata={"CreationDate": None, "ModDate": None})
    plt.close(fig)


def main():
    inputs = read_json(PRESUB / "input_data.json")
    result = read_json(PRESUB / "results.json")
    replication = read_json(STUDY / "replication_20261030/formal/analysis/results.json")
    build_replication_assets.main()
    cohort_table(inputs)
    selection_table(result)
    crossover_table(result)
    time_tables(result, inputs)
    numerical_cost_grid(replication)
    names = [
        "table_presubmission_cohort.tex",
        "table_presubmission_selection.tex",
        "table_presubmission_crossover.tex",
        "table_presubmission_time.tex",
        "table_presubmission_time_components.tex",
        "figures/replication_cost_budget.pdf",
    ]
    report = {
        "inputs": {name: sha256_file(PRESUB / name) for name in ("input_data.json", "results.json")},
        "outputs": {name: sha256_file(SOURCE / name) for name in names},
        "implementation_sha256": sha256_file(Path(__file__)),
        "new_experiment_calls": False,
    }
    (PRESUB / "assets.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print({"generated_presubmission_assets": len(names)}, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
