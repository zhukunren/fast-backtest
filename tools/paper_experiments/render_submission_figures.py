from __future__ import annotations

import argparse
import json
from datetime import datetime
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


def _load_valid_prospective_report(path: Path) -> dict[str, object]:
    report = json.loads(path.read_text(encoding="utf-8"))
    aggregate = report.get("aggregate")
    design = report.get("design")
    if not report.get("valid") or not isinstance(aggregate, dict):
        raise ValueError(f"prospective report is not valid: {path}")
    if (
        int(aggregate.get("task_count", 0)) != 6
        or int(aggregate.get("development_pass_count", 0)) != 6
        or int(aggregate.get("sealed_task_count", 0)) != 6
    ):
        raise ValueError(f"prospective report is incomplete: {path}")
    if not isinstance(design, dict) or design.get("maximum_candidates_per_task") is not None:
        raise ValueError(f"prospective report is not open-ended: {path}")
    return report


def _save_figure(figure: plt.Figure, output_dir: Path, stem: str) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_dir / f"{stem}.png", dpi=300, bbox_inches="tight")
    figure.savefig(output_dir / f"{stem}.pdf", bbox_inches="tight")
    plt.close(figure)


def render_architecture(output_dir: Path) -> None:
    figure, axis = plt.subplots(figsize=(12.8, 6.0))
    axis.set_xlim(0.0, 12.8)
    axis.set_ylim(0.0, 6.0)
    axis.axis("off")

    boxes = [
        (0.25, 4.35, 1.70, 0.95, "User\nobjective", "#334155"),
        (2.35, 4.35, 1.85, 0.95, "Codex\nagent", "#6D3EB4"),
        (4.60, 4.35, 2.00, 0.95, "JSHS authoring\ntools", "#276FBF"),
        (7.00, 4.35, 2.15, 0.95, "Deterministic domain\nevaluator", "#B45309"),
        (9.55, 4.35, 1.85, 0.95, "Evidence\nstore", "#147D64"),
        (11.75, 4.35, 0.80, 0.95, "State", "#475569"),
    ]
    for x, y, width, height, label, color in boxes:
        patch = FancyBboxPatch(
            (x, y),
            width,
            height,
            boxstyle="round,pad=0.03,rounding_size=0.05",
            facecolor=color,
            edgecolor="none",
        )
        axis.add_patch(patch)
        axis.text(
            x + width / 2.0,
            y + height / 2.0,
            label,
            color="white",
            fontsize=9.0,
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

    support_boxes = [
        (0.25, 2.45, 1.70, 0.95, "dates, universe,\ncosts, strict targets"),
        (2.35, 2.45, 1.85, 0.95, "inspect, edit, invoke,\ninterpret feedback"),
        (4.60, 2.45, 2.00, 0.95, "capabilities, scaffold,\ncheck, backtest"),
        (7.00, 2.45, 2.15, 0.95, "causality, execution,\nselection, portfolio"),
        (9.55, 2.45, 1.85, 0.95, "source, summary,\nstages, metrics"),
    ]
    for x, y, width, height, label in support_boxes:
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
            fontsize=8.3,
            ha="center",
            va="center",
            linespacing=1.25,
        )
        axis.annotate(
            "",
            xy=(x + width / 2.0, y + height + 0.04),
            xytext=(x + width / 2.0, 4.31),
            arrowprops={"arrowstyle": "-", "color": "#94A3B8", "lw": 1.0},
        )

    state_boxes = [
        (8.80, 0.52, 1.05, 0.70, "Invalid", "#B91C1C"),
        (10.00, 0.52, 1.05, 0.70, "Unmet", "#B45309"),
        (11.20, 0.52, 1.05, 0.70, "Passed", "#147D64"),
    ]
    for x, y, width, height, label, color in state_boxes:
        patch = FancyBboxPatch(
            (x, y), width, height,
            boxstyle="round,pad=0.03,rounding_size=0.05",
            facecolor=color, edgecolor="none",
        )
        axis.add_patch(patch)
        axis.text(x + width / 2, y + height / 2, label, color="white",
                  fontsize=8.8, fontweight="bold", ha="center", va="center")
        axis.annotate(
            "", xy=(x + width / 2, y + height + 0.02), xytext=(12.15, 4.30),
            arrowprops={"arrowstyle": "-|>", "color": color, "lw": 1.25,
                        "connectionstyle": "arc3,rad=0.12"},
        )

    # Separate the return paths and labels at the final manuscript width.
    feedback_paths = (
        (9.32, "repair", "#B91C1C", -0.20, 5.20, 0.12),
        (10.52, "revise", "#B45309", -0.36, 7.15, 0.28),
    )
    for x, label, color, curve_radius, label_x, label_y in feedback_paths:
        axis.annotate(
            "", xy=(3.25, 4.28), xytext=(x, 0.46),
            arrowprops={"arrowstyle": "-|>", "color": color, "lw": 1.5,
                        "connectionstyle": f"arc3,rad={curve_radius}"},
        )
        axis.text(label_x, label_y, label,
                  color=color, fontsize=8.5, fontweight="bold", ha="center")
    axis.annotate(
        "", xy=(12.35, 0.14), xytext=(11.72, 0.49),
        arrowprops={"arrowstyle": "-|>", "color": "#147D64", "lw": 1.5},
    )
    axis.text(12.38, 0.11, "stop + return evidence", color="#147D64",
              fontsize=8.3, ha="right", va="top")
    axis.set_title(
        "Control boundary for goal-driven rule-strategy production",
        fontsize=13.5, color="#0F172A", pad=4,
    )
    _save_figure(figure, output_dir, "figure_1_workflow")


def render_agent_sequence(output_dir: Path) -> None:
    figure, axis = plt.subplots(figsize=(12.2, 6.7))
    axis.set_xlim(0.0, 12.2)
    axis.set_ylim(0.0, 6.7)
    axis.axis("off")
    axis.set_title(
        "User-Codex-JSHS sequence and first-passage stopping",
        fontsize=13.5,
        color="#0F172A",
        pad=6,
    )
    actors = (
        (1.15, "User", "#334155"),
        (4.05, "Codex agent", "#6D3EB4"),
        (7.20, "JSHS tools", "#276FBF"),
        (10.40, "Domain evaluator", "#B45309"),
    )
    for x, label, color in actors:
        axis.add_patch(
            FancyBboxPatch(
                (x - 0.85, 5.72),
                1.70,
                0.62,
                boxstyle="round,pad=0.02,rounding_size=0.04",
                facecolor=color,
                edgecolor="none",
            )
        )
        axis.text(x, 6.03, label, color="white", fontsize=9.2,
                  fontweight="bold", ha="center", va="center")
        axis.plot([x, x], [0.56, 5.70], color="#CBD5E1", linewidth=1.1,
                  linestyle="--")

    messages = (
        (5.30, 1.15, 4.05, "objective + constraints", "#334155"),
        (4.72, 4.05, 7.20, "inspect / scaffold / edit one module", "#6D3EB4"),
        (4.15, 7.20, 10.40, "backtest current source", "#276FBF"),
        (3.58, 10.40, 7.20, "artifacts + objective checks", "#B45309"),
        (3.01, 7.20, 4.05, "Invalid / Unmet / Passed", "#147D64"),
    )
    for y, left, right, label, color in messages:
        axis.annotate(
            "",
            xy=(right, y),
            xytext=(left, y),
            arrowprops={"arrowstyle": "-|>", "color": color, "lw": 1.6},
        )
        axis.text((left + right) / 2, y + 0.11, label, color=color,
                  fontsize=8.7, ha="center", va="bottom")

    axis.add_patch(
        FancyBboxPatch(
            (3.15, 1.46),
            5.05,
            1.05,
            boxstyle="round,pad=0.03,rounding_size=0.05",
            facecolor="#F8FAFC",
            edgecolor="#94A3B8",
            linewidth=1.0,
        )
    )
    axis.text(5.675, 2.24, "loop while state is Invalid or Unmet",
              fontsize=9.0, color="#475569", ha="center", va="center")
    axis.annotate(
        "",
        xy=(4.05, 2.92),
        xytext=(7.20, 1.66),
        arrowprops={
            "arrowstyle": "-|>",
            "color": "#64748B",
            "lw": 1.5,
            "connectionstyle": "arc3,rad=-0.25",
        },
    )
    axis.text(5.68, 1.83, "repair implementation or revise rule hypothesis",
              fontsize=8.6, color="#475569", ha="center")
    axis.annotate(
        "",
        xy=(1.15, 0.82),
        xytext=(4.05, 0.82),
        arrowprops={"arrowstyle": "-|>", "color": "#147D64", "lw": 1.7},
    )
    axis.text(2.60, 0.94, "first Passed source + preserved evidence",
              fontsize=8.8, color="#147D64", ha="center", va="bottom")
    axis.text(
        8.35,
        0.56,
        "The user may clarify, continue, cancel, or review; JSHS never counts infrastructure failure as a candidate result.",
        fontsize=8.3,
        color="#475569",
        ha="center",
    )
    _save_figure(figure, output_dir, "figure_2_agent_sequence")


def render_state_protocol(output_dir: Path) -> None:
    figure, axis = plt.subplots(figsize=(11.8, 5.3))
    axis.set_xlim(0, 11.8)
    axis.set_ylim(0, 5.3)
    axis.axis("off")
    axis.set_title("Three-state evaluator protocol and prescribed next action",
                   fontsize=13.5, color="#0F172A", pad=6)
    headers = ("State", "Meaning", "Evidence returned", "Next action")
    xs = (0.25, 1.70, 4.35, 8.20)
    widths = (1.20, 2.40, 3.60, 3.35)
    for x, width, header in zip(xs, widths, headers):
        axis.add_patch(FancyBboxPatch((x, 4.20), width, 0.62,
                       boxstyle="round,pad=0.02,rounding_size=0.04",
                       facecolor="#334155", edgecolor="none"))
        axis.text(x + width / 2, 4.51, header, color="white", fontsize=9.2,
                  fontweight="bold", ha="center", va="center")
    rows = [
        (3.02, "Invalid", "Run cannot support\nfinancial interpretation",
         "failed stage, diagnostics,\ncontract or parser reason",
         "repair implementation;\ndo not optimize metrics", "#B91C1C"),
        (1.84, "Unmet", "Valid backtest; at least\none strict target failed",
         "metrics plus per-objective\npass/fail checks",
         "revise hypothesis or rules;\nrerun same contract", "#B45309"),
        (0.66, "Passed", "Valid backtest; every\nstrict target passed",
         "metrics, identities, stages,\nand complete evidence",
         "stop source modification;\npreserve first passage", "#147D64"),
    ]
    for y, state, meaning, evidence, action, color in rows:
        values = (state, meaning, evidence, action)
        for index, (x, width, value) in enumerate(zip(xs, widths, values)):
            fill = color if index == 0 else "#F8FAFC"
            edge = color if index == 0 else "#CBD5E1"
            axis.add_patch(FancyBboxPatch((x, y), width, 0.92,
                           boxstyle="round,pad=0.02,rounding_size=0.04",
                           facecolor=fill, edgecolor=edge, linewidth=1.0))
            axis.text(x + width / 2, y + 0.46, value,
                      color="white" if index == 0 else "#1E293B",
                      fontsize=8.8, fontweight="bold" if index == 0 else "normal",
                      ha="center", va="center", linespacing=1.25)
    figure.text(0.5, 0.015,
                "The state is produced by JSHS; Codex remains an external candidate-generation tool.",
                ha="center", fontsize=8.8, color="#475569")
    _save_figure(figure, output_dir, "figure_s3_state_protocol")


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
        "One observed Codex-operated search trace under a frozen historical contract",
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
    _save_figure(figure, output_dir, "figure_3_search_trace")


def render_workflow_timing(
    audit_report: dict[str, object],
    output_dir: Path,
    *,
    stem: str = "figure_s4_workflow_timing",
) -> None:
    if not bool(audit_report.get("valid")):
        raise ValueError("workflow trace audit is not valid")
    workflow = audit_report.get("workflow_observations")
    session = audit_report.get("session_audit")
    if not isinstance(workflow, dict) or not isinstance(session, dict):
        raise ValueError("workflow trace audit is incomplete")
    iterations = workflow.get("iteration_records")
    if not isinstance(iterations, list) or not iterations:
        raise ValueError("workflow trace audit has no iterations")

    first = datetime.fromisoformat(str(iterations[0]["started_at"]))
    elapsed_hours = np.asarray(
        [
            (datetime.fromisoformat(str(item["started_at"])) - first).total_seconds()
            / 3600.0
            for item in iterations
        ],
        dtype=np.float64,
    )
    candidate_numbers = np.asarray(
        [int(item["iteration"]) for item in iterations], dtype=np.float64
    )
    wall_seconds = np.asarray(
        [float(item["backtest_wall_sec"]) for item in iterations], dtype=np.float64
    )
    states = [str(item["state"]) for item in iterations]
    colors = [SEARCH_CLASS_COLORS.get(state, "#64748B") for state in states]

    figure, axes = plt.subplots(
        2,
        1,
        figsize=(10.6, 7.0),
        gridspec_kw={"height_ratios": [1.35, 1.0]},
    )
    timeline, runtime = axes
    timeline.plot(elapsed_hours, candidate_numbers, color="#94A3B8", linewidth=1.4)
    timeline.scatter(
        elapsed_hours,
        candidate_numbers,
        c=colors,
        s=45,
        edgecolor="white",
        linewidth=0.7,
        zorder=3,
    )
    for index in (0, 4, 10, 15, 21):
        timeline.annotate(
            f"C{int(candidate_numbers[index])}",
            (elapsed_hours[index], candidate_numbers[index]),
            xytext=(4, 4),
            textcoords="offset points",
            fontsize=8.0,
            color="#334155",
        )

    raw_events = session.get("candidate_window_events", [])
    if isinstance(raw_events, list):
        labels_used: set[str] = set()
        for event in raw_events:
            if not isinstance(event, dict):
                continue
            category = str(event.get("category"))
            if category not in {"substantive", "continuation"}:
                continue
            event_time = datetime.fromisoformat(str(event["timestamp"]))
            event_hour = (event_time - first).total_seconds() / 3600.0
            label = "user clarification" if category == "substantive" else "continue"
            color = "#B45309" if category == "substantive" else "#276FBF"
            timeline.axvline(
                event_hour,
                color=color,
                linestyle="--",
                linewidth=1.0,
                label=label if label not in labels_used else None,
            )
            labels_used.add(label)
    timeline.set_ylabel("Candidate number", fontsize=9.4)
    timeline.set_xlabel("Hours after first candidate start", fontsize=9.4)
    timeline.set_yticks((1, 5, 10, 15, 20, 22))
    timeline.grid(color="#E2E8F0", linewidth=0.8)
    timeline.tick_params(axis="both", labelsize=8.5)
    if timeline.get_legend_handles_labels()[0]:
        timeline.legend(frameon=False, loc="upper left", fontsize=8.2, ncol=2)

    runtime.bar(candidate_numbers, wall_seconds, color=colors, width=0.72)
    median_wall = float(workflow["recorded_backtest_wall_median_sec"])
    runtime.axhline(
        median_wall,
        color="#64748B",
        linestyle="--",
        linewidth=1.0,
        label=f"median {median_wall:.2f} s",
    )
    runtime.set_xlabel("Candidate number", fontsize=9.4)
    runtime.set_ylabel("Recorded backtest wall time (s)", fontsize=9.4)
    runtime.set_xticks(candidate_numbers)
    runtime.grid(axis="y", color="#E2E8F0", linewidth=0.8)
    runtime.tick_params(axis="both", labelsize=8.2)
    runtime.legend(frameon=False, loc="upper left", fontsize=8.2)

    calendar_hours = float(workflow["candidate_window_calendar_sec"]) / 3600.0
    backtest_minutes = float(workflow["recorded_backtest_wall_total_sec"]) / 60.0
    share = float(workflow["recorded_backtest_share_of_calendar_span"]) * 100.0
    figure.suptitle(
        "Observed workflow timing for the 22-candidate first-passage case",
        fontsize=13.5,
        color="#0F172A",
        y=0.995,
    )
    figure.text(
        0.5,
        0.008,
        f"Candidate window {calendar_hours:.2f} h; recorded backtests {backtest_minutes:.2f} min ({share:.2f}% of span). "
        "Gaps combine reasoning, editing, inspection, waiting, and idle time.",
        ha="center",
        fontsize=8.5,
        color="#475569",
    )
    figure.tight_layout(rect=(0.0, 0.04, 1.0, 0.96))
    _save_figure(figure, output_dir, stem)


def render_prospective_campaign(
    report: dict[str, object], output_dir: Path
) -> None:
    task_rows = report.get("task_results")
    sealed_rows = report.get("sealed_results")
    if not isinstance(task_rows, list) or not isinstance(sealed_rows, list):
        raise ValueError("prospective report has no task or sealed rows")
    sealed_by_task = {
        str(item["task_id"]): item
        for item in sealed_rows
        if isinstance(item, dict) and "task_id" in item
    }
    labels = {
        "momentum_persistence": "Momentum",
        "short_reversal": "Reversal",
        "low_volatility_trend": "Low-vol trend",
        "volume_breakout": "Volume breakout",
        "moving_average_pullback": "MA pullback",
        "volatility_adjusted_momentum": "Vol-adj momentum",
    }
    task_ids = [str(item["task_id"]) for item in task_rows]
    if set(task_ids) != set(labels) or set(sealed_by_task) != set(labels):
        raise ValueError("prospective report task identities are incomplete")
    display = [labels[task_id] for task_id in task_ids]
    candidates = np.asarray(
        [int(item["first_passage_candidate"]) for item in task_rows], dtype=float
    )
    development = [item["latest_development_metrics"] for item in task_rows]
    sealed = [sealed_by_task[task_id]["summary"]["metrics"] for task_id in task_ids]

    def metric(rows: list[object], name: str) -> np.ndarray:
        return np.asarray(
            [float(item[name]) * 100.0 for item in rows if isinstance(item, dict)],
            dtype=float,
        )

    dev_return = metric(development, "cum_return")
    seal_return = metric(sealed, "cum_return")
    dev_drawdown = metric(development, "max_drawdown")
    seal_drawdown = metric(sealed, "max_drawdown")
    dev_win = metric(development, "actual_segment_win_rate")
    seal_win = metric(sealed, "actual_segment_win_rate")
    if any(values.size != 6 for values in (
        dev_return,
        seal_return,
        dev_drawdown,
        seal_drawdown,
        dev_win,
        seal_win,
    )):
        raise ValueError("prospective report metrics are incomplete")

    figure, axes = plt.subplots(2, 2, figsize=(12.2, 7.4))
    first_pass, returns, drawdowns, win_rates = axes.flat
    y = np.arange(len(display), dtype=float)
    first_pass.barh(y, candidates, color="#276FBF", height=0.62)
    first_pass.axvline(4.0, color="#64748B", linestyle="--", linewidth=1.0)
    for index, value in enumerate(candidates):
        first_pass.text(value + 0.12, index, f"{int(value)}", va="center", fontsize=8.8)
    first_pass.set_yticks(y, display)
    first_pass.invert_yaxis()
    first_pass.set_xlabel("Candidate at first Passed", fontsize=9.2)
    first_pass.set_title("A  Open-ended first passage", loc="left", fontsize=11.0)
    first_pass.text(4.08, -0.42, "median 4", fontsize=8.0, color="#64748B")

    x = np.arange(len(display), dtype=float)
    width = 0.36

    def paired_bars(
        axis: plt.Axes,
        dev: np.ndarray,
        seal: np.ndarray,
        *,
        threshold: float,
        title: str,
        ylabel: str,
        higher_is_better: bool,
    ) -> None:
        axis.bar(x - width / 2, dev, width, color="#147D64", label="Development")
        axis.bar(x + width / 2, seal, width, color="#D97706", label="Sealed")
        axis.axhline(threshold, color="#64748B", linestyle="--", linewidth=1.0)
        direction = ">" if higher_is_better else "<"
        axis.text(
            5.45,
            threshold,
            f"target {direction} {threshold:g}",
            ha="right",
            va="bottom",
            fontsize=7.7,
            color="#64748B",
            bbox={"facecolor": "white", "edgecolor": "none", "pad": 1.0},
        )
        axis.set_xticks(x, display, rotation=24, ha="right")
        axis.set_ylabel(ylabel, fontsize=9.2)
        axis.set_title(title, loc="left", fontsize=11.0)
        axis.axhline(0.0, color="#CBD5E1", linewidth=0.8)
        axis.grid(axis="y", color="#E2E8F0", linewidth=0.8)
        axis.tick_params(axis="both", labelsize=8.0)

    paired_bars(
        returns,
        dev_return,
        seal_return,
        threshold=20.0,
        title="B  Cumulative return",
        ylabel="Return (%)",
        higher_is_better=True,
    )
    paired_bars(
        drawdowns,
        dev_drawdown,
        seal_drawdown,
        threshold=35.0,
        title="C  Maximum drawdown",
        ylabel="Drawdown (%)",
        higher_is_better=False,
    )
    paired_bars(
        win_rates,
        dev_win,
        seal_win,
        threshold=50.0,
        title="D  Completed-trade win rate",
        ylabel="Win rate (%)",
        higher_is_better=True,
    )
    returns.legend(frameon=False, loc="lower left", fontsize=8.2, ncol=2)
    for axis in axes.flat:
        for spine in ("top", "right"):
            axis.spines[spine].set_visible(False)
    figure.suptitle(
        "Six related strategy-production tasks: development first passage and sealed outcomes",
        fontsize=13.5,
        color="#0F172A",
        y=0.995,
    )
    figure.text(
        0.5,
        0.006,
        "Development: 2021-2023, 6/6 Passed after 28 valid candidates. Sealed: 2024-2025, evaluated once, 0/6 met all development thresholds.",
        ha="center",
        fontsize=8.6,
        color="#475569",
    )
    figure.tight_layout(rect=(0.0, 0.045, 1.0, 0.955))
    _save_figure(figure, output_dir, "figure_4_prospective_campaign")


def render_scaling(
    report: dict[str, object],
    output_dir: Path,
    *,
    stem: str = "figure_4_operational_scaling",
) -> None:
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
    _save_figure(figure, output_dir, stem)


def render_performance(report: dict[str, object], output_dir: Path, *, stem: str = "figure_s2_performance_ratios") -> None:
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
    parser.add_argument("--workflow-audit-report", type=Path, required=True)
    parser.add_argument("--prospective-report", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    report = _load_valid_report(args.performance_report.resolve())
    scaling_report = _load_valid_scaling_report(args.scaling_report.resolve())
    workflow_audit = json.loads(
        args.workflow_audit_report.resolve().read_text(encoding="utf-8")
    )
    prospective_report = _load_valid_prospective_report(
        args.prospective_report.resolve()
    )
    output_dir = args.output_dir.resolve()
    render_architecture(output_dir)
    render_agent_sequence(output_dir)
    render_state_protocol(output_dir)
    render_search_trace(args.search_trace.resolve(), output_dir)
    render_workflow_timing(workflow_audit, output_dir)
    render_prospective_campaign(prospective_report, output_dir)
    render_scaling(scaling_report, output_dir, stem="figure_4_operational_scaling")
    render_scaling(scaling_report, output_dir, stem="figure_s1_real_workflow_scaling")
    render_performance(report, output_dir, stem="figure_s2_performance_ratios")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
