# Architecture Docs

Status: active
Last verified: 2026-12-08

当前实现与模块职责见本目录的现状文档，使用方式和验证命令见[项目手册 `docs/handbook.md`](../handbook.md)。

## 当前事实与长期合同

- [当前架构 `docs/architecture/CURRENT_ARCHITECTURE.md`](CURRENT_ARCHITECTURE.md)说明会话、准备、执行、发布、账户政策与数据所有权。
- [架构图与调用图](DIAGRAMS.md)显示分层、核心调用关系和维护范围。
- [模块所有权](MODULE_OWNERSHIP.md)与[行情维护所有权](MODULE_OWNERSHIP.md#行情维护)说明主体、Web、因子、按日采集和共享工具边界。
- [维护性债务登记](MAINTAINABILITY_DEBT_REGISTER.md)记录现行红线、告警和重开规则。
- [主线与服务器集成](SERVER_MAIN_INTEGRATION_2026-11-09.md)记录部署模式和集成验证。[策略库迁移与回切](../../web/README.md#策略目录)记录发布路径和历史缓存的操作入口。

## 实施中与待验收计划

- [V1 主执行链重构](V1_EXECUTION_CORE_REFACTOR_PLAN_2026-10-20.md) · `CODE_IMPLEMENTED / E08_VALIDATION_PAUSED`。E00–E07 已完成，E08 完整验收按用户要求暂停。
- [Codex Web 策略生产隔离与源码保密](CODEX_WEB_STRATEGY_ISOLATION_EXECUTION_PLAN_2026-10-12.md) · `LOCAL_REAL_EVIDENCE_PASS / FULL_VALIDATION_PAUSED`。真实模型与隔离专项已通过，完整门禁、团队托管认证和个人产物全链仍待验。
- [动态目标仓位与执行引擎](DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md) · `SUPPORTED_SCOPE_IMPLEMENTED / VALIDATION_PAUSED`。CLI curve/assess、实际账户 NAV/DD 与 Web curve 投影已实施，功能边界和验收入口见该计划。

## 已收口与历史证据

- [常驻增量运行时执行与验收](V1_RESIDENT_RUNTIME_LUNA_EXECUTION_PLAN_2026-09-09.md) · `CODE_COMPLETE / ACCEPTED_FINAL_RETURN_SCOPE`。L00–L21 本地门禁完成，冻结 Web29 最终收益率 29/29 精确一致。性能验收已停止。
- [清债证据合同 `docs/architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md`](V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md)记录持久证据标签、验收分类和恢复协议。
- [Git 历史取回说明](../archive/README.md)提供已关闭计划和已被替代设计的路径和恢复方法。

## 维护规则

- 当前行为变化时更新 [CURRENT_ARCHITECTURE.md](CURRENT_ARCHITECTURE.md) 和对应合同。
- 记录代码交付、门禁、正式金融验收和真实性能的各自状态。暂停项保留证据入口和恢复条件。
- 归档退役文档时保留正式报告、冻结输入、证据标签及相应验证要求。
- 产品能力边界见[产品边界](../PRODUCT_BOUNDARY.md)，日常债务治理见[维护性债务登记](MAINTAINABILITY_DEBT_REGISTER.md)。
