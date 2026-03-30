# Docs Index

This folder contains project documentation. Key areas:

- `docs/architecture/` - Architecture notes and module responsibilities.
- `docs/graphs/` - Generated call graphs and dependency visuals (historical snapshots, refresh with `python tools/render_graphs.py`).
- `docs/validation/` - Validation and schema notes.
- `docs/ai/` - AI workflow and web-layer architecture.
- `docs/archive/` - Historical documents and snapshots.
- `docs/factor_research_plan.md` - Proposed factor-discovery pivot: architecture, metrics, and paper experiment plan.
- `docs/factor_subsystem_implementation_plan.md` - Independent factor subsystem implementation record and status tracker.
- `docs/factor_strategy_prompt_templates.md` - Copy-ready prompts for factor development, factor iteration, and factor-driven strategy composition.
- `docs/validation/strategy_validation.md` - Structured strategy validation workflow, protocol, and report outputs.
- `docs/architecture/REFACTOR_ROADMAP_2026-03-20.md` - Incremental refactor roadmap with phased tasks and rollout order.
- `research/README.md` - Research/experiment scripts, shared helpers, tracked probe sources, and run-output conventions.

Recommended reading order:

1. `docs/handbook.md` - Practical handbook (run chain, config, conventions, commands).
2. `docs/architecture/CURRENT_ARCHITECTURE.md` - Current architecture map.
3. `docs/architecture/REFACTOR_SUMMARY_2026-03-09.md` - Refactor delivery summary.
4. `docs/code_review.md` - Code review report (all items fixed, kept for traceability).
5. `docs/ai/README.md` - AI strategy generation workflow.
6. `docs/factor_research_plan.md` - Factor-oriented research pivot for paper planning.
7. `docs/factor_subsystem_implementation_plan.md` - Factor domain implementation phases and completed status.
8. `docs/factor_strategy_prompt_templates.md` - Prompt templates for Codex / Claude Code workflows.
9. `docs/validation/strategy_validation.md` - Strategy validation protocol and formal report workflow.
10. `docs/architecture/REFACTOR_ROADMAP_2026-03-20.md` - Current incremental refactor execution plan.

Notes:
- Signal pipeline public entry is `backtest/signal/processor.py:run_signal_pipeline()`.
- `docs/handbook.md` 中的输出章节已包含主程序回测诊断文件 `output/run_meta/<run_id>_diagnostics.json`。
- `app/` 应用层已收口为 bootstrap / session / diagnostics / summary 几个明确入口，CLI 薄入口现直接收口到 `app/__init__.py:run_application()`。
- `app/backtest_session_service.py` 现作为 CLI / Web 共用会话入口；Web 批跑与策略库缓存链已不再通过环境变量拼装回测配置，Web JSON 导出也已收口到 Web 调用层显式触发。
- `core/runtime_reset.py` 现作为主执行链显式运行时 reset 入口；`core/reset_registry.py` 仅保留兼容/测试 fallback 角色。
- `app/diagnostics_service.py` 负责主程序回测结束后的诊断后处理，并已拆分为单次回测诊断与多起始点复跑诊断两层。
- `app/strategy_validation_service.py` + `tools/validate_strategy.py` 现提供统一策略验真入口，按协议驱动多 case 回测并输出 JSON/Markdown 报告。
- 诊断配置已从 `[ai]` 独立到 `config/config.ini` 的 `[diagnostics]` section。
- 因子研究子系统采用独立 `factors/` + `factorlab/` 分层，并通过 `tools/evaluate_factor.py` 作为独立入口，不嵌入主回测链。
- `data/` 现只保留运行时数据访问模块；研究策略、搜索脚本已迁到 `research/`，共享 helper 进一步收敛到 `research/common/`。
- `research/` 现进一步分为 `research/strategies/`、`research/searches/`、`research/probes/`、`research/common/` 和 `research/_runs/`；顶层旧策略模块目前保留为兼容 wrapper。
- 运行时策略加载已收口为 `class Strategy(BaseStrategy)`；`research/common/strategy_proxy.py` 是唯一保留按路径/pyc 装配研究策略的内部桥接点。
- 组合阶段结果对象已开始替代 `MemoryStore` 作为 broker 阶段产物交换介质；当前 broker orders/fills 已显式挂在 `PortfolioStageResult`。
- `legacy/slot` 净值合并也已补充结构化 merge result；阶段结果对象现可显式携带 processed/risk/cost 产物。
- 运行结果现已显式挂载 `PortfolioArtifacts`；主程序诊断、AI 诊断、Web 导出优先消费该对象，`MemoryStore` 主要退回执行期缓存角色。
- Web 批跑与策略库缓存链也已切到 `run_portfolio_backtest_result()` + `PortfolioRunResult.artifacts`。
- Web 策略库的运行态目录已统一迁到 `output/library/`，不再把缓存/源码快照放在 `web/` 源码树下。
- `strategies/` 现把 `builtin/ generated/ qualified` 的真实实现目录收口到 `strategies/catalog/`，旧包名继续通过兼容壳保留。
- AI Web 前端构建产物已统一迁到 `output/ui/ai_frontend_dist/`，不再放在 `ai/` 源码树下。
- AI 迭代输出默认目录已统一为 `output/ai_runs/`。
- AI 日志默认目录已统一为 `output/logs/ai/`，不再写入 `ai/` 源码树。
- `config.apply_config_overrides()` + `core.runtime_flags.py` 已用于替代 Web 运行期对 `STRATEGY_MODULE` / `RUN_QUIET` / `TAG_LOG_PATH` 等全局环境状态的直接写入。
- 已补充 `tests/test_offline_smoke_baseline.py` + `tests/baselines/offline_smoke_curve_baseline.json`，用于冻结离线样本的信号/净值口径。
- `docs/handbook.md` 已补充 `[portfolio].slot_assignment_mode=fixed|round_robin`、`enable_group_diversify=0|1` 与 `[portfolio].diversify_group_by/max_per_group_per_day/group_cap_fallback`，用于说明 legacy/slot 的槽位顺序与“自定义列 + cap”同日候选分散控制；其中 `diversify_group_by=industry` 会从 `stock_basic` / `pro.stock_basic` 自动映射补列。
- `backtest/portfolio_signals.py` 现作为 allocator / broker 共用的组合信号预处理入口，统一排序、候补合并与末日 `next_open` 过滤口径。
- Web 仪表盘导出与策略库缓存导出已共享同一套 payload builder，重复导出逻辑已收敛。
- `docs/graphs/` contains historical snapshots and may lag; treat `CURRENT_ARCHITECTURE.md` as source of truth.
- 历史/归档文档中的路径示例已按当前目录结构做过基础对齐；若与现行代码仍有冲突，以 `docs/handbook.md` 和 `docs/architecture/CURRENT_ARCHITECTURE.md` 为准。
- `web/` module provides a Flask-based strategy library browser and backtest runner (see `web/README.md`).
