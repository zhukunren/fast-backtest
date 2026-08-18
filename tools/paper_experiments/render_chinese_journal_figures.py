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
    "K6_SELECTION_END_TO_END_MEDIUM",
    "K7_SELECTION_END_TO_END_LARGE",
    "K3_SELECTION_KERNEL_MEDIUM",
    "K4_SELECTION_KERNEL_LARGE",
    "K1_INDEX_MEDIUM",
    "K2_INDEX_LARGE",
    "K5_QUOTE_LARGE",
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
    figure, axis = plt.subplots(figsize=(12.6, 5.8))
    axis.set_xlim(0, 12.6)
    axis.set_ylim(0, 5.8)
    axis.axis("off")

    system_boundary = FancyBboxPatch(
        (4.75, 0.28),
        7.55,
        5.18,
        boxstyle="round,pad=0.04,rounding_size=0.08",
        facecolor="#FAFBFC",
        edgecolor=GREEN,
        linewidth=1.4,
        linestyle="--",
    )
    axis.add_patch(system_boundary)
    axis.text(4.95, 5.22, "JSHS 系统边界", fontsize=10.5, fontweight="bold", color=GREEN)
    axis.text(0.25, 5.22, "外部控制", fontsize=10.5, fontweight="bold", color=PURPLE)

    external = (
        (0.30, "用户历史目标", "区间、股票池\n成本、组合与严格阈值", "#51606D"),
        (2.65, "外部 Codex", "检查仓库与当前证据\n修改同一规则源码", PURPLE),
    )
    for x, title, detail, color in external:
        _box(axis, x, 3.66, 1.95, 1.25, title, detail, color)
    axis.annotate(
        "",
        xy=(2.57, 4.29),
        xytext=(2.33, 4.29),
        arrowprops={"arrowstyle": "-|>", "color": "#71808C", "lw": 1.4},
    )

    core = (
        (5.05, "当前规则源码", "确定性 Python 模块\n显式特征、排序与信号", BLUE),
        (7.40, "规范 backtest", "稳定命令与冻结配置\n单次运行写出结构化证据", "#51606D"),
        (9.75, "确定性评价器", "不变量检查 + panel 引擎\n成交、成本、组合与指标", GREEN),
    )
    for x, title, detail, color in core:
        _box(axis, x, 3.66, 1.95, 1.25, title, detail, color)
    for left, right in zip(core[:-1], core[1:]):
        axis.annotate(
            "",
            xy=(right[0] - 0.08, 4.29),
            xytext=(left[0] + 2.03, 4.29),
            arrowprops={"arrowstyle": "-|>", "color": "#71808C", "lw": 1.4},
        )
    axis.annotate(
        "提交源码",
        xy=(5.00, 4.29),
        xytext=(4.80, 4.58),
        ha="center",
        va="bottom",
        fontsize=8.2,
        color=MUTED,
        arrowprops={"arrowstyle": "-|>", "color": MUTED, "lw": 1.2},
    )

    states = (
        (5.05, "Invalid", "不可解释\n返回失败阶段与诊断\n动作：修复实现", RED),
        (7.40, "Unmet", "有效但目标未全通过\n返回指标与逐目标判断\n动作：修改规则", GOLD),
        (9.75, "Passed", "有效且目标全部通过\n保留源码、指标与身份\n动作：冻结并停止", GREEN),
    )
    for x, title, detail, color in states:
        _box(axis, x, 1.15, 1.95, 1.55, title, detail, color)
        axis.annotate(
            "",
            xy=(x + 0.98, 2.78),
            xytext=(10.73, 3.62),
            arrowprops={
                "arrowstyle": "-|>",
                "color": color,
                "lw": 1.25,
                "connectionstyle": "arc3,rad=0.08" if x < 9 else "arc3,rad=0.0",
            },
        )

    axis.annotate(
        "Invalid / Unmet：返回证据并继续修订",
        xy=(3.63, 3.60),
        xytext=(7.35, 0.55),
        ha="center",
        va="center",
        fontsize=8.6,
        color=PURPLE,
        arrowprops={
            "arrowstyle": "-|>",
            "color": PURPLE,
            "lw": 1.25,
            "connectionstyle": "arc3,rad=-0.34",
        },
    )
    axis.text(
        10.73,
        0.72,
        "Passed：首次通过后停止源码修改",
        ha="center",
        va="center",
        fontsize=8.6,
        color=GREEN,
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
    axes[2].annotate(
        "第 5 轮：胜率先通过",
        xy=(5, win_rates[4]),
        xytext=(1.7, 68.0),
        fontsize=8.3,
        color=GREEN,
        arrowprops={"arrowstyle": "->", "color": GREEN},
    )
    axes[1].annotate(
        "第 11 轮：回撤超限",
        xy=(11, drawdowns[10]),
        xytext=(6.8, 47.0),
        fontsize=8.3,
        color=GOLD,
        arrowprops={"arrowstyle": "->", "color": GOLD},
    )
    axes[0].annotate(
        "第 16 轮：仅收益未达",
        xy=(16, returns[15]),
        xytext=(11.5, 355.0),
        fontsize=8.3,
        color=BLUE,
        arrowprops={"arrowstyle": "->", "color": BLUE},
    )
    axes[-1].set_xlabel("候选迭代轮次")
    axes[-1].set_xticks(np.arange(1, 23))
    figure.tight_layout(h_pad=1.0)
    _save(figure, output_dir, "figure_2_search_trace_zh")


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
        "momentum_persistence": "动量持续",
        "short_reversal": "短期反转",
        "low_volatility_trend": "低波趋势",
        "volume_breakout": "量价突破",
        "moving_average_pullback": "均线回撤",
        "volatility_adjusted_momentum": "波调动量",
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
    if any(
        values.size != 6
        for values in (
            dev_return,
            seal_return,
            dev_drawdown,
            seal_drawdown,
            dev_win,
            seal_win,
        )
    ):
        raise ValueError("prospective report metrics are incomplete")

    figure, axes = plt.subplots(2, 2, figsize=(12.2, 7.4))
    first_pass, returns, drawdowns, win_rates = axes.flat
    y = np.arange(len(display), dtype=float)
    first_pass.barh(y, candidates, color=BLUE, height=0.62)
    first_pass.axvline(4.0, color=MUTED, linestyle="--", linewidth=1.0)
    for index, value in enumerate(candidates):
        first_pass.text(value + 0.12, index, f"{int(value)}", va="center", fontsize=8.8)
    first_pass.set_yticks(y, display)
    first_pass.invert_yaxis()
    first_pass.set_xlabel("首次 Passed 的候选位置", fontsize=9.2)
    first_pass.set_title("A  开放式首次通过", loc="left", fontsize=11.0)
    first_pass.text(4.08, -0.42, "中位数 4", fontsize=8.0, color=MUTED)

    x = np.arange(len(display), dtype=float)
    width = 0.36

    def paired_bars(
        axis: plt.Axes,
        development_values: np.ndarray,
        sealed_values: np.ndarray,
        *,
        threshold: float,
        title: str,
        ylabel: str,
        higher_is_better: bool,
    ) -> None:
        axis.bar(
            x - width / 2,
            development_values,
            width,
            color=GREEN,
            label="开发期",
        )
        axis.bar(x + width / 2, sealed_values, width, color=GOLD, label="封存期")
        axis.axhline(threshold, color=MUTED, linestyle="--", linewidth=1.0)
        direction = ">" if higher_is_better else "<"
        axis.text(
            5.45,
            threshold,
            f"目标 {direction} {threshold:g}",
            ha="right",
            va="bottom",
            fontsize=7.7,
            color=MUTED,
            bbox={"facecolor": "white", "edgecolor": "none", "pad": 1.0},
        )
        axis.set_xticks(x, display, rotation=22, ha="right")
        axis.set_ylabel(ylabel, fontsize=9.2)
        axis.set_title(title, loc="left", fontsize=11.0)
        axis.axhline(0.0, color=GRID, linewidth=0.8)
        axis.grid(axis="y", color=GRID, linewidth=0.8)
        axis.tick_params(axis="both", labelsize=8.0)

    paired_bars(
        returns,
        dev_return,
        seal_return,
        threshold=20.0,
        title="B  累计收益率",
        ylabel="收益率/%",
        higher_is_better=True,
    )
    paired_bars(
        drawdowns,
        dev_drawdown,
        seal_drawdown,
        threshold=35.0,
        title="C  最大回撤",
        ylabel="回撤/%",
        higher_is_better=False,
    )
    paired_bars(
        win_rates,
        dev_win,
        seal_win,
        threshold=50.0,
        title="D  已完成交易段胜率",
        ylabel="胜率/%",
        higher_is_better=True,
    )
    returns.legend(frameon=False, loc="lower left", fontsize=8.2, ncol=2)
    for axis in axes.flat:
        axis.spines[["top", "right"]].set_visible(False)
    figure.suptitle(
        "六个相关规则策略任务：开发期首次通过与封存结果",
        fontsize=13.5,
        color=INK,
        y=0.995,
    )
    figure.text(
        0.5,
        0.006,
        "开发期：2021—2023，28 个有效候选后 6/6 Passed；封存期：2024—2025，每个终态源码仅运行一次，0/6 联合达标。",
        ha="center",
        fontsize=8.6,
        color=MUTED,
    )
    figure.tight_layout(rect=(0.0, 0.045, 1.0, 0.955))
    _save(figure, output_dir, "figure_3_prospective_campaign_zh")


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
    parser.add_argument("--prospective-report", type=Path, required=True)
    parser.add_argument("--performance-report", type=Path)
    parser.add_argument("--scaling-report", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    _configure_matplotlib()
    output_dir = args.output_dir.resolve()
    render_architecture(output_dir)
    render_search_trace(args.trace.resolve(), output_dir)
    prospective_report = _load_valid_prospective_report(args.prospective_report.resolve())
    render_prospective_campaign(prospective_report, output_dir)
    if args.performance_report is not None:
        render_performance(args.performance_report.resolve(), output_dir)
    render_scaling(args.scaling_report.resolve(), output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
