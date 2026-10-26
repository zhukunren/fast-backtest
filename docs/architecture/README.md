# Architecture Docs

Status: active
Last verified: 2026-10-13

本目录只保留当前事实、长期约束、待实施的能力计划、仍待正式验收的性能计划和恢复证据。V1 批量逐股信号路径已破坏性
退役：curve/assess 只走完整 panel，single 只走 `build_single_signals`，fixed-rebalance 只走目标权重。
外部 engine 插件仍不属于当前产品边界。

## 当前文档

- `docs/architecture/V1_EXECUTION_CORE_REFACTOR_PLAN_2026-10-20.md` - 正在实施的主执行链重构：唯一会话请求、准备与执行边界、交易阶段、输出事务及行空间所有权；按 E00–E08 推进。
- `docs/architecture/CURRENT_ARCHITECTURE.md` - 当前运行结构和调用链的唯一事实源。
- `docs/architecture/DIAGRAMS.md` - 项目分层架构图、核心函数调用关系图和维护范围说明。
- [Codex Web 策略生产隔离与源码保密执行计划](CODEX_WEB_STRATEGY_ISOLATION_EXECUTION_PLAN_2026-10-12.md) - `IMPLEMENTING / M1_BASIC_CLOSED_LOOP_PASS`：保留 Python SDK；P6 历史原生闭环已验证，当前源码八项模型套件待内存通知。P7 第七轮本地 full/all 33 步骤通过，前端依赖零漏洞；资源/平台 skip、团队认证、P4/P5 全链及正式 Web27/隔离性能仍待逐项验收。
- [动态目标仓位能力与执行引擎重构计划](DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md) - 状态 `IMPLEMENTING / CLI CURVE + ASSESS, WEB CURVE`；已落地绝对权重、无槽位 provider 编译、逐日 runner、broker 结算/预算和实际账本 `assess`；标准 CLI 支持 `curve/assess`，Web reference 仍仅 `curve`，风险覆盖和完整资源验收仍分别记录为未实施或待验。
- `docs/architecture/V1_MARK_TO_MARKET_EXECUTION_REFACTOR_PLAN_2026-09-01.md` - 当前活动总计划：
  P0-P5 依次覆盖 `mark_to_market`、成本与账本、风险执行、PIT 数据、性能和结构；每阶段先快速重构再精简验收，文档包含持续进度记录区。
- `docs/architecture/V1_UNIFIED_LLM_NATIVE_BACKTEST_REWRITE_PLAN_2026-09-05.md` - 破坏性重构与收口记录：
  以 capability-complete StrategyPlan、immutable PanelSnapshot、compiled kernels、canonical execution state machine
  和主进程 Supervisor 替换当前 DataFrame/loky 热路径；明确不保留运行时兼容路径，并以结果 exact digest、性能不回退、LLM
  能力闭包和最终 full gate 作为退出条件。状态为 `DONE`；当前实现事实仍以 `CURRENT_ARCHITECTURE.md` 为准。
- `docs/architecture/SINGLE_BACKTEST_PARALLEL_DAG_REFACTOR_PLAN_2026-09-05.md` - 已完成的单次回测多核加速记录（`DONE`）：
  节点级 Feature DAG、stock/date/row wave、交易资金状态串行及既有验收证据，不是本轮新方案的待执行阶段。
- `docs/architecture/V1_RESIDENT_RUNTIME_LUNA_EXECUTION_PLAN_2026-09-09.md` - 常驻增量运行时的 GPT 5.6 Luna 可执行方案（L21 本地 `full/all` 门禁已完成；Web27 `_004` 仅部分完成，正式 exact/performance 为 `DEFERRED_RESOURCE`/`NOT_MEASURED`）：
  L00–L21 逐项指定文件、接口、步骤、精简命令与完成证据；保留共享热数据、统一 IR、依赖缓存、融合和预算调度目标。
  用户允许改写策略、合同、工具和接口；先代码落地，27 个 Web owner 分四组迁移，结果 exact、逐项真实性能不下降即可接受，最后完整验收。
  旧 R0/R3 倍数收益闸门已被本轮授权取代；用户的 Luna Reserve 备份只保留作历史参考，不是第二份活动计划。
  方案交付不代表运行时已完成。
- `docs/architecture/MAINTAINABILITY_DEBT_REGISTER.md` - 当前硬红线、精确棘轮、优先级和重开规则。
- `docs/architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md` - V1 清债结论分类、持久证据 tag 和恢复协议。

产品保留面和仓库防回潮规则见 `docs/PRODUCT_BOUNDARY.md`。使用和验证命令见
`docs/handbook.md`，不在架构索引中重复。

## 维护规则

- 当前代码事实变化时更新 `CURRENT_ARCHITECTURE.md`。
- panel 性能改造的当前事实和边界见 `CURRENT_ARCHITECTURE.md`；当前 mark-to-market 重构按活动计划执行；已关闭的实施记录归档于
  `docs/archive/V1_PANEL_NATIVE_PERFORMANCE_BREAKING_REFACTOR_PLAN_2026-08-05.md`，完整正式配对 A/B
  仍作为独立发布协议维护。
- 日常债务治理按 `MAINTAINABILITY_DEBT_REGISTER.md` 执行；不得从已关闭计划自动追加治理工作。
- 实施代码和证据仍由 Git 历史及正式报告保存；活动计划可以维护阶段状态、验证命令和证据路径，
  但进度表不替代可验证报告，也不单独构成 release evidence。
- 已关闭计划不保留在活动树中；需要时按 `docs/archive/README.md` 从 Git 历史恢复。
- 历史材料取回方法见 `docs/archive/README.md`。
