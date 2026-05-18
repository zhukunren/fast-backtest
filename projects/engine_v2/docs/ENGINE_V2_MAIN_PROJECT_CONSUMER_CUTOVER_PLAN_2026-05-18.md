# Engine V2 Main Project Consumer Cutover Plan

**文档状态**: active
**创建日期**: 2026-05-18
**主线主题**: 推进主项目外层 consumer 集成与真实 cutover

---

## 1. 背景

截至当前，`projects/engine_v2/` 内的 standalone production-style runtime chain 已落地，并且 gate / manifest / docs 语义已切到 `rollout_gate_ready`。

但这仍然不等于：

- 仓库根主项目已经自动使用 V2
- 主项目 CLI / Web / AI consumer 已正式切到 V2
- V1 已被整体替换

因此，下一条主线不再是“继续把子项目内 rollout 做通”，而是**如何把主项目外层 consumer 安全迁移到 V2**。

---

## 2. 目标

本轮目标是为“主项目外层 consumer 集成与真实 cutover”建立清晰实施边界，后续据此推进：

- 明确哪些 consumer 先切、哪些后切
- 明确 integration owner / rollback owner
- 明确切换前置验证与回滚机制
- 明确 default entrypoint 在仓库根主链中的真实切换条件

---

## 3. 本轮范围

本轮仅做计划与边界冻结，不直接改主项目根入口：

- 盘点 consumer surface
- 明确 cutover 顺序
- 明确 owner / approval / rollback
- 明确验证矩阵

---

## 4. 非目标 / 不做项

本轮不做：

- 不直接修改仓库根默认回测入口
- 不直接切换 Web / AI / 主项目 CLI 到 V2
- 不直接废弃 V1
- 不在没有回滚策略的情况下推进真实 consumer 接入

---

## 5. 需要覆盖的 consumer

后续至少要明确以下 consumer：

1. 主项目默认引擎入口
2. 主项目 CLI
3. Web UI / Web service
4. AI 策略生成 / 调用链
5. 其他可能的批处理、任务编排或脚本入口

---

## 6. 建议切换顺序

建议按风险从低到高推进：

1. repo-local shadow / standalone runtime 继续补回归
2. 主项目内部只读 / 旁路 consumer
3. 主项目 CLI 可选开关接入
4. Web / AI 非默认路径接入
5. 仓库根默认入口 cutover
6. V1 降级为 fallback / rollback path

---

## 7. 前置条件

推进真实 cutover 前，至少满足：

- rollout 回归矩阵完整
- 默认入口 / web / ai callable chain 已有稳定测试
- rollback owner 明确
- V1 fallback path 仍可用
- 主项目 consumer ownership 明确
- 文档、manifest、测试三者状态一致

---

## 8. 验证矩阵

后续建议覆盖：

- default entrypoint 正常路径
- default entrypoint approval 缺失负例
- web / ai / default 三入口一致性
- observability 快照稳定性
- rollback 触发条件与回退路径
- 与现有主项目 consumer 的契约兼容性

---

## 9. 风险

- 主项目外层 consumer 可能依赖 V1 特有语义
- rollout ready 仅代表子项目内 callable chain ready，不代表根主链无缝切换
- 若 owner / rollback 未明确，真实 cutover 风险高于当前子项目 rollout 阶段

---

## 10. 下一步建议

1. 先继续补 rollout 回归矩阵
2. 再盘点仓库根 consumer surface 与 owner
3. 最后按本计划逐步推进真实 cutover
