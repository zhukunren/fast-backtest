# Architecture Docs

Status: active
Last verified: 2026-12-10

本目录维护当前架构、长期约束、仍在实施或待正式验收的计划，以及持久证据合同。
实现事实以源码和 `docs/architecture/CURRENT_ARCHITECTURE.md` 为准；使用和验证命令见 `docs/handbook.md`。

## 当前事实与长期合同

- [当前架构](CURRENT_ARCHITECTURE.md)：会话、准备、执行、发布、账户政策与数据所有权。
- [架构图与调用图](DIAGRAMS.md)：分层、核心调用关系和维护范围。
- [模块所有权](MODULE_OWNERSHIP.md)：主体、日线、Web、因子和工具的维护边界。
- [运行时分层](RUNTIME_LAYERS.md)、[会话与引擎](SESSION_AND_ENGINES.md)说明组件职责、请求生命周期和账户政策。
- [面板与缓存](PANEL_AND_CACHE.md)、[Web 与结果](WEB_AND_RESULTS.md)说明数据身份、任务和结果发布。
- [架构验证边界](VALIDATION_BOUNDARY.md)提供验证合同和测试入口。
- [行情维护所有权](MODULE_OWNERSHIP.md#行情维护)：按日采集、接口断点、有界合并与现有读取协议的边界。
- [维护性债务登记](MAINTAINABILITY_DEBT_REGISTER.md)：现行红线、告警和重开规则。
- [清债证据合同](V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md)
  （`docs/architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md`）：持久证据标签、结论分类与恢复协议。
- [主线与服务器集成](SERVER_MAIN_INTEGRATION_2026-11-09.md)：部署模式、保留能力和集成验证。

## 实施中与待验收计划

- [V1 主执行链重构](V1_EXECUTION_CORE_REFACTOR_PLAN_2026-10-20.md) - `CODE_IMPLEMENTED / E08_VALIDATION_PAUSED`：E00–E07 已完成，E08 完整验收按用户要求暂停，未记为完整门禁通过。
- [Codex Web 策略生产隔离与源码保密](CODEX_WEB_STRATEGY_ISOLATION_EXECUTION_PLAN_2026-10-12.md) - `LOCAL_REAL_EVIDENCE_PASS / FULL_VALIDATION_PAUSED`：真实模型与隔离专项已通过；完整门禁、团队托管认证和个人产物全链仍分别保留待验状态。
- [动态目标仓位与执行引擎](DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md) - `SUPPORTED_SCOPE_IMPLEMENTED / VALIDATION_PAUSED`：CLI curve/assess、实际账户 NAV/DD 与 Web curve 投影已实施；高级 provider/position_policy 继续拒绝。
- [常驻增量运行时执行与验收](V1_RESIDENT_RUNTIME_LUNA_EXECUTION_PLAN_2026-09-09.md) - `CODE_COMPLETE / ACCEPTED_FINAL_RETURN_SCOPE`：L00–L21 本地门禁完成，按 2026-10-27 用户改定范围，冻结 Web29 最终收益率 29/29 精确一致；性能任务已停止，不记为性能通过。

## 维护规则

[历史架构证据](../archive/ARCHITECTURE_EVIDENCE.md)保留既往 Web 发布、依赖升级、覆盖率基线和隔离验收记录。

- 当前行为变化时更新 `CURRENT_ARCHITECTURE.md` 和对应合同，避免在多个计划中重复维护实现事实。
- 代码完成、本地门禁、正式金融结果和真实性能分别记录；未完成的验收不能因清理文档而记为通过。
- 已关闭计划和被替代的设计备份从工作树移除；按 [Git 历史取回说明](../archive/README.md)恢复。
- 历史计划的删除不移除正式报告、冻结输入、证据标签或验证要求。进度说明不能替代 release evidence。
- 产品边界见 `docs/PRODUCT_BOUNDARY.md`；日常债务治理按 `MAINTAINABILITY_DEBT_REGISTER.md` 执行。
