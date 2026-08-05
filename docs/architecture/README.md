# Architecture Docs

Status: active
Last verified: 2026-08-05

本目录保留当前事实、长期约束和已关闭计划的必要范围记录。V1 批量逐股信号路径已破坏性退役：
curve/assess 只走完整 panel，single 只走 `build_single_signals`，fixed-rebalance 只走目标权重。
2026-07-28 的计划只作为初始范围记录，不再描述当前实现。外部 engine 插件仍不属于当前产品边界。

## 当前文档

- `docs/architecture/CURRENT_ARCHITECTURE.md` - 当前运行结构和调用链的唯一事实源。
- `docs/architecture/V1_PANEL_NATIVE_PERFORMANCE_BREAKING_REFACTOR_PLAN_2026-08-05.md` - 当前唯一活动代码
  计划；破坏性统一策略和内部数据合同，以位置对齐数组、共享 QuoteStore 和单一生产路径消除 panel 热路径
  的 DataFrame 往返。
- `docs/architecture/PANEL_HYBRID_EXECUTION_IMPLEMENTATION_PLAN_2026-08-05.md` - 状态为 `ABANDONED` 的
  混合执行历史方案；其中逐股多进程、兼容 adapter 和多模式配置不得实施。
- `docs/architecture/V1_UNIFIED_BREAKING_CUTOVER_PLAN_2026-07-28.md` - 已以 `DONE` 关闭的初始范围记录；
  当前执行合同只看 `CURRENT_ARCHITECTURE.md`。
- `docs/architecture/MAINTAINABILITY_DEBT_REGISTER.md` - 当前硬红线、精确棘轮、优先级和重开规则。
- `docs/architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md` - V1 清债结论分类、持久证据 tag 和恢复协议。
- `docs/architecture/V2_V3_ISOLATION_POLICY_2026-04-12.md` - 独立项目隔离治理；V2 位于 `projects/engine_v2/`，V2/V3 均不属于当前实施范围。

产品保留面和仓库防回潮规则见 `docs/PRODUCT_BOUNDARY.md`。使用和验证命令见
`docs/handbook.md`，不在架构索引中重复。

## 维护规则

- 当前代码事实变化时更新 `CURRENT_ARCHITECTURE.md`。
- panel 性能改造按 `V1_PANEL_NATIVE_PERFORMANCE_BREAKING_REFACTOR_PLAN_2026-08-05.md` 的单路径合同、
  原子切换、删除清单和配对 A/B 门禁实施；完成前不得把候选行为写成当前事实。
- 日常债务治理按 `MAINTAINABILITY_DEBT_REGISTER.md` 执行；不得从已关闭计划自动追加治理工作。
- 实施进度由 Git 历史保存，不在计划中维护状态台账、commit SHA 或证据 hash。
- 已关闭计划只在仍需说明当前代码边界时保留终态记录，不复制到 `docs/archive/`，也不作为活动入口。
- 历史材料取回方法见 `docs/archive/README.md`。
