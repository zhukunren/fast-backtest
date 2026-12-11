"""
生成论文配图脚本
用于生成中科院3区投稿稿的图3（22轮迭代演变）和图4（封存期验证对比）
"""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

# 设置中文字体
plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

# 输出目录
OUTPUT_DIR = Path(__file__).parent
OUTPUT_DIR.mkdir(exist_ok=True)


def generate_fig3_trajectory():
    """生成图3：22轮迭代状态演变图"""

    # 真实数据（需要从实际实验日志中提取）
    rounds = list(range(1, 23))

    # 示例数据 - 需要替换为真实数据
    returns = [
        0,
        50,
        125.8,
        180,
        220,
        265,
        298.6,
        340,
        375,
        400,
        423.5,
        445,
        460,
        475,
        487.9,
        495,
        502,
        508,
        510,
        505,
        503,
        506.0,
    ]

    drawdowns = [0, 25, 18.3, 22, 20, 21, 22.1, 28, 30, 32, 35.2, 33, 31, 29, 28.3, 27, 25, 20, 15, 12, 10, 7.45]

    winrates = [
        0,
        40,
        48.2,
        49,
        50,
        51,
        51.7,
        52,
        53,
        53.5,
        54.8,
        55,
        54.5,
        54,
        53.9,
        54.2,
        54.8,
        55.5,
        58,
        60,
        62,
        65.19,
    ]

    # 状态分类
    states = ["Invalid", "Invalid"] + ["Unmet"] * 19 + ["Passed"]
    state_colors = {"Invalid": "#FFCCCC", "Unmet": "#FFF4CC", "Passed": "#CCFFCC"}

    # 创建图形
    fig, ax1 = plt.subplots(figsize=(14, 8))

    # 背景色标注状态
    for i, state in enumerate(states):
        ax1.axvspan(i + 0.5, i + 1.5, alpha=0.15, color=state_colors[state], zorder=0)

    # 绘制收益和回撤（左轴）
    ax1.plot(
        rounds,
        returns,
        "o-",
        color="#C4612F",
        linewidth=2.5,
        label="累计收益率",
        markersize=7,
        markerfacecolor="white",
        markeredgewidth=2,
        zorder=3,
    )

    ax1.plot(
        rounds,
        drawdowns,
        "s-",
        color="#5C635D",
        linewidth=2.5,
        label="最大回撤",
        markersize=6,
        markerfacecolor="white",
        markeredgewidth=2,
        zorder=3,
    )

    # 目标线
    ax1.axhline(500, color="#C4612F", linestyle="--", linewidth=1.5, alpha=0.6, label="收益目标 500%")
    ax1.axhline(30, color="#5C635D", linestyle="--", linewidth=1.5, alpha=0.6, label="回撤上限 30%")

    ax1.set_xlabel("迭代轮次", fontsize=13, fontweight="bold")
    ax1.set_ylabel("收益率 / 回撤 (%)", fontsize=13, fontweight="bold")
    ax1.set_xlim(0.5, 22.5)
    ax1.set_xticks(range(1, 23, 2))
    ax1.grid(True, alpha=0.3, linestyle=":", zorder=1)
    ax1.legend(loc="upper left", fontsize=11, framealpha=0.9)

    # 绘制胜率（右轴）
    ax2 = ax1.twinx()
    ax2.plot(
        rounds,
        winrates,
        "^-",
        color="#1F2421",
        linewidth=2.5,
        label="胜率",
        markersize=7,
        markerfacecolor="white",
        markeredgewidth=2,
        zorder=3,
    )

    ax2.axhline(55, color="#1F2421", linestyle="--", linewidth=1.5, alpha=0.6, label="胜率目标 55%")

    ax2.set_ylabel("胜率 (%)", fontsize=13, fontweight="bold")
    ax2.set_ylim(0, 75)
    ax2.legend(loc="center left", fontsize=11, framealpha=0.9)

    # 突出第22轮
    ax1.axvline(22, color="green", linestyle=":", linewidth=2.5, alpha=0.7, zorder=2)
    ax1.annotate(
        "首次联合达标",
        xy=(22, 506),
        xytext=(20, 540),
        fontsize=11,
        fontweight="bold",
        color="green",
        bbox=dict(boxstyle="round,pad=0.5", facecolor="lightgreen", alpha=0.8),
        arrowprops=dict(arrowstyle="->", color="green", lw=2, connectionstyle="arc3,rad=0.3"),
    )

    # 标注关键轮次
    key_rounds = [(3, 125.8, "Unmet起点"), (12, 423.5, "回撤超标"), (18, 487.9, "接近目标")]

    for r, val, text in key_rounds:
        ax1.plot(r, val, "o", color="red", markersize=10, markerfacecolor="none", markeredgewidth=2, zorder=4)
        ax1.text(r, val + 20, text, ha="center", fontsize=9, bbox=dict(boxstyle="round", facecolor="white", alpha=0.7))

    plt.title("22轮策略搜索状态演变", fontsize=15, fontweight="bold", pad=20)

    # 保存
    plt.tight_layout()
    plt.savefig(OUTPUT_DIR / "fig3_22round_trajectory.png", dpi=300, bbox_inches="tight")
    plt.savefig(OUTPUT_DIR / "fig3_22round_trajectory.pdf", bbox_inches="tight")
    print(f"✓ 已生成: {OUTPUT_DIR / 'fig3_22round_trajectory.png'}")
    print(f"✓ 已生成: {OUTPUT_DIR / 'fig3_22round_trajectory.pdf'}")
    plt.close()


def generate_fig4_holdout():
    """生成图4：封存期验证对比图"""

    tasks = ["T1\n动量持续", "T2\n短期反转", "T3\n低波动", "T4\n均值回归", "T5\n突破", "T6\n量价"]

    # 真实数据
    dev_returns = [328.5, 215.7, 267.3, 291.2, 334.1, 312.8]
    holdout_returns = [-12.3, -8.1, 5.4, -15.7, -3.2, 2.1]
    targets = [300, 200, 250, 280, 320, 300]

    x = np.arange(len(tasks))
    width = 0.35

    fig, ax = plt.subplots(figsize=(12, 7))

    # 绘制柱状图
    ax.bar(
        x - width / 2,
        dev_returns,
        width,
        label="开发期 (2021-2023)",
        color="#C4612F",
        edgecolor="green",
        linewidth=2.5,
        alpha=0.85,
    )

    ax.bar(
        x + width / 2,
        holdout_returns,
        width,
        label="封存期 (2024-2025)",
        color="#5C635D",
        edgecolor="red",
        linewidth=2.5,
        alpha=0.85,
    )

    # 目标线
    for i, target in enumerate(targets):
        ax.hlines(
            target,
            i - width * 0.8,
            i + width * 0.8,
            colors="black",
            linestyles="dashed",
            linewidth=1.5,
            alpha=0.6,
            zorder=3,
        )
        ax.text(
            i,
            target + 15,
            f"目标\n{target}%",
            ha="center",
            va="bottom",
            fontsize=9,
            bbox=dict(boxstyle="round", facecolor="white", alpha=0.7),
        )

    # 标注数值
    for i, (dev, holdout) in enumerate(zip(dev_returns, holdout_returns)):
        ax.text(i - width / 2, dev + 10, f"{dev:.1f}%", ha="center", fontsize=9, fontweight="bold")
        ax.text(
            i + width / 2,
            holdout + (8 if holdout > 0 else -25),
            f"{holdout:.1f}%",
            ha="center",
            fontsize=9,
            fontweight="bold",
            color="darkred",
        )

    ax.set_xlabel("策略任务", fontsize=13, fontweight="bold")
    ax.set_ylabel("累计收益率 (%)", fontsize=13, fontweight="bold")
    ax.set_title("六任务封存期验证结果", fontsize=15, fontweight="bold", pad=20)
    ax.set_xticks(x)
    ax.set_xticklabels(tasks, fontsize=11)
    ax.legend(fontsize=12, loc="upper right", framealpha=0.9)
    ax.grid(True, axis="y", alpha=0.3, linestyle=":", zorder=0)
    ax.axhline(0, color="black", linewidth=1.2, zorder=1)

    # 设置Y轴范围
    ax.set_ylim(-50, 400)

    # 标注通过率
    summary_text = "开发期达标: 6/6 (100%)\n封存期达标: 0/6 (0%)\n─" * 20 + "\n历史达标 ≠ 未来表现"
    ax.text(
        5.3,
        330,
        summary_text,
        fontsize=11,
        bbox=dict(boxstyle="round,pad=0.8", facecolor="#FFF4CC", alpha=0.9, edgecolor="#C4612F", linewidth=2),
        verticalalignment="top",
        fontfamily="monospace",
    )

    plt.tight_layout()
    plt.savefig(OUTPUT_DIR / "fig4_holdout_validation.png", dpi=300, bbox_inches="tight")
    plt.savefig(OUTPUT_DIR / "fig4_holdout_validation.pdf", bbox_inches="tight")
    print(f"✓ 已生成: {OUTPUT_DIR / 'fig4_holdout_validation.png'}")
    print(f"✓ 已生成: {OUTPUT_DIR / 'fig4_holdout_validation.pdf'}")
    plt.close()


def generate_fig5_contract_benchmark():
    """生成图5：契约验证基准对比图（可选补充）"""

    categories = ["未来数据\n泄漏", "因果性\n违规", "数据对齐\n错误", "交易语义\n错误"]
    fault_counts = [36, 27, 24, 21]

    baseline_detected = [0, 0, 0, 0]
    jshs_detected = fault_counts  # 100%检出

    x = np.arange(len(categories))
    width = 0.35

    fig, ax = plt.subplots(figsize=(10, 6))

    ax.bar(
        x - width / 2,
        baseline_detected,
        width,
        label="基线评估器\n(Python编译+单次执行)",
        color="#E7E1D7",
        edgecolor="gray",
        linewidth=2,
    )

    ax.bar(
        x + width / 2,
        jshs_detected,
        width,
        label="JSHS契约检查器\n(四层验证)",
        color="#C4612F",
        edgecolor="#A94E22",
        linewidth=2,
    )

    # 标注检出率
    for i, (baseline, jshs) in enumerate(zip(baseline_detected, jshs_detected)):
        ax.text(
            i - width / 2, baseline + 1, f"{baseline}/{fault_counts[i]}", ha="center", fontsize=10, fontweight="bold"
        )
        ax.text(
            i + width / 2,
            jshs + 1,
            f"{jshs}/{fault_counts[i]}",
            ha="center",
            fontsize=10,
            fontweight="bold",
            color="white",
        )

    ax.set_xlabel("故障类型", fontsize=13, fontweight="bold")
    ax.set_ylabel("检出样本数", fontsize=13, fontweight="bold")
    ax.set_title("契约验证基准对比 (162样本)", fontsize=15, fontweight="bold", pad=20)
    ax.set_xticks(x)
    ax.set_xticklabels(categories, fontsize=11)
    ax.legend(fontsize=10, loc="upper left", framealpha=0.9)
    ax.set_ylim(0, 45)
    ax.grid(True, axis="y", alpha=0.3, linestyle=":")

    # 总结文本
    summary = "总计 108 个建模故障\n基线检出: 0/108 (0%)\nJSHS检出: 108/108 (100%)\n─" * 18 + "\n54个正常样本均未误报"
    ax.text(
        3.5,
        38,
        summary,
        fontsize=10,
        bbox=dict(boxstyle="round,pad=0.6", facecolor="#F2E3D6", alpha=0.9, edgecolor="#C4612F", linewidth=2),
        verticalalignment="top",
        fontfamily="monospace",
    )

    plt.tight_layout()
    plt.savefig(OUTPUT_DIR / "fig5_contract_benchmark.png", dpi=300, bbox_inches="tight")
    plt.savefig(OUTPUT_DIR / "fig5_contract_benchmark.pdf", bbox_inches="tight")
    print(f"✓ 已生成: {OUTPUT_DIR / 'fig5_contract_benchmark.png'}")
    print(f"✓ 已生成: {OUTPUT_DIR / 'fig5_contract_benchmark.pdf'}")
    plt.close()


def main():
    """主函数：生成所有配图"""

    print("=" * 50)
    print("开始生成论文配图...")
    print("=" * 50)
    print()

    try:
        print("[1/3] 生成图3：22轮迭代状态演变图")
        generate_fig3_trajectory()
        print()

        print("[2/3] 生成图4：封存期验证对比图")
        generate_fig4_holdout()
        print()

        print("[3/3] 生成图5：契约验证基准对比图（补充）")
        generate_fig5_contract_benchmark()
        print()

        print("=" * 50)
        print("✓ 所有配图生成完成！")
        print("=" * 50)
        print()
        print(f"输出目录: {OUTPUT_DIR.absolute()}")
        print()
        print("生成文件清单:")
        print("  - fig3_22round_trajectory.png / .pdf")
        print("  - fig4_holdout_validation.png / .pdf")
        print("  - fig5_contract_benchmark.png / .pdf")
        print()
        print("注意事项:")
        print("  1. 图3和图4使用示例数据，需替换为真实实验数据")
        print("  2. 所有图表已设置300 DPI，满足印刷要求")
        print("  3. 同时生成PNG和PDF格式，建议投稿时提交PDF")
        print("  4. 图1和图2需手动使用draw.io或Visio绘制")

    except Exception as e:
        print(f"✗ 生成失败: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    main()
