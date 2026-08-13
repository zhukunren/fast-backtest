from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyBboxPatch


FONT_FAMILY = "Microsoft YaHei"
INK = "#24303A"
MUTED = "#667581"
GRID = "#D9E0E5"
GREEN = "#177A64"
BLUE = "#2869A6"
GOLD = "#B06A12"
RED = "#B33A3A"
PURPLE = "#6950A1"

CASE_ORDER = (
    "K1_INDEX_MEDIUM",
    "K2_INDEX_LARGE",
    "K3_SELECTION_KERNEL_MEDIUM",
    "K4_SELECTION_KERNEL_LARGE",
    "K5_QUOTE_LARGE",
    "K6_SELECTION_END_TO_END_MEDIUM",
    "K7_SELECTION_END_TO_END_LARGE",
)

CASE_LABELS = {
    "K1_INDEX_MEDIUM": "K1 索引-中",
    "K2_INDEX_LARGE": "K2 索引-大",
    "K3_SELECTION_KERNEL_MEDIUM": "K3 选择内核-中",
    "K4_SELECTION_KERNEL_LARGE": "K4 选择内核-大",
    "K5_QUOTE_LARGE": "K5 行情访问-大",
    "K6_SELECTION_END_TO_END_MEDIUM": "K6 端到端选择-中",
    "K7_SELECTION_END_TO_END_LARGE": "K7 端到端选择-大",
}


def _configure_matplotlib() -> None:
    plt.rcParams.update(
        {
            "font.family": FONT_FAMILY,
            "font.size": 9.5,
            "axes.unicode_minus": False,
            "axes.edgecolor": "#9AA7B2",
            "axes.labelcolor": INK,
            "xtick.color": INK,
            "ytick.color": INK,
            "text.color": INK,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
        }
    )


def _save(figure: plt.Figure, output_dir: Path, stem: str) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_dir / f"{stem}.png", dpi=300, bbox_inches="tight")
    figure.savefig(output_dir / f"{stem}.pdf", bbox_inches="tight")
    plt.close(figure)


def _box(
    axis: plt.Axes,
    x: float,
    y: float,
    width: float,
    height: float,
    title: str,
    detail: str,
    color: str,
) -> None:
    patch = FancyBboxPatch(
        (x, y),
        width,
        height,
        boxstyle="round,pad=0.025,rounding_size=0.05",
        facecolor="white",
        edgecolor=color,
        linewidth=1.5,
    )
    axis.add_patch(patch)
    axis.add_patch(
        FancyBboxPatch(
            (x, y + height - 0.42),
            width,
            0.42,
            boxstyle="round,pad=0.025,rounding_size=0.05",
            facecolor=color,
            edgecolor=color,
            linewidth=0,
        )
    )
    axis.text(
        x + width / 2,
        y + height - 0.21,
        title,
        color="white",
        fontsize=10,
        fontweight="bold",
        ha="center",
        va="center",
    )
    axis.text(
        x + width / 2,
        y + (height - 0.42) / 2,
        detail,
        fontsize=8.7,
        ha="center",
        va="center",
        linespacing=1.45,
    )


def render_architecture(output_dir: Path) -> None:
    figure, axis = plt.subplots(figsize=(12.2, 5.0))
    axis.set_xlim(0, 12.2)
    axis.set_ylim(0, 5.0)
    axis.axis("off")

    axis.text(0.25, 4.65, "控制平面", fontsize=10.5, fontweight="bold", color=PURPLE)
    axis.text(0.25, 2.18, "确定性评价平面", fontsize=10.5, fontweight="bold", color=GREEN)

    upper = (
        (0.35, "用户历史目标", "区间与股票池\n收益/回撤/胜率阈值", "#51606D"),
        (3.20, "Codex 策略作者", "读取源码与证据\n修改同一规则模块", PURPLE),
        (6.05, "纯规则策略源码", "显式特征、排序\n入场与退出规则", BLUE),
        (8.90, "结构化决策", "Invalid：修复\nUnmet：继续\nPassed：停止", GOLD),
    )
    for x, title, detail, color in upper:
        _box(axis, x, 3.00, 2.35, 1.35, title, detail, color)
    for left, right in zip(upper[:-1], upper[1:]):
        axis.annotate(
            "",
            xy=(right[0] - 0.08, 3.68),
            xytext=(left[0] + 2.43, 3.68),
            arrowprops={"arrowstyle": "-|>", "color": "#71808C", "lw": 1.4},
        )

    lower = (
        (0.35, "规范命令", "scaffold / check\nbacktest / validate", "#51606D"),
        (3.20, "合同层", "因果、键与行序、所有权\n可交易性、成本与组合", RED),
        (6.05, "Panel-native 引擎", "PricePanel / SelectionBatch\nQuoteStore / 净值状态机", GREEN),
        (8.90, "可审计证据", "summary、阶段与审计\n源码/股票池/结果身份", BLUE),
    )
    for x, title, detail, color in lower:
        _box(axis, x, 0.55, 2.35, 1.35, title, detail, color)
    for left, right in zip(lower[:-1], lower[1:]):
        axis.annotate(
            "",
            xy=(right[0] - 0.08, 1.23),
            xytext=(left[0] + 2.43, 1.23),
            arrowprops={"arrowstyle": "-|>", "color": "#71808C", "lw": 1.4},
        )

    axis.annotate(
        "提交源码",
        xy=(4.35, 2.00),
        xytext=(4.35, 2.90),
        ha="center",
        fontsize=8.5,
        color=MUTED,
        arrowprops={"arrowstyle": "-|>", "color": MUTED, "lw": 1.2},
    )
    axis.annotate(
        "返回证据",
        xy=(10.05, 2.92),
        xytext=(10.05, 2.00),
        ha="center",
        fontsize=8.5,
        color=MUTED,
        arrowprops={"arrowstyle": "-|>", "color": MUTED, "lw": 1.2},
    )
    axis.annotate(
        "",
        xy=(4.37, 4.43),
        xytext=(10.08, 4.48),
        arrowprops={
            "arrowstyle": "-|>",
            "color": PURPLE,
            "lw": 1.4,
            "connectionstyle": "arc3,rad=0.25",
        },
    )
    axis.text(
        7.25,
        4.88,
        "读取有效证据并修改同一源码；首次联合通过后停止",
        ha="center",
        va="center",
        fontsize=9.2,
        color=PURPLE,
    )
    _save(figure, output_dir, "figure_1_architecture_zh")


def render_search_trace(trace_path: Path, output_dir: Path) -> None:
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    records = trace["records"]
    x = np.asarray([item["iteration"] for item in records], dtype=float)
    returns = np.asarray(
        [item["summary"]["metrics"]["cum_return"] * 100 for item in records],
        dtype=float,
    )
    drawdowns = np.asarray(
        [item["summary"]["metrics"]["max_drawdown"] * 100 for item in records],
        dtype=float,
    )
    win_rates = np.asarray(
        [item["summary"]["metrics"]["actual_segment_win_rate"] * 100 for item in records],
        dtype=float,
    )

    figure, axes = plt.subplots(3, 1, figsize=(9.0, 7.0), sharex=True)
    series = (
        (axes[0], returns, "累计收益率/%", BLUE, 500, "目标 > 500%"),
        (axes[1], drawdowns, "最大回撤/%", GOLD, 30, "目标 < 30%"),
        (axes[2], win_rates, "已完成交易段胜率/%", GREEN, 55, "目标 > 55%"),
    )
    for axis, values, ylabel, color, threshold, label in series:
        axis.plot(x, values, color=color, linewidth=1.7, marker="o", markersize=3.8)
        axis.scatter(x[:-1], values[:-1], s=30, color="#748390", zorder=3)
        axis.scatter([x[-1]], [values[-1]], s=64, color=GREEN, edgecolor="white", zorder=4)
        axis.axhline(threshold, color=RED, linestyle="--", linewidth=1.0)
        axis.text(
            21.6,
            threshold,
            label,
            fontsize=8.2,
            ha="right",
            va="bottom",
            color=RED,
            bbox={"facecolor": "white", "edgecolor": "none", "pad": 1},
        )
        axis.set_ylabel(ylabel)
        axis.grid(axis="y", color=GRID, linewidth=0.7)
        axis.spines[["top", "right"]].set_visible(False)
    axes[0].annotate(
        "第 22 轮首次通过",
        xy=(22, returns[-1]),
        xytext=(17.1, returns[-1] * 0.80),
        fontsize=8.8,
        color=GREEN,
        arrowprops={"arrowstyle": "->", "color": GREEN},
    )
    axes[-1].set_xlabel("候选迭代轮次")
    axes[-1].set_xticks(np.arange(1, 23))
    figure.tight_layout(h_pad=1.0)
    _save(figure, output_dir, "figure_2_search_trace_zh")


def render_performance(report_path: Path, output_dir: Path) -> None:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if not report.get("valid"):
        raise ValueError("performance report is invalid")
    summary = report["summary"]
    y = np.arange(len(CASE_ORDER))
    metrics = (
        ("wall_sec", "墙钟", BLUE, -0.18),
        ("process_cpu_sec", "进程 CPU", GOLD, 0.0),
        ("peak_rss_bytes", "峰值 RSS", GREEN, 0.18),
    )
    figure, axis = plt.subplots(figsize=(9.3, 5.6))
    for key, label, color, offset in metrics:
        values = np.asarray([summary[case][key]["geometric_mean"] for case in CASE_ORDER])
        axis.scatter(values, y + offset, label=label, color=color, s=45, zorder=3)
        for value, yy in zip(values, y + offset):
            axis.plot([1.0, value], [yy, yy], color=color, alpha=0.45, linewidth=1.2)
    axis.axvline(1.0, color=RED, linestyle="--", linewidth=1.1, label="参考实现 = 1")
    axis.set_yticks(y, [CASE_LABELS[case] for case in CASE_ORDER])
    axis.tick_params(axis="y", length=0)
    axis.invert_yaxis()
    axis.set_xlabel("panel-native / reference 几何均值比（小于 1 表示 panel-native 更少）")
    axis.set_xlim(0.30, 1.58)
    axis.grid(axis="x", color=GRID, linewidth=0.7)
    axis.spines[["top", "right", "left"]].set_visible(False)
    axis.legend(ncol=4, loc="lower center", bbox_to_anchor=(0.5, 1.01), frameon=False)
    figure.tight_layout()
    _save(figure, output_dir, "figure_3_performance_ratios_zh")


def render_scaling(report_path: Path, output_dir: Path) -> None:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if not report.get("valid"):
        raise ValueError("scaling report is invalid")
    window_ids = ("W1_2025", "W2_2024_2025", "W3_2023_2025", "W5_2021_2025")
    labels = ("2025", "2024—2025", "2023—2025", "2021—2025")
    summaries = report["window_summaries"]
    rows = np.asarray([summaries[key]["target_quote_rows"] / 1_000_000 for key in window_ids])
    wall = np.asarray([summaries[key]["wall_sec"]["median"] for key in window_ids])
    rss = np.asarray(
        [summaries[key]["process_tree_peak_rss_bytes"]["median"] / 1024**3 for key in window_ids]
    )

    figure, axes = plt.subplots(1, 2, figsize=(9.4, 4.2))
    axes[0].plot(rows, wall, marker="o", color=BLUE, linewidth=2.0, markersize=6)
    axes[0].set_xlabel("目标行情行数/百万行")
    axes[0].set_ylabel("中位墙钟/s")
    axes[0].set_title("实际命令耗时", fontsize=10.5, fontweight="bold")
    axes[1].plot(rows, rss, marker="s", color=GREEN, linewidth=2.0, markersize=6)
    axes[1].set_xlabel("目标行情行数/百万行")
    axes[1].set_ylabel("中位进程树峰值 RSS/GiB")
    axes[1].set_title("实际命令内存", fontsize=10.5, fontweight="bold")
    for axis, values in zip(axes, (wall, rss)):
        axis.grid(color=GRID, linewidth=0.7)
        axis.spines[["top", "right"]].set_visible(False)
        for xx, yy, label in zip(rows, values, labels):
            axis.annotate(label, (xx, yy), xytext=(0, 7), textcoords="offset points", ha="center", fontsize=8.2)
    figure.tight_layout(w_pad=2.4)
    _save(figure, output_dir, "figure_4_real_workflow_scaling_zh")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--performance-report", type=Path, required=True)
    parser.add_argument("--scaling-report", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    _configure_matplotlib()
    output_dir = args.output_dir.resolve()
    render_architecture(output_dir)
    render_search_trace(args.trace.resolve(), output_dir)
    render_performance(args.performance_report.resolve(), output_dir)
    render_scaling(args.scaling_report.resolve(), output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
