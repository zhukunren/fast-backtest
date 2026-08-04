# Architecture Docs

Status: active
Last verified: 2026-08-04

本目录保留当前事实、长期约束和唯一活动实施计划。当前活动计划只改造 manifest 现有 7 个产品的
Web curve/batch panel-only 主链，不承担 single、额外产品扩面、全仓 owner/config 统一、质量认证或生产
发布控制。已完成计划由 Git 历史保存，2026-07-28 的两份草案不单独保留。外部 engine 插件仍不属于
当前产品边界。

## 当前文档

- `docs/architecture/CURRENT_ARCHITECTURE.md` - 当前运行结构和调用链的唯一事实源。
- `docs/architecture/V1_UNIFIED_BREAKING_CUTOVER_PLAN_2026-07-28.md` - 当前唯一活动实施计划；以四个固定
  代码阶段迁移 4 个缺 hook 策略，并切换 manifest 现有 7 个产品的 Web curve/batch 和 cache，具有固定
  时间盒、重试上限和关闭终态。
- `docs/architecture/MAINTAINABILITY_DEBT_REGISTER.md` - 当前硬红线、精确棘轮、优先级和重开规则。
- `docs/architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md` - V1 清债结论分类、持久证据 tag 和恢复协议。
- `docs/architecture/V2_V3_ISOLATION_POLICY_2026-04-12.md` - 独立项目隔离治理；V2 位于 `projects/engine_v2/`，V2/V3 均不属于当前实施范围。

产品保留面和仓库防回潮规则见 `docs/PRODUCT_BOUNDARY.md`。使用和验证命令见
`docs/handbook.md`，不在架构索引中重复。

## 维护规则

- 当前代码事实变化时更新 `CURRENT_ARCHITECTURE.md`。
- 日常债务治理按 `MAINTAINABILITY_DEBT_REGISTER.md` 执行；短工期活动计划不因偶然指标变化追加治理工作。
- 活动计划的执行进度由 Git 历史保存，不在计划中维护状态台账、commit SHA 或证据 hash。
- 活动计划完成后从工作树删除，使用 Git 保存历史，不再复制到 `docs/archive/`。
- 历史材料取回方法见 `docs/archive/README.md`。
