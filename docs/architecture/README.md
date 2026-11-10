# Architecture Docs

Status: active
Last verified: 2026-11-10

本目录维护当前架构、长期约束、仍在实施或待正式验收的计划，以及持久证据合同。
实现事实以源码和 `docs/architecture/CURRENT_ARCHITECTURE.md` 为准；使用和验证命令见 `docs/handbook.md`。

## 当前事实与长期合同

- [当前架构](CURRENT_ARCHITECTURE.md)：会话、准备、执行、发布、账户政策与数据所有权。
- [架构图与调用图](DIAGRAMS.md)：分层、核心调用关系和维护范围。
- [模块所有权](MODULE_OWNERSHIP.md)：主体、日线、Web、因子和工具的维护边界。
- [行情维护所有权](MODULE_OWNERSHIP.md#行情维护)：按日采集、接口断点、有界合并与现有读取协议的边界。
- [维护性债务登记](MAINTAINABILITY_DEBT_REGISTER.md)：现行红线、告警和重开规则。
- [清债证据合同](V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md)
  （`docs/architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md`）：持久证据标签、结论分类与恢复协议。
- [主线与服务器集成](SERVER_MAIN_INTEGRATION_2026-11-09.md)：部署模式、保留能力和集成验证。

## 实施中与待验收计划

- [V1 主执行链重构](V1_EXECUTION_CORE_REFACTOR_PLAN_2026-10-20.md) - `IMPLEMENTING / E08`：E00–E07 已完成，剩余全仓、外部及集成验收以计划执行记录为准。
- [Codex Web 策略生产隔离与源码保密](CODEX_WEB_STRATEGY_ISOLATION_EXECUTION_PLAN_2026-10-12.md) - `IMPLEMENTING / M1_BASIC_CLOSED_LOOP_PASS`：保留 Python SDK；资源、平台、团队认证、全链和正式性能证据仍需逐项验收。
- [动态目标仓位与执行引擎](DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md) - `IMPLEMENTING / CLI CURVE + ASSESS, WEB CURVE`：风险覆盖、高级能力、Web assess 和完整资源验收仍分别记录为未实施或待验。
- [常驻增量运行时执行与验收](V1_RESIDENT_RUNTIME_LUNA_EXECUTION_PLAN_2026-09-09.md) - `CODE_COMPLETE / LOCAL_FULL_GATE_PASS`：L00–L21 本地完整门禁已收口，正式 Web27 exact/performance 为 `DEFERRED_RESOURCE` / `NOT_MEASURED`。

## 维护规则

- 当前行为变化时更新 `CURRENT_ARCHITECTURE.md` 和对应合同，避免在多个计划中重复维护实现事实。
- 代码完成、本地门禁、正式金融结果和真实性能分别记录；未完成的验收不能因清理文档而记为通过。
- 已关闭计划和被替代的设计备份从工作树移除；按 [Git 历史取回说明](../archive/README.md)恢复。
- 历史计划的删除不移除正式报告、冻结输入、证据标签或验证要求。进度说明不能替代 release evidence。
- 产品边界见 `docs/PRODUCT_BOUNDARY.md`；日常债务治理按 `MAINTAINABILITY_DEBT_REGISTER.md` 执行。
