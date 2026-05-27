# Engine V2 shadow terminal higher-order multi-branch action-matrix 实施计划

**文档状态**: completed
**创建日期**: 2026-04-10
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中继续补 terminal lineage 之后更高阶 `future + unsupported + incompatible` target-resolution 的 action-matrix coverage，避免三段式 multi-branch evidence 仍只在 `replace` action 上成立

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_FUTURE_TARGET_ACTION_MATRIX_PLAN_2026-04-10.md` 完成并提交后，fixed shadow suite 已有：

- `case_count = 48`
- `expected_parity_verified = 40`
- `intentional_divergence_verified = 8`
- 已覆盖 `37` 类最小 parity blind-spot slice

上一轮已经把 pure `future_target` 的 `cancel / replace / modify` action matrix 收口成闭环。

但 terminal target-resolution 仍有一个更高阶盲点：

1. 三段式 `unsupported_target > future_target > incompatible_target` 当前只有 `replace` action 的 fixed evidence
2. `cancel / modify` action 虽然分别已有：
   - pure `unsupported_target`
   - pure `future_target`
   - `future_target > incompatible_target`
3. 但这仍不足以证明：当三个条件同时出现时，`cancel / modify` 也会和 `replace` 一样稳定落成 `unsupported_target`

如果这层不补齐，当前 fixed shadow 对 multi-branch target-resolution 的理解仍更像：

- “分类顺序看起来是对的，而且 `replace` 上有证据”

而不是：

- “即使进入更高阶 multi-branch 组合，`cancel / replace / modify` 三种 control action 也共享同一个 terminal target-resolution contract”

---

## 2. 为什么这轮优先做它

当前剩余 blind spot 里，这条线收益最高，因为：

1. pure `missing / unsupported / future` action matrix 已闭环，再继续补纯 target-kind 的收益开始下降
2. 更一般的四段式组合还没有足够证据证明值得现在扩状态空间
3. `future + unsupported + incompatible` 是当前已知 target classification helper 的最高阶真实组合；如果这里的 action invariance 没有 fixed evidence，replace-gate 仍可能在 `cancel / modify` 上藏着 action-specific regression

这也说明现有“boundary”不能再按“pure kind / 两两 precedence / 单个 action”去理解。

真正应该冻结的边界是：

- **terminal control-target resolution contract**

它本质上是同一个合同在不同 predicate 组合和 action surface 上的投影，而不是几个彼此独立的小边界。

---

## 3. 目标

**把 fixed shadow 再扩 2 个 expected-parity cases，补齐更高阶 `future + unsupported + incompatible` 在 `cancel / modify` 上的 action-matrix 证据。**

本轮完成后应做到：

1. 新增 2 个 `expected_parity` shadow cases：
   - `legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_parity`
   - `legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_parity`
2. fixed shadow suite 从 `48` 个 case 扩到 `50` 个 case
3. `expected_parity_verified` 从 `40` 增到 `42`
4. parity blind-spot slice 从 `37` 类增到 `39` 类
5. 三段式 `unsupported_target > future_target > incompatible_target` 不再只在 `replace` action 上有 fixed evidence，而是具备 `cancel / replace / modify` 闭环 action invariance

---

## 4. 本轮范围

### 4.1 要做

1. 新增 `post-cancel future-unsupported-incompatible target cancel rejected` parity case
2. 新增 `post-cancel future-unsupported-incompatible target modify rejected` parity case
3. 更新 fixed shadow registry / manifest contract / 覆盖计数 / CLI tests
4. 更新 V2 文档索引、replace-gate assessment、next-step sequence、standalone plan 与 baseline diff 的进度快照
5. 继续保持实现最小化，不新增新的通用 bridge framework

### 4.2 不做

- 不重开 `Phase 4 forced-closeout / house-rule`
- 不扩更一般四段式 target-resolution 组合
- 不补 production runtime 接入
- 不把 repo-local fixed-order V1 bridge 重写成通用 classification engine
- 不重复补已经闭环的 pure `missing / unsupported / future` action matrix

---

## 5. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_HIGHER_ORDER_MULTIBRANCH_ACTION_MATRIX_PLAN_2026-04-10.md`
4. `projects/engine_v2/docs/README.md`
5. `projects/engine_v2/README.md`
6. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
7. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
8. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
9. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
10. `docs/README.md`

---

## 6. 分步计划

### Step 1 - 文档落盘并锁定 blind spot

- 新建本实施文档
- 明确本轮只补三段式 `future + unsupported + incompatible` 在 `cancel / modify` 上的 action-matrix blind spot
- 保持 `Phase 4` 继续 deferred

### Step 2 - 扩 fixed shadow cases

- 新增 2 个 expected-parity cases
- 保持 case 结构最小化，只引入必要的 higher-order multi-branch 条件与 action 变化
- 目标是把 multi-branch action invariance 冻结出来，而不是继续补新的 pure kind

### Step 3 - 收口测试合同

- 更新 registry、suite manifest summary、coverage axis counts
- 为两个新 case 各自补 CLI-level assertions

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回填实际结果、风险与下一步建议
- 完成后提交保存，再进入下一轮主线

---

## 7. 实施进度

- [x] Step 1 已完成：本轮 blind spot 已定义为 higher-order multi-branch action-matrix coverage
- [x] Step 2 已完成：新增 `future + unsupported + incompatible` on `cancel / modify` 两个 parity cases
- [x] Step 3 已完成：suite manifest summary、coverage axis counts 与 CLI assertions 已同步更新到 `50 / 42 / 8 / 39`
- [x] Step 4 已完成：targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite 已验证通过，文档已回写并准备提交保存

---

## 8. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "future_unsupported_incompatible or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_higher_order_multibranch_action_matrix
```

通过门槛：

- 新增 2 个 terminal higher-order multi-branch action-matrix parity case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过
- 无非预期旧 case 回归

---

## 9. 风险与遗留项

1. 本轮即使补齐 `future + unsupported + incompatible` 在 `cancel / modify` 上的 action invariance，也不代表所有 terminal crossover blind spot 已结束
2. 如果这轮仍不需要新增 bridge helper，只能说明当前最小 target classification helper 足以承载更高阶 multi-branch action matrix，不代表 repo-local bridge 已演化为通用 target-resolution framework
3. fixed shadow 仍只是 fixed evidence，不是 runtime-scale coverage

---

## 10. 完成判定

完成必须同时满足：

1. 2 个新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `50` / `42` / `8`
3. CLI shadow / V2 tests / doc-contract tests 均通过
4. 本文档已回填实际结果、风险与下一步建议
5. 本轮改动已提交保存

---

## 11. 完成后回填区

- 实际新增 case：
  - `legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_parity`
  - `legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_parity`
- 是否补了 bridge helper：没有；继续复用现有最小 target classification helper，没有新增通用 target-resolution framework
- suite summary 实际更新为：
  - `case_count = 50`
  - `expected_parity_verified = 42`
  - `intentional_divergence_verified = 8`
  - parity blind-spot slice = `39`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "future_unsupported_incompatible or registry_is_stable or summarizes_coverage_contract"` -> `5 passed, 55 deselected, 120 warnings`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `60 passed, 120 warnings`
  - `python -m pytest projects/engine_v2/tests -q` -> `222 passed, 444 warnings`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_higher_order_multibranch_action_matrix` -> 全 50 个 case `unexpected_diffs=0`，临时输出目录已清理
- 关键冻结结果：
  - post-cancel `cancel` request 在 `future + unsupported + incompatible` target 上，`target_lookup_status` 已稳定冻结为 `unsupported_target`
  - post-cancel `modify` request 在 `future + unsupported + incompatible` target 上，`target_lookup_status` 已稳定冻结为 `unsupported_target`
  - 更高阶三段式 `unsupported_target > future_target > incompatible_target` 现已具备 `cancel / replace / modify` 三类 control action 的 fixed parity evidence
- 下一步建议：
  - 继续保持 `Phase 4` deferred
  - 如继续补 fixed shadow，优先只处理仍有独立增益的 terminal target-resolution blind spot，或开始把 attention 转向更一般 runtime/portfolio surface，而不是重复已闭环的 pure kind 与 higher-order multi-branch action 组合
