from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyBboxPatch


CASE_LABELS = {
    "K1_INDEX_MEDIUM": "K1 index\n258k rows",
    "K2_INDEX_LARGE": "K2 index\n774k rows",
    "K3_SELECTION_KERNEL_MEDIUM": "K3 selection kernel\n258k rows",
    "K4_SELECTION_KERNEL_LARGE": "K4 selection kernel\n774k rows",
    "K5_QUOTE_LARGE": "K5 quote\n774k rows",
    "K6_SELECTION_END_TO_END_MEDIUM": "K6 selection end-to-end\n258k rows",
    "K7_SELECTION_END_TO_END_LARGE": "K7 selection end-to-end\n774k rows",
}

CASE_COLORS = {
    "K1_INDEX_MEDIUM": "#147D64",
    "K2_INDEX_LARGE": "#147D64",
    "K3_SELECTION_KERNEL_MEDIUM": "#276FBF",
    "K4_SELECTION_KERNEL_LARGE": "#276FBF",
    "K5_QUOTE_LARGE": "#D97706",
    "K6_SELECTION_END_TO_END_MEDIUM": "#7C3AED",
    "K7_SELECTION_END_TO_END_LARGE": "#7C3AED",
}

SEARCH_CLASS_COLORS = {
    "Invalid": "#B91C1C",
    "Unmet": "#64748B",
    "Passed": "#147D64",
}


def _load_valid_report(path: Path) -> dict[str, object]:
    report = json.loads(path.read_text(encoding="utf-8"))
    if not report.get("valid"):
        raise ValueError(f"performance report is not valid: {path}")
    if report.get("mode") != "formal":
        raise ValueError(f"performance report is not formal: {path}")
    return report


def _load_valid_scaling_report(path: Path) -> dict[str, object]:
    report = json.loads(path.read_text(encoding="utf-8"))
    if not report.get("valid"):
        raise ValueError(f"scaling report is not valid: {path}")
    if int(report.get("completed_run_count", 0)) != int(report.get("expected_run_count", -1)):
        raise ValueError(f"scaling report is incomplete: {path}")
    return report


def _save_figure(figure: plt.Figure, output_dir: Path, stem: str) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_dir / f"{stem}.png", dpi=300, bbox_inches="tight")
    figure.savefig(output_dir / f"{stem}.pdf", bbox_inches="tight")
    plt.close(figure)


def render_architecture(output_dir: Path) -> None:
    figure, axis = plt.subplots(figsize=(13.4, 5.1))
    axis.set_xlim(0.0, 13.4)
    axis.set_ylim(0.0, 5.1)
    axis.axis("off")

    boxes = [
        (0.25, 3.15, 1.80, 1.00, "User-defined\nhistorical target", "#334155"),
        (2.45, 3.15, 1.85, 1.00, "Codex\nstrategy author", "#7C3AED"),
        (4.70, 3.15, 1.90, 1.00, "One mutable\npure-rule module", "#276FBF"),
        (7.00, 3.15, 1.95, 1.00, "Canonical CLI\nand contracts", "#B45309"),
        (9.35, 3.15, 1.90, 1.00, "Panel-native\nbacktest engine", "#147D64"),
        (11.65, 3.15, 1.50, 1.00, "Structured\nevidence", "#475569"),
    ]
    for x, y, width, height, label, color in boxes:
        patch = FancyBboxPatch(
            (x, y),
            width,
            height,
            boxstyle="round,pad=0.03,rounding_size=0.06",
            facecolor=color,
            edgecolor="none",
        )
        axis.add_patch(patch)
        axis.text(
            x + width / 2.0,
            y + height / 2.0,
            label,
            color="white",
            fontsize=9.4,
            ha="center",
            va="center",
            linespacing=1.25,
        )

    for left, right in zip(boxes[:-1], boxes[1:]):
        axis.annotate(
            "",
            xy=(right[0] - 0.08, right[1] + right[3] / 2.0),
            xytext=(left[0] + left[2] + 0.08, left[1] + left[3] / 2.0),
            arrowprops={"arrowstyle": "-|>", "color": "#475569", "lw": 1.6},
        )

    lower_boxes = [
        (0.25, 0.72, 1.80, 1.02, "dates / universe\nreturn / drawdown\nwin-rate thresholds"),
        (2.45, 0.72, 1.85, 1.02, "inspect source\nedit rules\nrun tools"),
        (4.70, 0.72, 1.90, 1.02, "features / entries\nexits / ranking\nno fitted model"),
        (7.00, 0.72, 1.95, 1.02, "causality / keys\nownership / costs\ntradability"),
        (9.35, 0.72, 1.90, 1.02, "PricePanel\nSelectionBatch\nQuoteStore / NAV"),
        (11.65, 0.72, 1.50, 1.02, "Invalid\nUnmet\nPassed"),
    ]
    for x, y, width, height, label in lower_boxes:
        patch = FancyBboxPatch(
            (x, y),
            width,
            height,
            boxstyle="round,pad=0.03,rounding_size=0.05",
            facecolor="#F8FAFC",
            edgecolor="#CBD5E1",
            linewidth=1.0,
        )
        axis.add_patch(patch)
        axis.text(
            x + width / 2.0,
            y + height / 2.0,
            label,
            color="#1E293B",
            fontsize=8.5,
            ha="center",
            va="center",
            linespacing=1.25,
        )
        axis.annotate(
            "",
            xy=(x + width / 2.0, y + height + 0.04),
            xytext=(x + width / 2.0, 3.11),
            arrowprops={"arrowstyle": "-", "color": "#94A3B8", "lw": 1.0},
        )

    axis.annotate(
        "",
        xy=(3.35, 3.05),
        xytext=(12.40, 2.55),
        arrowprops={
            "arrowstyle": "-|>",
            "color": "#7C3AED",
            "lw": 1.8,
            "connectionstyle": "arc3,rad=-0.22",
        },
    )
    axis.text(
        7.85,
        2.20,
        "Read evidence, revise the same rule source, rerun; stop at the first Passed result",
        color="#6D28D9",
        fontsize=9.0,
        ha="center",
        va="center",
        bbox={"facecolor": "white", "edgecolor": "none", "pad": 2.5},
    )
    _save_figure(figure, output_dir, "figure_1_architecture")


def render_search_trace(trace_path: Path, output_dir: Path) -> None:
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    records = trace.get("records")
    if not isinstance(records, list) or not records:
        raise ValueError("search trace has no records")
    iterations = np.asarray([int(item["iteration"]) for item in records], dtype=np.float64)
    cum_return = np.asarray(
        [float(item["summary"]["metrics"]["cum_return"]) * 100.0 for item in records],
        dtype=np.float64,
    )
    drawdown = np.asarray(
        [float(item["summary"]["metrics"]["max_drawdown"]) * 100.0 for item in records],
        dtype=np.float64,
    )
    win_rate = np.asarray(
        [float(item["summary"]["metrics"]["actual_segment_win_rate"]) * 100.0 for item in records],
        dtype=np.float64,
    )
    classifications = [str(item["classification"]) for item in records]

    figure, axes = plt.subplots(3, 1, figsize=(9.2, 7.3), sharex=True)
    series = (
        (axes[0], cum_return, "Cumulative return (%)", "#276FBF", 500.0, "target > 500"),
        (axes[1], drawdown, "Maximum drawdown (%)", "#B45309", 30.0, "target < 30"),
        (axes[2], win_rate, "Completed-trade win rate (%)", "#147D64", 55.0, "target > 55"),
    )
    for axis, values, ylabel, color, threshold, threshold_label in series:
        axis.plot(iterations, values, marker="o", markersize=4.5, linewidth=1.8, color=color)
        axis.axhline(threshold, color="#94A3B8", linestyle="--", linewidth=1.0)
        axis.text(
            iterations[-1] - 0.40,
            threshold,
            threshold_label,
            va="center",
            ha="right",
            fontsize=8.2,
            color="#64748B",
            bbox={"facecolor": "white", "edgecolor": "none", "pad": 1.2},
        )
        for x, y, status in zip(iterations, values, classifications):
            axis.scatter([x], [y], s=42, color=SEARCH_CLASS_COLORS.get(status, "#64748B"),
                         edgecolor="white", linewidth=0.6, zorder=3)
        axis.set_ylabel(ylabel, fontsize=9.4)
        axis.grid(axis="y", color="#E2E8F0", linewidth=0.8)
        axis.tick_params(axis="both", labelsize=8.5)
    axes[-1].set_xlabel("Codex strategy iteration", fontsize=9.4)
    axes[-1].set_xticks(iterations)
    axes[-1].set_xlim(0.5, iterations[-1] + 1.8)
    axes[-1].tick_params(axis="x", rotation=0)
    handles = [
        plt.Line2D([0], [0], marker="o", color="w", markerfacecolor=color,
                   markeredgecolor="white", markersize=7, label=label)
        for label, color in SEARCH_CLASS_COLORS.items()
    ]
    axes[0].legend(handles=handles, frameon=False, loc="upper left", ncol=3, fontsize=8.5)
    figure.suptitle(
        "Open-ended Codex rule-strategy search under one frozen historical contract",
        fontsize=13.5,
        color="#0F172A",
        y=0.995,
    )
    figure.text(
        0.5,
        0.005,
        "The first valid Passed run ends source modification; no iteration or search-time budget was imposed.",
        ha="center",
        fontsize=8.8,
        color="#475569",
    )
    figure.tight_layout(rect=(0.0, 0.025, 1.0, 0.965))
    _save_figure(figure, output_dir, "figure_2_search_trace")


def render_scaling(report: dict[str, object], output_dir: Path) -> None:
    summaries = report.get("window_summaries")
    rows = report.get("row_counts")
    if not isinstance(summaries, dict) or not isinstance(rows, dict):
        raise ValueError("scaling report has no window summaries")
    order = ["W1_2025", "W2_2024_2025", "W3_2023_2025", "W5_2021_2025"]
    labels = ["2025", "2024-25", "2023-25", "2021-25"]
    x = np.arange(len(order), dtype=np.float64)
    target_rows = np.asarray([float(rows[item]["target_quote_rows"]) / 1e6 for item in order])
    context_rows = np.asarray([float(rows[item]["context_quote_rows"]) / 1e6 for item in order])
    wall = np.asarray([float(summaries[item]["wall_sec"]["median"]) for item in order])
    rss = np.asarray([float(summaries[item]["process_tree_peak_rss_bytes"]["median"]) / (1024 ** 3) for item in order])
    throughput = np.asarray([float(summaries[item]["target_quote_rows_per_wall_sec"]["median"]) / 1000.0 for item in order])
    figure, axes = plt.subplots(1, 3, figsize=(12.2, 4.5))
    axes[0].bar(x - 0.18, target_rows, width=0.36, color="#276FBF", label="Target rows")
    axes[0].bar(x + 0.18, context_rows, width=0.36, color="#CBD5E1", label="Context rows")
    axes[0].set_ylabel("Quote rows (million)", fontsize=9.4)
    axes[0].set_title("Input scale", fontsize=11.5)
    axes[0].legend(frameon=False, fontsize=8.2)
    axes[1].plot(x, wall, marker="o", color="#B45309", linewidth=2.0)
    axes[1].set_ylabel("Median end-to-end wall time (s)", fontsize=9.4)
    axes[1].set_title("Command latency", fontsize=11.5)
    axes[2].plot(x, rss, marker="o", color="#7C3AED", linewidth=2.0, label="Peak RSS")
    axes[2].set_ylabel("Median process-tree RSS (GiB)", fontsize=9.4)
    axes[2].set_title("Memory and throughput", fontsize=11.5)
    twin = axes[2].twinx()
    twin.plot(x, throughput, marker="s", color="#147D64", linewidth=1.6, label="Rows/s")
    twin.set_ylabel("Target rows per second (thousand)", fontsize=8.8, color="#147D64")
    twin.tick_params(axis="y", labelcolor="#147D64", labelsize=8.2)
    for axis in axes:
        axis.set_xticks(x, labels)
        axis.grid(axis="y", color="#E2E8F0", linewidth=0.8)
        axis.tick_params(axis="both", labelsize=8.5)
    figure.suptitle(
        "Descriptive scaling of the real JSHS backtest command (three isolated runs per window)",
        fontsize=13.5,
        color="#0F172A",
        y=1.02,
    )
    figure.text(
        0.5,
        -0.02,
        "Same frozen rule strategy, universe, costs, six-slot contract, and 250-trading-day context offset; returns are not compared.",
        ha="center",
        fontsize=8.8,
        color="#475569",
    )
    figure.tight_layout()
    _save_figure(figure, output_dir, "figure_3_real_workflow_scaling")


def render_performance(report: dict[str, object], output_dir: Path, *, stem: str = "figure_4_performance_ratios") -> None:
    summary = report.get("summary")
    if not isinstance(summary, dict):
        raise ValueError("performance report has no summary")

    case_ids = list(CASE_LABELS)
    metrics = [
        ("wall_sec", "Wall time"),
        ("process_cpu_sec", "Process CPU time"),
        ("peak_rss_bytes", "Peak RSS"),
    ]
    figure, axes = plt.subplots(1, 3, figsize=(12.2, 5.1), sharey=True)
    positions = np.arange(len(case_ids), dtype=np.float64)

    for axis, (metric, title) in zip(axes, metrics):
        for position, case_id in zip(positions, case_ids):
            case_summary = summary.get(case_id)
            if not isinstance(case_summary, dict):
                raise ValueError(f"missing performance case summary: {case_id}")
            stats = case_summary.get(metric)
            if not isinstance(stats, dict):
                raise ValueError(f"missing metric summary: {case_id}/{metric}")
            estimate = float(stats["geometric_mean"])
            lower = float(stats["ci_lower"])
            upper = float(stats["ci_upper"])
            axis.errorbar(
                estimate,
                position,
                xerr=np.array([[estimate - lower], [upper - estimate]]),
                fmt="o",
                color=CASE_COLORS[case_id],
                ecolor=CASE_COLORS[case_id],
                elinewidth=1.8,
                capsize=3.5,
                markersize=6.2,
            )
        axis.axvline(1.0, color="#64748B", linestyle="--", linewidth=1.2)
        axis.set_xscale("log")
        if metric == "peak_rss_bytes":
            ticks = (0.70, 0.85, 1.00, 1.20, 1.50)
            axis.set_xlim(0.68, 1.55)
        else:
            ticks = (0.25, 0.50, 1.00, 1.50)
            axis.set_xlim(0.20, 1.80)
        axis.set_xticks(ticks, [f"{item:g}" for item in ticks])
        axis.minorticks_off()
        axis.set_title(title, fontsize=11.5, color="#0F172A")
        axis.set_xlabel("Panel-native / reference", fontsize=9.5)
        axis.grid(axis="x", color="#E2E8F0", linewidth=0.8)
        axis.tick_params(axis="both", labelsize=8.8)

    axes[0].set_yticks(positions, [CASE_LABELS[item] for item in case_ids])
    axes[0].invert_yaxis()
    figure.suptitle(
        "Paired kernel ratios with 95% bootstrap intervals (20 pairs per case)",
        fontsize=14,
        color="#0F172A",
        y=1.02,
    )
    figure.text(
        0.5,
        -0.015,
        "Values below 1 favor panel-native. Exact canonical-output parity is required for inclusion.",
        ha="center",
        fontsize=9.2,
        color="#475569",
    )
    figure.tight_layout()
    _save_figure(figure, output_dir, stem)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--performance-report", type=Path, required=True)
    parser.add_argument("--search-trace", type=Path, required=True)
    parser.add_argument("--scaling-report", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    report = _load_valid_report(args.performance_report.resolve())
    scaling_report = _load_valid_scaling_report(args.scaling_report.resolve())
    output_dir = args.output_dir.resolve()
    render_architecture(output_dir)
    render_search_trace(args.search_trace.resolve(), output_dir)
    render_scaling(scaling_report, output_dir)
    render_performance(report, output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
