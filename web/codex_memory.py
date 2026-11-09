"""Host-owned memory constraints and actionable authoring feedback."""

from __future__ import annotations


def memory_budget(limit_bytes: int) -> dict:
    return {
        "scope": "backtest_process_tree_rss",
        "limit_bytes": limit_bytes,
        # A planning target, not another admission or validation threshold.
        "target_peak_bytes": limit_bytes * 4 // 5,
    }


def memory_authoring_guidance(limit_bytes: int) -> str:
    budget = memory_budget(limit_bytes)
    return (
        f"\n内存约束：回测进程树 RSS 硬上限 {limit_bytes / 1024**2:.0f} MiB，"
        f"建议峰值控制在 {budget['target_peak_bytes'] / 1024**2:.0f} MiB 内以保留余量（不是新门禁）。"
        "预算覆盖数据加载、特征、横截面和组合执行。优先复用已排序的 panel；"
        "特征仅输出键和下游必需列；信号使用浅拷贝仅新增列，禁止原地修改共享输入或数组视图。"
        "减少重复排序、全表深拷贝和并存的临时数组，不重复计算已物化特征。"
        "收到 backtest_memory_limit 时先按 memory_repair 修复内存，再继续绩效优化。"
        "相同源码和预算不会重复回测；修改说明或重复运行命令不能解除拦截。"
        "保持固定日期、股票池、精度和金融规则，不调整预算、不关闭保护、不另起并行回测。\n"
    )


def session_memory_guidance(limit_bytes: int) -> str:
    return (
        f"\n项目会话内存上限为 {limit_bytes / 1024**2:.0f} MiB，包含 Codex、SDK 和所有 shell/诊断子进程，"
        "与正式回测预算分别计量。允许只读加载多年全市场行情，做完整股票池的特征、分布和条件诊断，"
        "不要求缩短年份或抽样股票。读取前先投影必需列，并下推固定日期和股票池过滤，"
        "不要先 to_table/to_pandas 全市场再用 pandas 筛选。Arrow 扫描使用有限批次、"
        "低预读和单线程，避免并行解码与 pandas 转换叠加。"
        "若峰值过高，按股票或 Parquet row group 顺序计算并释放原始行情；"
        "不要将所有批次保存在列表后再 concat。只保留后续所需的紧凑候选或磁盘中间结果。"
        "分批仍须覆盖全部股票和日期；股票内按日期排序，保留 rolling/shift 的完整历史及边界，"
        "横截面排名先汇齐完整当日母体，不得在分批时提前截断。"
        "完整数据诊断与正式回测依次执行；诊断进程退出并释放行情后再提交回测，避免峰值叠加。"
        "诊断统计不替代正式绩效；未来收益标签只能用于事后分析，不得进入策略信号或候选排序。"
        "完整策略评估始终通过 .venv/bin/python .codex-task/backtest.py 提交。"
        "保持正式回测的日期、股票池、参数、数值精度和金融规则。若恢复前超限，"
        "先读取 resume_feedback 中的采样峰值和预算，修改诊断加载与计算方式，"
        "不要原样重跑超限命令，不提高预算或关闭保护；减少复制和同时存活的中间数组后继续完整诊断。\n"
    )


def memory_repair_feedback(summary: dict, limit_bytes: int) -> dict:
    usage = summary.get("resource_usage") or {}
    stage = summary.get("failure_stage") or usage.get("peak_stage") or "unknown"
    if "strategy_library/" in stage or "_compute_panel_" in stage or "strategy.py:" in stage:
        focus = "检查同一策略中的完整 DataFrame.copy、重复 sort_values 和全长临时数组；特征只返回键与必需列。"
    elif "market_features" in stage or "_rank_columns" in stage:
        focus = "检查进入市场阶段前保留的重复行情和无用中间列；保留完整当日截面与全部必需排名。"
    else:
        focus = "先读取该阶段及其调用方的最小范围源码，确认大对象生命周期；仅移除未使用的数据与复制。"
    return {
        "action": "reduce_memory_before_optimization",
        "limit_bytes": usage.get("limit_bytes", limit_bytes),
        "peak_rss_bytes": usage.get("peak_rss_bytes"),
        "sampled_stage": stage,
        "measurement_reused": bool(summary.get("retry_skipped")),
        "steps": [
            "先保存当前策略用于等价对照；本次无效回测不参与绩效判断。",
            "采样位置仅是定位线索，不等于确切分配位置。" + focus,
            "复用只读输入；只新增派生列，不原地修改共享列或数组视图；释放不再使用的临时量。",
            "保持日期、股票池、交易规则、参数和数值精度；不得以缩短窗口、减股票或 float32 降精度过关。",
            "修改同一策略的实际实现，核对输入键、行序、OHLCV、信号和排序等价，再运行固定任务命令。",
            "读取新回测的真实峰值；只有回测有效后才继续优化绩效。不要修改预算、关闭保护或绕过任务命令。",
        ],
    }
