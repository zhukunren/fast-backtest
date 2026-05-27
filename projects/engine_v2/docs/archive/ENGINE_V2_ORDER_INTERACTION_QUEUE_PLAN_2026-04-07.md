# Engine V2 Order Interaction / Queue 主线实施文档

**文档状态**: completed
**创建日期**: 2026-04-07
**当前状态**: completed
**主线主题**: active-leaf control semantics / stale lineage target rejection-by-ignore / richer queue interaction

---

## 1. 背景

上一轮 V2 已经补到：

- pending GTC `cancel / replace / modify`
- multi-revision modify
- same-day `modify -> replace` crossover
- replacement lineage 上 modify 的 active-leaf-only 语义
- mixed long/short forced-closeout chain
- richer `broker_report`

但当前仍有一个明显缺口：

- `cancel / replace` 还没有像 modify 一样，显式冻结为 **只能作用于当前 active leaf**
- stale ancestor / stale competing replacement target 的行为还没有被 regression 冻结
- queue interaction 在 replacement lineage 上仍缺少更清晰的 active-target 语义说明

这会让 replacement lineage 的控制语义出现“modify 是 active-leaf-only，但 cancel/replace 还可能命中 stale node”的边界不一致。

---

## 2. 本轮目标

本轮只推进一个主线：

**把 replacement lineage 上的 control interaction 统一收口为 active-leaf-only 语义，并补齐 regression / baseline / 文档。**

---

## 3. 本轮范围

### 3.1 要做

1. `cancel / replace / modify` 统一只允许作用于当前 active leaf
2. stale ancestor target / stale sibling-like competing replace target 统一忽略，不产生错误 ack
3. same-day replacement chain 上，后续 control 可以继续作用于前一步刚产生的 active leaf
4. 为上述行为补 execution regression tests
5. 至少新增 1-2 个 baseline cases 冻结语义
6. 把本轮行为更新到 V2 README / plan / baseline diff 文档

### 3.2 不做

本轮明确不做：

- 更复杂的 broker matching engine
- partial fill queue economics 的大改
- corporate action
- locate recall / maintenance / house-rule 新分支
- adapter 接入主项目

---

## 4. 涉及文件边界

预计主要涉及：

- `projects/engine_v2/src/engine_v2/execution/simulator.py`
- `projects/engine_v2/src/engine_v2/execution/long_short_simulator.py`
- `projects/engine_v2/tests/test_execution_policy.py`
- `projects/engine_v2/tests/baseline_cases.py`
- `projects/engine_v2/tests/test_v1_v2_baselines.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`

必要时同步：

- `README.md`
- `docs/README.md`
- `docs/validation/pydantic.md`

---

## 5. 分步计划

1. 审查当前 control selection / lineage helper，找出 stale target 仍可能生效的路径
2. 增加 active-leaf 判定 helper，并统一接入 `cancel / replace / modify`
3. 新增 regression tests：
   - stale ancestor `cancel` ignored after earlier replace
   - stale competing `replace` ignored after earlier replace
   - same-day `replace -> cancel(new leaf)` 生效
4. 新增 baseline cases
5. 跑 V2 tests
6. 更新 README / docs / plan
7. 提交保存

---

## 6. 实施进度

### 2026-04-07 初始化

- 已创建本轮实施文档
- 已确认本轮主线范围：replacement lineage 上的 active-leaf control semantics
- 当前进行中：审查 execution 中 control action selection 与 stale target 判定逻辑

### 2026-04-07 实施完成

- 已把 replacement lineage 的 `cancel / replace / modify` 统一收口为 **active-leaf-only**
- execution 内部不再把“非选中的 stale competing replacement order”当作普通可执行订单
- stale ancestor / stale competing target 上的 control request 现统一按 ignore 处理，不生成错误 ack
- same-day `replace -> cancel(new leaf)` 已补 regression，并冻结为允许命中新 leaf
- baseline cases 已从 45 个扩展到 47 个，新增：
  - `baseline_gtc_stale_competing_replace_ignored`
  - `baseline_gtc_replace_then_cancel_new_leaf_same_day`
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
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**本轮实际验证结果**

- `python -m pytest projects/engine_v2/tests/test_execution_policy.py -q` -> passed
- `python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q` -> passed
- `python -m pytest projects/engine_v2/tests -q` -> passed
- `python -m pytest tests/test_documentation_contracts.py -q` -> passed

---

## 8. 风险与约束

1. `LongShortNextOpenExecutionPolicy` 继承 long-only helper，改动优先落在共享基类，避免语义分叉
2. 当前仓库仍有与 V2 无关的脏改，不能混入本轮提交
3. 如果 active-leaf 判定做得过重，可能误伤同日合法 replacement chain，因此必须配 regression 冻结

---

## 9. 完成判定

满足以下条件才算本轮完成：

- [x] active-leaf-only control 语义已落地
- [x] regression tests / baseline cases 已补
- [x] 文档已更新到最终状态
- [x] 验证已执行通过
- [x] 已提交保存

---

## 10. 下一步候选

本轮完成后，下一轮更适合继续推进：

1. 更复杂的 residual / queue priority 语义
2. 更细的 broker report / replay / orderbook payload
3. 更复杂的 locate recall + maintenance + house-rule 混合 closeout
