# Engine V2 Production Rollout Implementation

**文档状态**: active
**创建日期**: 2026-05-18
**主线主题**: 执行 Production Rollout 主线，实现 production IO / calendar / broker rule / observability / approval / default entrypoint cutover

---

## 1. 背景

截至当前，V2 已完成 replace gate 与 adapter gate，但 rollout gate 仍停留在 descriptor-only 状态：production IO、calendar / corporate action、broker rule profile、rollout observability、approval 与 default entrypoint 仍未形成真实可调用链路。

用户已明确要求继续执行以下主线：

1. Production IO adapter
2. Production calendar / corporate action adapter
3. Broker rule profile
4. Rollout observability
5. implementation approval
6. default entrypoint cutover

同时，本轮遵守新的变更原则：不以最小修改为优先，而以职责清晰、边界干净、避免继续累积技术债和结构债为优先。

---

## 2. 目标

本轮目标是把 V2 从 descriptor-only rollout 准备态推进到具备真实 production-style 调用链路的实现态，至少在 `projects/engine_v2/` 独立子项目内实现：

- 可构建 production market data bundle
- 可构建 production broker rule profile 并生成实际 policy
- 可执行 production runtime
- 可产出 rollout observability 结果
- 可用显式 approval / cutover 对象控制入口开放
- 可通过默认入口、web、ai surface 调用同一条 production runtime 主链

---

## 3. 本轮范围

本轮范围包括：

- 新增或补全 production runtime implementation modules
- 将现有 stub 文件替换为真实实现
- 在不破坏既有 shadow / internal runtime 语义的前提下，新增 production-style callable surface
- 为新增 production 主链补充可复现测试
- 同步更新 README / docs 索引与实现记录

---

## 4. 非目标 / 不做项

本轮不做：

- 不接入真实外部 MySQL 服务或线上监控平台
- 不修改 V1 主项目仓位、Web 主工程或外层调度代码
- 不在没有可复现测试的情况下宣称 rollout 全量完成
- 不为追求最小 diff 而把新实现继续塞回 descriptor/stub 文件里

---

## 5. 涉及文件

预计涉及：

- `src/engine_v2/data/providers.py`
- `src/engine_v2/data/price_panel.py`
- `src/engine_v2/data/calendar.py`
- `src/engine_v2/data/corporate_actions.py`
- `src/engine_v2/adapters/production/io.py`
- `src/engine_v2/adapters/production/request_builder.py`
- `src/engine_v2/adapters/production/runtime.py`
- `src/engine_v2/adapters/production/app.py`
- `src/engine_v2/adapters/production/web.py`
- `src/engine_v2/adapters/production/ai.py`
- 新增 production runtime / broker / observability / approval 相关模块
- `src/engine_v2/adapters/__init__.py`
- `src/engine_v2/__init__.py`
- `tests/test_production_request_builder.py`
- 新增 production runtime / rollout 测试
- `README.md`
- `docs/README.md`

---

## 6. 分步计划

1. 先补 rollout implementation 文档与索引
2. 实现 production market data provider / IO adapter
3. 实现 calendar / corporate action normalization
4. 实现 broker rule profile 与 policy factory
5. 实现 production request builder 与 production runtime
6. 实现 observability / approval / default entrypoint cutover
7. 补充测试并执行验证
8. 回写文档状态、遗留项与下一步建议

---

## 7. 实施进度

- [x] 建立本轮 implementation 文档
- [x] 同步根 README 的 Documentation Policy / workflow 原则
- [x] 实现 production market data / IO adapter
- [x] 实现 calendar / corporate action adapter
- [x] 实现 broker rule profile
- [x] 实现 rollout observability
- [x] 实现 approval / default entrypoint cutover
- [x] 补充并执行首批测试

---

## 8. 验证方式

优先使用 repo-local、可复现验证：

- `python -m pytest tests/test_production_request_builder.py -q`
- `python -m pytest tests/test_runtime_adapter.py -q`
- 新增 production runtime / rollout 测试后执行对应 pytest
- 如涉及 shadow 语义边界，再补跑：
  - `python -m pytest tests/test_cli_shadow_manifest_contract.py -q`

---

## 9. 风险与约束

- 现有 production descriptor/test 大量写死 `not_open` / `not_ready` 状态，若 rollout implementation 真正落地，需要同步调整断言
- 需要避免把 internal runtime surface 与 production runtime surface 混为一谈
- 需要保持 `trade_date` 排序与确定性规则
- 需要避免为了快速打通入口而复制粘贴 runtime 逻辑，优先抽共享能力

---

## 10. 当前实现结果

本轮已在 `projects/engine_v2/` 内落地第一版真实 rollout 实现：

- `src/engine_v2/data/providers.py`：新增 production market data snapshot builder
- `src/engine_v2/data/calendar.py`：新增 production calendar / corporate action normalization
- `src/engine_v2/adapters/production/io.py`：production IO bundle loader 的 canonical implementation
- `src/engine_v2/adapters/production/runtime.py`：approval、production runtime、observability 主链
- `src/engine_v2/adapters/production/app.py` / `src/engine_v2/adapters/production/web.py` / `src/engine_v2/adapters/production/ai.py`：default / web / ai 三个 callable surface
- `src/engine_v2/adapters/production/request_builder.py`：从只会阻断的 draft 改为可构建 `EngineRequest` draft
- `src/engine_v2/adapters/mysql.py` / `src/engine_v2/adapters/production_runtime.py` / `src/engine_v2/adapters/production_request_builder.py` / `src/engine_v2/adapters/app.py` / `src/engine_v2/adapters/web.py` / `src/engine_v2/adapters/ai.py`：保留为兼容 wrapper

已执行验证：

- `python -m pytest tests/test_production_request_builder.py tests/test_production_runtime.py -q`
- `python -m pytest tests/test_runtime_adapter.py -q`

当前状态说明：

- rollout implementation 已在子项目内具备 callable chain
- gate assessment、manifest 断言与 rollout readiness 语义已同步切换到 `rollout_gate_ready`
- 旧 descriptor 仍保留审计价值，但当前 gate 语义已经不再把 standalone rollout 视为关闭

---

## 11. 完成判定

本轮只有在以下条件同时满足时，才算完成：

- 代码实现已落盘
- 新的 production-style callable chain 可在本子项目内运行
- approval / cutover 机制已由代码表达，而非只停留在 descriptor
- 对应测试已执行并通过
- 文档已回写最终状态、遗留项与下一步建议
