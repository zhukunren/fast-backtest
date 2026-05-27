# Engine V2 shadow terminal future-target action-matrix 实施计划

**文档状态**: completed
**创建日期**: 2026-04-10
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中继续补 terminal lineage 之后 pure `future_target` 的 action-matrix coverage，避免 `future_target` 只在 `cancel` 上有纯证据，而在 `replace / modify` 上仍依赖 crossover precedence

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_ACTION_MATRIX_CLOSURE_PLAN_2026-04-10.md` 完成并提交后，fixed shadow suite 已有：

- `case_count = 46`
- `expected_parity_verified = 38`
- `intentional_divergence_verified = 8`
- 已覆盖 `35` 类最小 parity blind-spot slice

上一轮已经把 pure `missing_target / unsupported_target` 的 `cancel / replace / modify` action matrix 收口成闭环。

但 `future_target` 仍有一个结构性盲点：

1. 纯 `future_target` 的 fixed evidence 目前只有 `cancel` action
2. `replace / modify` 上虽然已有：
   - `future_target > incompatible_target` 的 crossover evidence
   - `future_target > incompatible_target` 的 modify-action precedence evidence
3. 但这仍是“带 `incompatible_target` 干扰项”的 precedence 证据，不是 pure `future_target` 自身的 action invariance

如果这层不补齐，那么当前 fixed shadow 对 `future_target` 的理解仍更像：

- “当 future 和别的 kind 冲突时，知道它排在前面”

而不是：

- “即使没有 `incompatible_target / unsupported_target` 干扰，pure `future_target` 在 `replace / modify` 上也会稳定落成 `future_target`”

---

## 2. 目标

**把 fixed shadow 再扩 2 个 expected-parity cases，补齐 pure `future_target` 在 `replace / modify` 上的 terminal action-matrix 证据。**

本轮完成后应做到：

1. 新增 2 个 `expected_parity` shadow cases：
   - `legacy_next_open_gtc_post_cancel_future_target_replace_rejected_parity`
   - `legacy_next_open_gtc_post_cancel_future_target_modify_rejected_parity`
2. fixed shadow suite 从 `46` 个 case 扩到 `48` 个 case
3. `expected_parity_verified` 从 `38` 增到 `40`
4. parity blind-spot slice 从 `35` 类增到 `37` 类
5. pure `future_target` 现不只在 `cancel` action 上有固定证据，也在 `replace / modify` 上具备最小 action invariance evidence

---

## 3. 本轮范围

### 3.1 要做

1. 新增 `post-cancel future-target replace rejected` parity case
2. 新增 `post-cancel future-target modify rejected` parity case
3. 更新 fixed shadow registry / manifest contract / 覆盖计数 / CLI tests
4. 更新 V2 文档索引、replace-gate assessment、next-step sequence 与 standalone plan 的进度快照
5. 延续当前最小实现策略，不新增 bridge 层通用 target-matrix engine

### 3.2 不做

- 不重开 `Phase 4 forced-closeout / house-rule`
- 不继续扩更高阶四段式 crossover
- 不扩完整 production runtime surface
- 不把 repo-local V1 bridge 重构成通用 target-resolution framework
- 不重复补已经冻结完的 `missing / unsupported` action-matrix 闭环

---

## 4. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_FUTURE_TARGET_ACTION_MATRIX_PLAN_2026-04-10.md`
4. `projects/engine_v2/docs/README.md`
5. `projects/engine_v2/README.md`
6. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
7. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
8. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
9. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
10. `docs/README.md`

---

## 5. 分步计划

### Step 1 - 文档落盘并锁定 blind spot

- 新建本实施文档
- 明确本轮只补 pure `future_target` 的 `replace / modify` action-matrix evidence
- 保持 `Phase 4` 继续 deferred

### Step 2 - 扩 fixed shadow cases

- 新增 2 个 expected-parity cases
- 保持 case 结构最小化，只引入必要的 pure `future_target` 与 action 变化
- 目标是把 pure `future_target` 自身的 action invariance 冻结出来，而不是继续依赖 crossover precedence

### Step 3 - 收口测试合同

- 更新 registry、suite manifest summary、coverage axis counts
- 为两个新 case 各自补 CLI-level assertions

### Step 4 - 验证、回写与提交

- 跑 fixed shadow targeted tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回填实际结果、风险与下一步建议
- 完成后提交保存，再进入下一轮主线

---

## 6. 实施进度

- [x] Step 1 已完成：本轮 blind spot 已定义为 pure `future_target` action-matrix coverage
- [x] Step 2 已完成：新增 `future_target` on `replace / modify` 两个 parity cases，并把 pure `future_target` 从 `cancel`-only 推进到闭环 action invariance
- [x] Step 3 已完成：suite manifest summary、coverage axis counts 与 CLI assertions 已同步更新到 `48 / 40 / 8 / 37`
- [x] Step 4 已完成：targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite 已验证通过，文档已回写并准备提交保存

---

## 7. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_future_target_action_matrix
```

通过门槛：

- 新增 2 个 terminal future-target action-matrix parity case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过
- 无非预期旧 case 回归

---

## 8. 风险与遗留项

1. 本轮即使补齐 pure `future_target` 在 `replace / modify` 上的 action invariance，也不代表更高阶 terminal crossover 已完全结束
2. 如果这轮仍不需要新增 bridge helper，只能说明当前最小 target classification helper 足够承载 pure `future_target` action matrix，不代表 repo-local bridge 已演化为通用 target-matrix framework
3. fixed shadow 仍只是 fixed evidence，不是 runtime-scale coverage

---

## 9. 完成判定

完成必须同时满足：

1. 2 个新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `48` / `40` / `8`
3. CLI shadow / V2 tests / doc-contract tests 均通过
4. 本文档已回填实际结果、风险与下一步建议
5. 本轮改动已提交保存

---

## 10. 完成后回填区

- 实际新增 case：
  - `legacy_next_open_gtc_post_cancel_future_target_replace_rejected_parity`
  - `legacy_next_open_gtc_post_cancel_future_target_modify_rejected_parity`
- 是否补了 bridge helper：没有；继续复用现有最小 target classification helper，没有新增通用 target-matrix engine
- suite summary 实际更新为：
  - `case_count = 48`
  - `expected_parity_verified = 40`
  - `intentional_divergence_verified = 8`
  - parity blind-spot slice = `37`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `58 passed, 116 warnings`
  - `python -m pytest projects/engine_v2/tests -q` -> `220 passed, 440 warnings`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_future_target_action_matrix` -> 全 48 个 case `unexpected_diffs=0`，临时输出目录已清理
- 关键冻结结果：
  - post-cancel `replace` request 在 pure `future_target` 上，`target_lookup_status` 已稳定冻结为 `future_target`
  - post-cancel `modify` request 在 pure `future_target` 上，`target_lookup_status` 已稳定冻结为 `future_target`
  - pure `future_target` 现已具备 `cancel / replace / modify` 三类 control action 的 fixed parity evidence
- 下一步建议：
  - 继续保持 `Phase 4` deferred
  - 如继续补 fixed shadow，优先 terminal lineage 后更高阶的 multi-branch crossover，或超出当前 pure `future / missing / unsupported` 闭环之外的 target-kind × action blind spot，而不是重复已冻结的局部 action 组合
