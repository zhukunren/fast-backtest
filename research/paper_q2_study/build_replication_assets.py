"""Generate integrated manuscript tables and figures from locked replication results."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyBboxPatch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import read_json, sha256_file

STUDY = ROOT / "output/paper_q2_20261028"
REPLICATION = STUDY / "replication_20261030"
SOURCE = ROOT / "research/papers/paper_submission/current_q2"


def point_and_interval(result, judge, endpoint, cluster):
    key = (judge, endpoint, "all")
    names = ("judge", "endpoint", "generator_subset")
    point = next(row for row in result["screening"]["points"] if tuple(row[name] for name in names) == key)
    interval = next(
        row["percentile_95_interval"]
        for row in result["screening"][cluster]["screening"]
        if tuple(row[name] for name in names) == key
    )
    return point["mean_lift"], interval


def tables(result):
    value, interval = point_and_interval(result, "astra", "achieved", "primary_block_bootstrap")
    (SOURCE / "replication_numbers.tex").write_text(
        r"\newcommand{\ReplicationLift}{"
        + f"{value * 100:.1f}"
        + "}\n"
        + r"\newcommand{\ReplicationCILow}{"
        + f"{interval[0] * 100:.1f}"
        + "}\n"
        + r"\newcommand{\ReplicationCIHigh}{"
        + f"{interval[1] * 100:.1f}"
        + "}\n",
        encoding="utf-8",
    )
    lines = [
        r"\begin{table}[tb]",
        r"\centering\small",
        r"\caption{Prospective replication screening effects. Lifts and interval endpoints are percentage points, equally averaged across scenarios. Complete-block resampling (48 blocks) is primary; theme-cluster resampling draws 16 predefined theme groups with all their blocks. Theme composition can change in a resample. Both use 10,000 paired draws.}\label{tab:replication_screening}",
        r"\begin{tabular}{llrrr}",
        r"\toprule",
        r"Judge & Target & Lift & Block 95\% interval & Theme-cluster 95\% \\",
        r"\midrule",
    ]
    for judge in ("astra", "sol"):
        for endpoint, label in (("achieved", "Joint"), ("active_achieved", r"Joint + $\geq12$ cycles")):
            value, block = point_and_interval(result, judge, endpoint, "primary_block_bootstrap")
            _, family = point_and_interval(result, judge, endpoint, "fixed_family_sensitivity")
            lines.append(
                f"{judge.title()} & {label} & {100 * value:.1f} & $[{100 * block[0]:.1f}, {100 * block[1]:.1f}]$ & $[{100 * family[0]:.1f}, {100 * family[1]:.1f}]$ "
                + r"\\"
            )
    lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{table}"])
    (SOURCE / "table_replication_screening.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    lines = [
        r"\begin{table}[tb]",
        r"\centering\small",
        r"\caption{Replication qualified discoveries at half the complete direct-pool cost, before pool exhaustion. Values are means over 10,000 paired whole-block order/tie randomizations using Astra and all observed scoring costs. Each scenario is a standalone task charged the full score packet. These are conditional replay means, not population intervals.}\label{tab:replication_budget}",
        r"\begin{tabular}{lrrrr}",
        r"\toprule",
        r"Scenario & Budget (s) & Paired direct & Streaming & Global quarter \\",
        r"\midrule",
    ]
    selected = [
        row
        for row in result["replay"]["observed"]
        if row["judge"] == "astra"
        and row["endpoint"] == "achieved"
        and row["timing"] == "wall_sec"
        and row["block_order"] == "permuted"
        and row["budget_kind"] == "normalized"
        and np.isclose(row["normalized_budget"], 0.5)
    ]
    for window in sorted({row["window"] for row in selected}):
        data = {row["policy"]: row for row in selected if row["window"] == window}
        direct = data["paired_batch_random_direct"]
        values = [
            data[name]["mean_achievements"]
            for name in ("paired_batch_random_direct", "streaming_top_quarter", "global_top_quarter")
        ]
        lines.append(
            window.removeprefix("w").replace("_", "--")
            + f" & {direct['budget_sec']:.2f} & {values[0]:.2f} & {values[1]:.2f} & {values[2]:.2f} "
            + r"\\"
        )
    lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{table}"])
    (SOURCE / "table_replication_budget.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def workflow():
    fig, ax = plt.subplots(figsize=(6.5, 1.65), layout="constrained")
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 2)
    ax.axis("off")
    labels = [
        "Freeze task\nand source",
        "Generate\nprogram cohort",
        "Lock blinded\nscores",
        "Evaluate all\nassembled code",
        "Pair schedules\nand costs",
    ]
    for index, label in enumerate(labels):
        x = index * 2 + 0.07
        ax.add_patch(
            FancyBboxPatch(
                (x, 0.72),
                1.72,
                0.93,
                boxstyle="round,pad=0.025",
                facecolor="#f8fafc",
                edgecolor="#475467",
                linewidth=0.8,
            )
        )
        ax.text(x + 0.86, 1.185, label, ha="center", va="center", fontsize=8)
        if index < 4:
            ax.annotate(
                "",
                xy=(x + 1.97, 1.185),
                xytext=(x + 1.75, 1.185),
                arrowprops={"arrowstyle": "->", "color": "#475467", "lw": 0.8},
            )
    ax.text(5, 0.34, "Original: 64 programs. Replication: 192 requested, 176 assembled.", ha="center", fontsize=7.5)
    ax.text(
        5,
        0.05,
        "Failures remain in the funnel; replication analysis was locked before its outcomes.",
        ha="center",
        fontsize=7,
    )
    fig.savefig(SOURCE / "figures/workflow.pdf", metadata={"CreationDate": None, "ModDate": None})
    plt.close(fig)


def screening_figure(original, uncertainty, replication):
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 3.8), sharex=True, sharey=True, layout="constrained")
    for ax, endpoint, title in zip(
        axes, ("achieved", "active_achieved"), ("Joint target", "Joint + at least 12 cycles"), strict=True
    ):
        labels, row_index = [], 0
        for judge in ("astra", "sol"):
            old = next(
                row
                for row in original["screening"]
                if row["input"] == "primary" and row["judgment"] == "original" and row["model"] == judge
            )
            old_point = old["mean_lift"] if endpoint == "achieved" else old["activity_sensitivity"]["mean_lift"]
            old_ci = next(
                row["paired_family_percentile_interval"]
                for row in uncertainty["uncertainty"]["screening"]
                if row["score"] == f"original_{judge}_joint" and row["endpoint"] == endpoint
            )
            entries = [(f"Original {judge.title()} (theme)", old_point, old_ci, "#667085", "s")]
            for key, cluster in (("primary_block_bootstrap", "block"), ("fixed_family_sensitivity", "theme")):
                value, interval = point_and_interval(replication, judge, endpoint, key)
                entries.append(
                    (
                        f"New {judge.title()} ({cluster})",
                        value,
                        interval,
                        "#175cd3" if cluster == "block" else "#667085",
                        "o",
                    )
                )
            for label, value, interval, color, marker in entries:
                ax.hlines(row_index, interval[0] * 100, interval[1] * 100, color=color, lw=1.4)
                ax.plot(value * 100, row_index, marker=marker, color=color, markersize=4)
                labels.append(label)
                row_index += 1
        ax.axvline(0, color="#475467", ls="--", lw=0.8)
        ax.set_yticks(range(len(labels)), labels, fontsize=7)
        ax.set_ylim(len(labels) - 0.5, -0.5)
        ax.set_xlim(-7, 38)
        ax.set_xticks([0, 10, 20, 30])
        ax.set_title(title, fontsize=8.5, fontweight="bold")
        ax.set_xlabel("Mean precision lift (pp)", fontsize=8)
        ax.grid(axis="x", color="#eaecf0", lw=0.6)
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(axis="x", labelsize=7)
    fig.savefig(SOURCE / "figures/replication_screening.pdf", metadata={"CreationDate": None, "ModDate": None})
    plt.close(fig)


def cost_map(result):
    rows = [
        row
        for row in result["replay"]["relative_cost_budget_map"]
        if row["judge"] == "astra" and row["endpoint"] == "achieved" and row["timing"] == "wall_sec"
    ]
    policies = ("streaming_top_quarter", "global_top_quarter")
    limit = max(abs(row["paired_yield_difference"]) for row in rows if row["policy"] in policies)
    fig, axes = plt.subplots(2, 2, figsize=(6.6, 5.6), layout="constrained")
    for r, window in enumerate(sorted({row["window"] for row in rows})):
        for c, policy in enumerate(policies):
            selected = [row for row in rows if row["window"] == window and row["policy"] == policy]
            ratios = sorted({row["relative_cost_multiplier_ratio"] for row in selected})
            betas = sorted({row["normalized_budget"] for row in selected})
            matrix = np.full((len(betas), len(ratios)), np.nan)
            actual = {}
            for row in selected:
                x, y = ratios.index(row["relative_cost_multiplier_ratio"]), betas.index(row["normalized_budget"])
                matrix[y, x] = row["paired_yield_difference"]
                actual[x] = row["actual_mean_scoring_to_evaluation_cost_ratio"]
            if not np.isfinite(matrix).all():
                raise ValueError("missing cost-map cell")
            ax = axes[r, c]
            plot = ax.imshow(matrix, origin="lower", aspect="auto", cmap="RdBu", vmin=-limit, vmax=limit)
            ticks = [0, 3, 5, 7, 10, 12, 14]
            ax.set_xticks(ticks, [f"{actual[index]:.2g}" for index in ticks], rotation=45, ha="right", fontsize=7)
            ax.set_yticks(range(len(betas)), [f"{value:.0%}" for value in betas], fontsize=7)
            ax.axvline(ratios.index(1), color="#111827", ls="--", lw=0.8)
            if matrix.min() < 0 < matrix.max():
                ax.contour(matrix, levels=[0], colors="#475467", linewidths=0.6)
            name = "Streaming" if c == 0 else "Global quarter"
            ax.set_title(window.removeprefix("w").replace("_", "-") + " / " + name, fontsize=8.5)
            ax.set_xlabel("Scoring/evaluation cost ratio", fontsize=7.5)
            ax.set_ylabel("Budget / direct-pool cost", fontsize=7.5)
    bar = fig.colorbar(plot, ax=axes, shrink=0.83, pad=0.02)
    bar.set_label("Screening minus direct expected count", fontsize=7.5)
    bar.ax.tick_params(labelsize=7)
    fig.savefig(SOURCE / "figures/replication_cost_budget.pdf", metadata={"CreationDate": None, "ModDate": None})
    plt.close(fig)


def main():
    (SOURCE / "figures").mkdir(parents=True, exist_ok=True)
    result_path = REPLICATION / "formal/analysis/results.json"
    original_path = STUDY / "formal/analysis/results.json"
    uncertainty_path = STUDY / "semantic_audit_20261030/uncertainty_and_cost.json"
    result = read_json(result_path)
    tables(result)
    plt.rcParams.update({"font.family": "DejaVu Sans", "pdf.fonttype": 42})
    workflow()
    screening_figure(read_json(original_path), read_json(uncertainty_path), result)
    cost_map(result)
    outputs = [
        SOURCE / name
        for name in (
            "replication_numbers.tex",
            "table_replication_screening.tex",
            "table_replication_budget.tex",
            "figures/workflow.pdf",
            "figures/replication_screening.pdf",
            "figures/replication_cost_budget.pdf",
        )
    ]
    report = {
        "inputs": {
            str(path.relative_to(ROOT)): sha256_file(path) for path in (result_path, original_path, uncertainty_path)
        },
        "outputs": {str(path.relative_to(ROOT)): sha256_file(path) for path in outputs},
        "implementation_sha256": sha256_file(Path(__file__)),
    }
    (REPLICATION / "manuscript_revision/assets.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"generated_assets": len(outputs)}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
