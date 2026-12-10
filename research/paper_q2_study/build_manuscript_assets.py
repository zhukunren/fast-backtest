"""Generate publication figures and numeric TeX directly from the new evidence."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import read_json, sha256_file

STUDY = ROOT / "output/paper_q2_20261028"
DOC = ROOT / "research/papers/paper_submission/current_q2"
FIGURES = DOC / "figures"
PALETTE = ["#214E70", "#CC6B3D", "#3B8A78", "#8C6BB1", "#7A8A99"]
WINDOWS = ("w2022_2023", "w2024_2025")


def save_figure(fig, name):
    fig.savefig(FIGURES / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(FIGURES / f"{name}.png", bbox_inches="tight", dpi=180)
    plt.close(fig)


def benchmark_summary():
    plan = read_json(STUDY / "benchmarks/protocol_v2.json")
    rows = []
    evidence = {}
    for job in plan["jobs"]:
        folder = Path(job["fixture"])
        output = STUDY / "benchmarks/formal_v2" / folder.name / f"repeat_{job['repeat']:02}" / job["method"]
        measurement = output / "worker/measurement.json"
        process_path = output / "process/attempt.json"
        data, process = read_json(measurement), read_json(process_path)
        if (
            not data["cache_empty_before_imports"]
            or data["worker_source_sha256"] != plan["code_sha256"]["tools/paper_q2_study/benchmark_worker.py"]
        ):
            raise ValueError("cache isolation or worker identity mismatch")
        if (
            data["status"] != "completed"
            or process["exit_code"] != 0
            or process["timed_out"]
            or not all(all(run["exact"].values()) for run in data["runs"])
        ):
            raise ValueError(f"incomplete or unequal native comparison: {output}")
        times = {run["label"]: run["wall_sec"] for run in data["runs"]}
        rows.append(
            {
                "case": folder.name,
                "repeat": job["repeat"],
                "method": job["method"],
                "setup_sec": data["setup_sec"],
                "first_including_setup_sec": data["setup_sec"] + times["first"],
                "peak_rss_bytes": process["peak_process_tree_rss_bytes"],
                "versions": data["versions"],
                **times,
            }
        )
        evidence[str(measurement.relative_to(STUDY)).replace("\\", "/")] = sha256_file(measurement)
        evidence[str(process_path.relative_to(STUDY)).replace("\\", "/")] = sha256_file(process_path)
    return {"protocol": plan, "measurements": rows, "evidence_sha256": evidence}


def workflow_figure():
    fig, ax = plt.subplots(figsize=(7.1, 1.9))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 2)
    ax.axis("off")
    boxes = [
        (0.05, "Generate\n64 programs"),
        (2.65, "Score without\noutcomes"),
        (5.25, "Evaluate every\nprogram"),
        (7.85, "Replay fixed\nbudget policies"),
    ]
    for index, (x, label) in enumerate(boxes):
        ax.add_patch(
            FancyBboxPatch(
                (x, 0.8), 2.05, 0.85, boxstyle="round,pad=0.035", facecolor="#EDF3F7", edgecolor=PALETTE[0], linewidth=1
            )
        )
        ax.text(x + 1.025, 1.225, label, ha="center", va="center", fontsize=10)
        if index < 3:
            ax.add_patch(
                FancyArrowPatch(
                    (x + 2.1, 1.225),
                    (boxes[index + 1][0] - 0.06, 1.225),
                    arrowstyle="-|>",
                    mutation_scale=12,
                    color=PALETTE[0],
                )
            )
    ax.text(3.675, 0.32, "Scores locked", ha="center", fontsize=8.5, color="#41505E")
    ax.text(6.275, 0.32, "All candidates retained", ha="center", fontsize=8.5, color="#41505E")
    save_figure(fig, "workflow")


def screening_figure(result):
    fig, ax = plt.subplots(figsize=(7.1, 3.2))
    original = [row for row in result["screening"] if row["input"] == "primary"]
    raw = [row for row in result["screening"] if row["input"] == "raw"]
    for values, offset, color, label in (
        (original, -0.1, PALETTE[0], "Normalized prices"),
        (raw, 0.1, PALETTE[1], "Raw-price sensitivity"),
    ):
        x = np.asarray([row["mean_lift"] for row in values]) * 100
        low = np.asarray([row["family_bootstrap_ci"][0] for row in values]) * 100
        high = np.asarray([row["family_bootstrap_ci"][1] for row in values]) * 100
        ax.errorbar(
            x,
            np.arange(len(values)) + offset,
            xerr=np.vstack([x - low, high - x]),
            fmt="o",
            markersize=5,
            capsize=3,
            color=color,
            label=label,
        )
    ax.axvline(0, color="#777777", linestyle="--", linewidth=0.8)
    ax.set_yticks(range(4), ["Astra / original", "Sol / original", "Astra / clarified", "Sol / clarified"])
    ax.invert_yaxis()
    ax.set_xlabel("Top-quarter precision minus cohort rate (percentage points)")
    ax.grid(axis="x", alpha=0.2)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.16), ncol=2, fontsize=8, frameon=False)
    save_figure(fig, "screening_lift")


def budget_figure(result):
    fig, axes = plt.subplots(2, 2, figsize=(7.1, 5.4), sharex=True)
    policies = [
        ("random_direct", None, "Direct / random"),
        ("global_ranking", "astra", "Global / Astra"),
        ("streaming_top_quarter", "astra", "Streaming / Astra"),
        ("global_ranking", "sol", "Global / Sol"),
        ("streaming_top_quarter", "sol", "Streaming / Sol"),
    ]
    for column, window in enumerate(WINDOWS):
        for color, (policy, model, label) in zip(PALETTE, policies, strict=True):
            rows = sorted(
                [
                    row
                    for row in result["replay"]
                    if row["timing"] == "wall_sec"
                    and row["window"] == window
                    and row["policy"] == policy
                    and row["judge"] == model
                ],
                key=lambda row: row["budget_sec"],
            )
            x = [row["budget_sec"] for row in rows]
            axes[0, column].plot(
                x,
                [row["mean_achievements"] for row in rows],
                marker="o",
                markersize=3,
                linewidth=1.4,
                color=color,
                label=label,
            )
            axes[1, column].plot(
                x,
                [row["probability_any_achievement"] for row in rows],
                marker="o",
                markersize=3,
                linewidth=1.4,
                color=color,
            )
        axes[0, column].set_title(window[1:].replace("_", "-"))
        axes[1, column].set_xlabel("Ready-pool budget (seconds)")
        for row in range(2):
            axes[row, column].set_xscale("log")
            axes[row, column].set_xticks([30, 120, 600, 2400], ["30", "120", "600", "2400"])
            axes[row, column].grid(alpha=0.2)
            axes[row, column].set_ylim(bottom=-0.03)
        axes[1, column].set_ylim(-0.03, 1.05)
    axes[0, 0].set_ylabel("Expected qualifications")
    axes[1, 0].set_ylabel("Probability of at least one")
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="lower center", ncol=3, fontsize=8, frameon=False)
    fig.tight_layout(rect=(0, 0.09, 1, 1))
    save_figure(fig, "budget_replay")


def cost_figure(result):
    categories = result["model_costs"]
    scores = categories["judgments"]
    groups = [[row for row in scores if row["model_id"] == model] for model in ("astra", "sol")]
    primary = [row for row in result["cohorts"] if row["input"] == "primary"]
    values = [
        sum(row["wall_sec"] for row in categories["generation"]),
        *[sum(row["successful_wall_sec"] for row in group) for group in groups],
        *[row["wall_sec_total"] for row in primary],
    ]
    failed = [0, *[sum(row["wall_sec"] - row["successful_wall_sec"] for row in group) for group in groups], 0, 0]
    fig, ax = plt.subplots(figsize=(7.1, 3))
    y = np.arange(5)
    ax.barh(y, values, color=PALETTE[0], label="Completed work")
    ax.barh(y, failed, left=values, color=PALETTE[1], hatch="///", label="Failed scoring attempt")
    for index, (value, failure) in enumerate(zip(values, failed, strict=True)):
        ax.text(value + failure + 40, index, f"{value + failure:,.1f}", va="center", fontsize=8)
    ax.set_yticks(
        y,
        [
            "Generate 64 / both models",
            "Score 64 / Astra",
            "Score 64 / Sol",
            "Evaluate 64 / 2022-2023",
            "Evaluate 64 / 2024-2025",
        ],
    )
    ax.invert_yaxis()
    ax.set_xlabel("Observed elapsed time (seconds)")
    ax.set_xlim(0, 5600)
    ax.grid(axis="x", alpha=0.2)
    ax.legend(loc="lower right", frameon=False, fontsize=8)
    save_figure(fig, "cohort_cost")


def benchmark_figure(bench):
    cases = [Path(row["directory"]).name for row in bench["protocol"]["fixtures"]]
    methods = bench["protocol"]["methods"]
    fig, axes = plt.subplots(2, len(cases), figsize=(7.1, 5.1), sharey="row")
    for column, case in enumerate(cases):
        for row, key in enumerate(("first_including_setup_sec", "warm")):
            for index, method in enumerate(methods):
                values = [
                    item[key] for item in bench["measurements"] if item["case"] == case and item["method"] == method
                ]
                axes[row, column].scatter(
                    index + np.linspace(-0.07, 0.07, len(values)), values, s=18, color=PALETTE[index], alpha=0.75
                )
                axes[row, column].plot(
                    [index - 0.18, index + 0.18], [np.median(values)] * 2, color=PALETTE[index], linewidth=2
                )
            axes[row, column].set_yscale("log")
            axes[row, column].set_ylim((1, 200) if row == 0 else (0.07, 200))
            axes[row, column].set_xticks(range(4), ["JSHS", "BT", "V-N", "V-R"], rotation=35)
            axes[row, column].grid(axis="y", alpha=0.2)
        axes[0, column].set_title(case.replace("s", "").replace("_d", " securities / ") + " days", fontsize=9)
    axes[0, 0].set_ylabel("Setup + first evaluation (s)")
    axes[1, 0].set_ylabel("Repeated evaluation (s)")
    fig.tight_layout()
    save_figure(fig, "native_runtime")


def table(path, columns, rows, caption, label, alignment=None):
    alignment = alignment or "l" + "r" * (len(columns) - 1)
    content = [
        "\\begin{table}[tb]",
        "\\centering\\small",
        f"\\caption{{{caption}}}\\label{{{label}}}",
        f"\\begin{{tabular}}{{{alignment}}}",
        "\\toprule",
        " & ".join(columns) + r" \\",
        "\\midrule",
    ]
    content.extend(" & ".join(map(str, row)) + r" \\" for row in rows)
    content.extend(["\\bottomrule", "\\end{tabular}", "\\end{table}", ""])
    path.write_text("\n".join(content), encoding="utf-8")


def main():
    result_path = STUDY / "formal/analysis/results.json"
    result = read_json(result_path)
    bench = benchmark_summary()
    FIGURES.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 9,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "pdf.fonttype": 42,
        }
    )
    workflow_figure()
    screening_figure(result)
    budget_figure(result)
    cost_figure(result)
    benchmark_figure(bench)
    cohort_rows = [
        [
            row["input"].capitalize(),
            row["window"][1:].replace("_", "--"),
            row["achievements"],
            row["activity_achievements"],
            f"{row['positive_return']}/63",
            f"{row['wall_sec_quantiles'][2]:.2f}",
        ]
        for row in result["cohorts"]
    ]
    table(
        DOC / "table_cohort.tex",
        ["Prices", "Scenario", "Joint / 64", "Joint + $\\geq12$ cycles", "Positive", "Median s"],
        cohort_rows,
        "Original financial cohort. All 64 programs passed the authoring checks in each scenario. One no-signal program has no numeric return; positive-return counts therefore use 63 observed returns. Median time includes process and validity-check costs.",
        "tab:cohort",
        "llrrrr",
    )
    screen_rows = []
    for row in result["screening"]:
        low, high = row["family_bootstrap_ci"]
        screen_rows.append(
            [
                row["input"].capitalize(),
                row["judgment"].capitalize(),
                row["model"].capitalize(),
                f"{100 * row['mean_lift']:.1f}",
                f"[{100 * low:.1f}, {100 * high:.1f}]",
                f"{100 * row['activity_sensitivity']['mean_lift']:.1f}",
            ]
        )
    table(
        DOC / "table_screening.tex",
        ["Prices", "Context", "Judge", "$\\Delta$ (pp)", "95\\% family CI", "Active $\\Delta$"],
        screen_rows,
        "Screening enrichment averaged equally across the two scenarios. Only original Astra scores with normalized prices define the primary endpoint. Active enrichment adds the fixed 12-segment requirement; it is a descriptive sensitivity.",
        "tab:screening",
        "lllrrr",
    )
    benchmark_rows = []
    for fixture in bench["protocol"]["fixtures"]:
        case = Path(fixture["directory"]).name
        for method in bench["protocol"]["methods"]:
            values = [row for row in bench["measurements"] if row["case"] == case and row["method"] == method]
            name = {
                "jshs": "JSHS",
                "backtrader": "Backtrader",
                "vectorbt_numba": "VectorBT Numba",
                "vectorbt_rust": "VectorBT Rust",
            }[method]
            benchmark_rows.append(
                [
                    f"{fixture['stocks']} / {fixture['days']}",
                    name,
                    *[
                        f"{np.median([row[key] for row in values]):.3f}"
                        for key in ("first_including_setup_sec", "warm", "modified")
                    ],
                    f"{np.median([row['peak_rss_bytes'] for row in values]) / 2**20:.1f}",
                ]
            )
    table(
        DOC / "table_benchmark.tex",
        ["Stocks / days", "Implementation", "Setup + first", "Repeated", "Changed rule", "Peak MiB"],
        benchmark_rows,
        "Native accounting task, medians over three processes per cell. Times are seconds; memory is the sampled peak sum of process-tree RSS for the complete four-evaluation process. All account outputs match the independent oracle exactly. Changed rule means a source update for JSHS and a parameter update for native baselines.",
        "tab:benchmark",
        "llrrrr",
    )
    primary = result["screening"][0]
    definitions = {
        "StudyLift": f"{100 * primary['mean_lift']:.1f}",
        "StudyCILow": f"{100 * primary['family_bootstrap_ci'][0]:.1f}",
        "StudyCIHigh": f"{100 * primary['family_bootstrap_ci'][1]:.1f}",
        "StudyGenerationSeconds": f"{sum(row['wall_sec'] for row in result['model_costs']['generation']):,.1f}",
    }
    (DOC / "numbers.tex").write_text(
        "\n".join(f"\\newcommand{{\\{key}}}{{{value}}}" for key, value in definitions.items()) + "\n", encoding="utf-8"
    )
    report = {
        "analysis_sha256": sha256_file(result_path),
        "benchmark": bench,
        "generated_files_sha256": {
            str(path.relative_to(DOC)).replace("\\", "/"): sha256_file(path)
            for path in sorted(
                [*FIGURES.glob("*"), *DOC.glob("table_*.tex"), DOC / "numbers.tex"],
                key=lambda path: str(path).casefold(),
            )
        },
    }
    destination = STUDY / "formal/analysis/manuscript_assets.json"
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "figures": 5,
                "native_processes": len(bench["measurements"]),
                "native_evaluations": 4 * len(bench["measurements"]),
                "output": str(DOC),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
