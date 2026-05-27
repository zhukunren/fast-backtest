# Engine V2 Phase 1 Multi-Leaf Residual Quantity Policy 实施文档

**文档状态**: completed
**创建日期**: 2026-04-08
**当前状态**: completed
**主线主题**: lineage-total residual quantity ownership across partial fill / replace / modify / cancel

---

## 1. 背景

当前 V2 已经先后冻结了：

- replacement lineage 的 active-leaf-only control 语义；
- stale ancestor / stale competing target ignore；
- replacement / modify leaf 的 queue priority provenance；
- invalid / incompatible control target rejection hardening。

但 replacement lineage 还有一个核心缺口没有显式冻结：

- partial fill 发生后，replace leaf 当前仍可能把 `Order.quantity` 当成“全新的 open residual”，而不是 lineage-total desired quantity；
- replacement leaf 后续再 modify 时，remaining quantity 仍可能只扣 leaf 自己的 fills，而没有扣 ancestor 已经成交的数量；
- cancel / replace 的 terminal fact 虽然已经有 `remaining_target_quantity`，但它还不能稳定解释“为什么当前 residual 属于这条 active leaf”。

最直接的噪声例子是：

1. root `10`
2. root 先成交 `3`
3. replace leaf 提交 `8`

如果 `8` 被当成“新的 open residual”，lineage 最终会成交到 `11`；这和 modify 已经采用的“total desired quantity”口径不一致，也会污染后续 shadow diff。

因此本轮要先把 replacement lineage 的 residual ownership contract 冻结下来。

---

## 2. 本轮目标

本轮只推进一个主线：

**把 multi-leaf lineage 上的 remaining quantity 明确冻结为 lineage-total 口径，并让 active leaf / inactive leaf / control terminal fact 对这条口径保持一致。**

完成后应满足：

1. replace quantity 与 modify quantity 都按“当前 lineage total desired quantity”解释
2. active leaf 的 executable residual 会扣除 lineage path 上已经成交的累计数量
3. inactive ancestor 不再持有未来 residual；未来 residual 只属于当前 active leaf
4. cancel / replace terminal fact 会反映 action 时点真实可取消 / 可替换的 lineage residual
5. replay / broker report 至少能解释 lineage requested / filled / remaining 这三类最小事实

---

## 3. 本轮范围

### 3.1 要做

1. 冻结 replacement leaf residual 规则：
   - `replace_target_order_id` 对应的新 leaf quantity 解释为 lineage-total desired quantity
   - 新 leaf 的 open residual = `max(0, desired_total - lineage_filled_total)`
2. 冻结 replacement leaf 后续 modify 规则：
   - modify 不只扣当前 leaf 自身 fills，也扣 lineage ancestor 已成交数量
3. 冻结 cancel / replace terminal residual 规则：
   - action 时点看到的 `remaining_target_quantity` 要对齐 lineage residual，而不是 leaf-local residual
4. 在 execution metadata 中补最小 residual explanation 字段
5. 在 replay / broker report 中投影上述最小字段
6. 补 targeted regression / baseline，覆盖 partial fill + replace / replace + modify / cancel 新 leaf residual

### 3.2 明确不做

- 不重开 control-order correctness 语义
- 不改变 active-leaf-only / stale-lineage ignore contract
- 不引入主项目接入或 CLI `v2_shadow`
- 不做与 residual 无关的 payload 膨胀
- 不新增“replace / modify quantity 小于已成交总量时必须 rejection”的新验证合同；本轮只冻结 residual ownership，不扩 request validation

---

## 4. 目标合同

### 4.1 核心解释口径

本轮目标合同固定为：

- `root_order.quantity` 表示 lineage 初始 total desired quantity
- `modify.quantity` 表示当前 active order 的 total desired quantity
- `replace.quantity` 也表示 replacement lineage 的新 total desired quantity

因此：

- `lineage_filled_total` = 当前 order 的 `lineage_path` 上所有已成交数量之和
- `lineage_remaining_quantity` = `max(0, order.quantity - lineage_filled_total)`

### 4.2 active / inactive 边界

- active leaf 之外的 ancestor / stale leaf 只保留历史 fills / terminal facts
- active leaf 才能继续消费未来 residual
- cancel / replace 针对 active leaf 时，看到的是 action 时点真实的 lineage residual

### 4.3 最小可见性字段

本轮最少补这些 residual explanation 字段：

- `lineage_requested_quantity`
- `lineage_filled_quantity_before`
- `lineage_remaining_quantity_before`
- `lineage_filled_quantity_after`
- `lineage_remaining_quantity_after`

如涉及 replace terminal fact，再额外补：

- `replacement_requested_quantity`
- `replacement_remaining_quantity`

如果实施时发现字段名需要调整，只能先改本文档，再改代码。

---

## 5. 涉及文件

预计涉及以下文件：

- `projects/engine_v2/src/engine_v2/execution/simulator.py`
- `projects/engine_v2/src/engine_v2/execution/long_short_simulator.py`
- `projects/engine_v2/src/engine_v2/analytics/replay.py`
- `projects/engine_v2/src/engine_v2/analytics/broker_report.py`
- `projects/engine_v2/tests/test_execution_policy.py`
- `projects/engine_v2/tests/test_analytics_policy.py`
- `projects/engine_v2/tests/baseline_cases.py`
- `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/README.md`
- `docs/README.md`

---

## 6. 分步计划

1. 梳理 long-only / long-short 当前 residual 计算路径，确认 ancestor fills 丢失的位置
2. 在 execution loop 中引入 lineage-total residual 计算
3. 对齐 cancel / replace terminal fact 的 residual 口径
4. 补最小 residual explanation metadata，并投影到 replay / broker report
5. 新增 regression / baseline：
   - partial fill -> replace
   - partial fill -> replace -> modify
   - ancestor partial fill 后 cancel new leaf
6. 回写文档进度、验证记录与 baseline 数量

---

## 7. 实施进度

- [x] 已确认 Phase 1 需要把 replace / modify quantity 统一到 lineage-total 口径
- [x] 已落盘本实施文档
- [x] execution loop 切换到 lineage-total residual 计算
- [x] replay / broker report 补 residual explanation 字段
- [x] targeted regression 落地
- [x] baseline case 落地
- [x] 文档索引与总计划回写
- [x] 全量验证通过

本轮新增冻结：

- `replace.quantity` / `modify.quantity` 统一按 lineage-total desired quantity 解释
- active leaf residual 统一按目标 order 的 `lineage_path` 扣除 ancestor + leaf 已成交数量
- `cancel` / `replace` terminal fact、`execution_replay` 与 `broker_report` 现都能最小解释 lineage residual

---

## 8. 验证记录

已完成验证：

```powershell
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
# 66 passed

python -m pytest projects/engine_v2/tests/test_analytics_policy.py -q
# 2 passed

python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
# 53 passed

python -m pytest projects/engine_v2/tests -q
# 162 passed

python -m pytest tests/test_documentation_contracts.py -q
# 3 passed
```

---

## 9. 风险与遗留项

1. 最大风险是只修 replace，不修 replacement leaf 上的后续 modify，导致 residual contract 继续分叉
2. cancel / replace terminal fact 必须对齐 action 时点 residual，不能错误引用 descendants 的后续 fills
3. replay / broker report 只补最小解释字段，不应在本轮滑向 payload 膨胀
4. baseline 新增后要继续同步所有数量统计

---

## 10. 完成状态

- [x] replace / modify quantity 已统一到 lineage-total 口径
- [x] active leaf residual 已扣除 ancestor fills
- [x] cancel / replace terminal residual 已对齐 action 时点
- [x] replay / broker report 已能最小解释 residual 行为
- [x] baseline 与 regression 已冻结
- [x] 文档已更新到最终状态
- [x] 本轮已提交保存
