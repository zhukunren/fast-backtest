# Engine V2 Priority Provenance / Multi-Leaf Queue 主线实施文档

**文档状态**: completed
**创建日期**: 2026-04-08
**当前状态**: completed
**主线主题**: replacement lineage priority provenance / multi-leaf queue priority freeze / broker-report exposure

---

## 1. 背景

上一轮已经完成：

- replacement lineage 上 `cancel / replace / modify` 的 active-leaf-only 语义
- stale ancestor / stale competing replacement target ignore
- same-day `replace -> cancel(new leaf)` regression
- baseline 扩展到 47 个 case

但当前还缺一层很关键的冻结：

- replacement leaf 为什么拥有当前 queue priority，还没有被显式建模成可读的 provenance
- replace 会重置 queue priority、modify 只保留当前 leaf priority，这条边界虽然已经部分体现在行为上，但还没有被明确回放到 metadata / replay / broker report
- multi-leaf lineage 在 shared liquidity queue 上的 priority 竞争还缺少 baseline 冻结

这会让“行为大致对，但为什么这样排序”仍然需要读 execution 代码推断，不利于后续继续扩复杂 multi-leaf residual / queue priority 语义。

---

## 2. 本轮目标

本轮只推进一个主线：

**把 replacement lineage 上的 queue priority provenance 显式化，并补齐 multi-leaf priority regression / baseline / report 投影。**

---

## 3. 本轮范围

### 3.1 要做

1. 冻结 replacement leaf 的 queue priority 为“以自身提交时点重新开始”
2. 冻结 modify 只保留当前 active leaf priority，不回退到 root priority
3. 在 execution metadata 中补 priority provenance 字段
4. 在 replay / broker report 中补 priority provenance 投影
5. 新增 regression tests，覆盖 replacement leaf 与 older resting order 的 shared-bar priority 竞争
6. 至少新增 1-2 个 baseline cases 冻结 multi-leaf queue 语义
7. 回写 README / plan / baseline diff / docs index

### 3.2 不做

本轮明确不做：

- corporate action
- 更复杂的 house-rule / forced-closeout 主线
- locate / borrow 额外新分支
- 主项目 adapter 接入

---

## 4. 涉及文件边界

预计主要涉及：

- `projects/engine_v2/src/engine_v2/execution/simulator.py`
- `projects/engine_v2/src/engine_v2/analytics/replay.py`
- `projects/engine_v2/src/engine_v2/analytics/broker_report.py`
- `projects/engine_v2/tests/test_execution_policy.py`
- `projects/engine_v2/tests/test_analytics_policy.py`
- `projects/engine_v2/tests/baseline_cases.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
- `docs/README.md`

---

## 5. 分步计划

1. 审查当前 priority metadata、replay / broker report 投影与 baseline 覆盖缺口
2. 在 execution 中补 priority provenance 字段，并明确 replace / modify 的差异
3. 新增 regression tests：
   - replacement leaf loses old queue priority when competing with older resting order
   - modified replacement leaf keeps leaf priority instead of root priority
   - analytics replay / broker report can read priority provenance fields
4. 新增 baseline cases
5. 跑 V2 tests
6. 更新 README / docs / plan
7. 提交保存

---

## 6. 实施进度

### 2026-04-08 初始化

- 已创建本轮实施文档
- 已确认本轮主线范围：replacement lineage priority provenance / multi-leaf queue priority
- 当前进行中：审查 execution / analytics / baseline 的 priority provenance 缺口

### 2026-04-08 实施完成

- execution 现已显式写出 priority provenance：
  - `priority_origin_order_id`
  - `priority_origin_kind`
  - `target_priority_*`
  - `control_priority_*`
- replacement leaf queue priority 已冻结为“来自 replacement submission 本身”
- modify 已冻结为“保留当前 active leaf priority，不回退到 root queue age”
- replay / broker report 现已可直接读取上述 priority provenance 字段
- baseline cases 已从 47 个扩展到 49 个，新增：
  - `baseline_gtc_replacement_leaf_resets_queue_priority`
  - `baseline_gtc_modify_preserves_leaf_priority`
- 已同步更新：
  - `projects/engine_v2/README.md`
  - `projects/engine_v2/docs/README.md`
  - `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
  - `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
  - `docs/README.md`

---

## 7. 验证计划

本轮至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_analytics_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**本轮实际验证结果**

- `python -m pytest projects/engine_v2/tests/test_execution_policy.py -q` -> passed
- `python -m pytest projects/engine_v2/tests/test_analytics_policy.py -q` -> passed
- `python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q` -> passed
- `python -m pytest projects/engine_v2/tests -q` -> passed
- `python -m pytest tests/test_documentation_contracts.py -q` -> passed

---

## 8. 风险与约束

1. priority provenance 不能改坏现有 execution 排序，只能把既有语义显式化并补冻结
2. replacement leaf 与 target order 会同时存在 target-priority 与 control-priority 两套视角，字段命名必须清晰
3. 仓库仍有与 V2 无关的脏改，不能混入本轮提交

---

## 9. 完成判定

满足以下条件才算本轮完成：

- [x] replacement / modify priority provenance 已显式落地
- [x] regression tests / baseline cases 已补
- [x] replay / broker report 已能读到新增 priority provenance
- [x] 文档已更新到最终状态
- [x] 验证已执行通过
- [x] 已提交保存

---

## 10. 下一步候选

本轮完成后，下一轮更适合继续推进：

1. multi-leaf residual quantity policy
2. 更细的 broker_report / orderbook payload
3. 更复杂的 forced-closeout / house-rule 组合
