# Engine V2 Phase 0 Control-Order Correctness Hardening 实施文档

**文档状态**: completed
**创建日期**: 2026-04-08
**当前状态**: completed
**主线主题**: invalid / incompatible control target rejection hardening while preserving stale-lineage ignore semantics

---

## 1. 背景

当前 V2 已经冻结了两层重要 contract：

- replacement lineage 上 `cancel / replace / modify` 的 active-leaf-only 语义；
- stale ancestor / stale competing replacement target 的 intentional ignore 行为；
- replacement / modify leaf 的 priority provenance 已显式投影到 execution metadata、replay 与 `broker_report`。

但 control-order 还有一层 correctness 缺口没有补齐：

- truly invalid `cancel/replace/modify target` 仍可能 silent no-op；
- `cancel` / `replace` 还没有和 `modify` 一样统一做 `symbol` / `side` compatibility 守卫；
- invalid replace request 甚至可能错误终结原 target，并把自身作为 executable leaf 放进后续尝试；
- long-only / long-short 两套 simulate 入口需要共享同一 control-order contract。

因此本轮要先补一层 P0 hardening，再继续 residual / shadow。

---

## 2. 本轮目标

本轮只推进一个主线：

**把 truly invalid / incompatible control target 从 silent no-op 改成显式 rejection，同时保持已冻结的 stale-lineage ignore 语义不回退。**

更具体地说，本轮完成后应满足：

1. missing / unsupported / future / inactive-invalid target 会显式 rejection
2. `cancel / replace / modify` 都统一执行 `symbol` / `side` compatibility 守卫
3. stale ancestor / stale competing replacement target 仍保持 ignore，不被误判成 invalid rejection
4. `modify_acknowledged` 只在 target 仍是有效 pending GTC 时出现
5. long-only / long-short simulator 对上述边界保持一致

---

## 3. 本轮范围

### 3.1 要做

1. 在 control-action 选择阶段显式区分三类结果：
   - valid control action
   - stale-lineage target ignore
   - invalid / incompatible target rejection
2. 为 invalid / incompatible control request 输出结构化 rejection 与基础 metadata
3. 阻止 invalid replace request 误伤 target 或误进入 executable attempts
4. 为 `cancel / replace / modify` 补齐统一 target compatibility 守卫
5. 新增 targeted regression 与 baseline case，冻结新的 rejection contract
6. 同步更新 V2 进度文档与索引

### 3.2 明确不做

- 不进入 `multi-leaf residual quantity policy`
- 不做 CLI `v2_shadow`
- 不扩 `broker_report / orderbook payload`
- 不顺手开启 `forced-closeout / house-rule`
- 不触碰任何非 `projects/engine_v2/` 主链入口

---

## 4. 合同边界

### 4.1 必须 rejection 的情况

以下情况视为 truly invalid / incompatible target，本轮必须显式 rejection：

- target `order_id` 不存在
- target 存在，但不是可被 pending control 的 GTC LIMIT 单
- target 在 action 时点尚未提交
- target 已经 inactive，且不属于已冻结的 stale-lineage ignore 场景
- target `symbol` / `side` 与 action 不兼容

### 4.2 必须继续 ignore 的情况

以下情况继续保持 intentional ignore，不新增 rejection：

- modify / cancel targeting replaced ancestor
- competing replace 针对已经失活的旧 leaf / root
- 任何已经由 active-leaf-only 语义冻结的 stale lineage target

### 4.3 计划中的 rejection contract

本轮最终冻结两类 reason code：

- `invalid_control_target`
- `incompatible_control_target`

如果实施时发现需要拆得更细，只能先改本文档，再改代码。

---

## 5. 涉及文件

预计涉及以下文件：

- `projects/engine_v2/src/engine_v2/execution/simulator.py`
- `projects/engine_v2/src/engine_v2/execution/long_short_simulator.py`
- `projects/engine_v2/tests/test_execution_policy.py`
- `projects/engine_v2/tests/baseline_cases.py`
- `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `projects/engine_v2/docs/README.md`
- `docs/README.md`

---

## 6. 分步计划

1. 先修订顺序文档，明确 `invalid reject` 与 `stale ignore` 的边界
2. 在 control selection 层增加 invalid-control classification，并把结果显式回传给 simulator
3. 让 long-only / long-short 共用同一 selection 结果与 rejection contract
4. 补 targeted regression：
   - invalid target rejection
   - incompatible target rejection
   - stale target ignore no regression
5. 补 baseline case，冻结至少一条 invalid target 与一条 incompatible target 合同
6. 跑回归并回写文档进度、验证记录、基线数量

---

## 7. 实施进度

- [x] 已完成顺序文档评审，确认必须把 `invalid reject` 与 `stale ignore` 分开
- [x] 已修订 `ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
- [x] control selection 已增加 invalid-control classification，并区分 valid / stale-ignore / invalid-reject 三类结果
- [x] long-only / long-short 已共用同一 selection 结果与 rejection contract
- [x] targeted regression 已落地，新增 missing target / incompatible target / inactive target 覆盖
- [x] baseline case 已落地，新增 invalid modify target 与 incompatible replace target 两条基线
- [x] 文档索引与总计划已回写
- [x] 全量验证已通过

当前进行中：

- 无；本轮实现、验证与文档回写已完成，等待作为已完成主线保存

---

## 8. 验证记录

本轮实际执行：

```powershell
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

验证结果：

- `python -m pytest projects/engine_v2/tests/test_execution_policy.py -q` -> 62 passed
- `python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q` -> 51 passed
- `python -m pytest projects/engine_v2/tests -q` -> 156 passed
- `python -m pytest tests/test_documentation_contracts.py -q` -> 3 passed

---

## 9. 风险与遗留项

1. 本轮已显式保住 stale lineage target ignore；下一轮继续扩 control 语义时仍要先回看这条边界
2. replace request 自身仍默认允许沿用现有 order contract，本轮未额外扩到“replace 请求自身是否必须也是 GTC LIMIT”的更强校验
3. baseline 已从 49 增到 51，后续再新增主线时要继续同步所有索引与统计表述

---

## 10. 完成状态

- [x] invalid / incompatible control target 已显式 rejection
- [x] stale ancestor / stale competing replacement ignore 无回归
- [x] long-only / long-short contract 对齐
- [x] baseline 与 targeted regression 已冻结
- [x] 文档已更新到最终状态
- [x] 本轮已提交保存
