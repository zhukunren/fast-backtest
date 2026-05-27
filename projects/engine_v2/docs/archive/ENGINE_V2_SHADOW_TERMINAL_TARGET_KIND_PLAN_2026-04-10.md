# Engine V2 shadow terminal target-kind blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-10
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中继续补 terminal lineage 之后的 target-kind coverage，优先冻结 `missing_target` 与 `unsupported_target` 不会在 post-cancel 场景下缺席固定证据

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_PRECEDENCE_PLAN_2026-04-09.md` 完成并提交后，fixed shadow suite 已有：

- `case_count = 36`
- `expected_parity_verified = 28`
- `intentional_divergence_verified = 8`
- 已覆盖 `25` 类最小 parity blind-spot slice

最近两轮已经把 terminal target-resolution 的两层关键边界冻结出来：

- inactive-target boundary：post-cancel `cancel / modify / replace` 都不再停留在 action-centric 局部证据
- target-precedence boundary：`future_target` / `incompatible_target` 不再被过早塌缩成 `inactive_target`

但当前 fixed shadow 的 terminal target-resolution 仍然不完整，因为 target kind 还差两类没有固定证据：

1. `missing_target`
2. `unsupported_target`

这会留下两个问题：

1. 当前看起来像 terminal branch 之后只在“存在 target 的情况下”才有较完整的 target-resolution 证据
2. `missing / unsupported / future / incompatible / inactive` 五类 target kind 里，只有前两类还停留在 runtime contract 层，没有 fixed shadow parity evidence

因此下一轮收益最高的 supporting line，不是继续扩更深组合，而是先把 target kind coverage 补齐，让 terminal branch 之后的 target-resolution 基本分类闭环。

---

## 2. 目标

**把 fixed shadow 再扩 2 个 expected-parity cases，补齐 terminal target-kind coverage 中的 `missing_target` 与 `unsupported_target`。**

本轮完成后应做到：

1. 新增 2 个 `expected_parity` shadow cases：
   - `legacy_next_open_gtc_post_cancel_missing_target_cancel_rejected_parity`
   - `legacy_next_open_gtc_post_cancel_unsupported_target_cancel_rejected_parity`
2. fixed shadow suite 从 `36` 个 case 扩到 `38` 个 case
3. `expected_parity_verified` 从 `28` 增到 `30`
4. parity blind-spot slice 从 `25` 类增到 `27` 类
5. fixed shadow 对 terminal target kind 的最小固定证据至少补齐到：
   - `missing_target`
   - `unsupported_target`
   - `future_target`
   - `incompatible_target`
   - `inactive_target`

---

## 3. 本轮范围

### 3.1 要做

1. 新增 `post-cancel missing-target cancel rejected` parity case
2. 新增 `post-cancel unsupported-target cancel rejected` parity case
3. 更新 fixed shadow registry / manifest contract / 覆盖计数 / CLI tests
4. 如无必要，不再扩 repo-local V1 bridge helper；优先复用上一轮的 target classification helper
5. 更新 V2 文档索引、replace-gate assessment、next-step sequence 与 standalone plan 的进度快照

### 3.2 不做

- 不重开 `Phase 4 forced-closeout / house-rule`
- 不扩完整 target matrix 的更深 multi-branch 组合
- 不顺手扩主项目入口
- 不把 fixed shadow 放大成 runtime-scale coverage
- 不把 repo-local V1 bridge 重构成通用 target-resolution engine

---

## 4. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_KIND_PLAN_2026-04-10.md`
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
- 明确本轮只补 terminal `missing / unsupported` target kind coverage
- 先更新文档索引，再进入代码改动

### Step 2 - 扩 fixed shadow cases

- 新增 2 个 expected-parity cases
- 优先复用现有 target classification helper，不扩大 bridge 边界
- 保持 case 结构最小化，避免一次性混入多余 crossover

### Step 3 - 收口测试合同

- 更新 registry、suite manifest summary、coverage axis counts
- 为两个新 case 各自补 CLI-level assertions

### Step 4 - 验证、回写与提交

- 跑 fixed shadow targeted tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回填实际结果、风险与下一步建议
- 完成后提交保存，再进入下一轮主线

---

## 6. 实施进度

- [x] Step 1 已完成：本轮 blind spot 已定义为 terminal `missing / unsupported` target kind coverage
- [x] Step 2 已完成：新增 2 个 parity cases，并复用上一轮 target classification helper
- [x] Step 3 已完成：suite contract / coverage counts / CLI tests 已同步更新
- [x] Step 4 已完成：验证已通过，文档已回写，改动已准备提交保存

---

## 7. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_kind
```

通过门槛：

- 新增 2 个 terminal target-kind parity case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过
- 无非预期旧 case 回归

---

## 8. 风险与遗留项

1. 本轮即使补齐 `missing / unsupported` evidence，也不代表 terminal target matrix 的更深 crossover 已完成
2. 如果这轮不需要新增 bridge helper，只能说明当前最小 classification helper 已足够，不代表 repo-local bridge 已演化为通用 target-resolution framework
3. fixed shadow 仍只是 fixed evidence，不是 runtime-scale coverage

---

## 9. 完成判定

完成必须同时满足：

1. 2 个新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `38` / `30` / `8`
3. CLI shadow / V2 tests / doc-contract tests 均通过
4. 本文档已回填实际结果、风险与下一步建议
5. 本轮改动已提交保存

---

## 10. 完成后回填区

### 10.1 实际新增 case

本轮实际新增 2 个 `expected_parity` cases：

1. `legacy_next_open_gtc_post_cancel_missing_target_cancel_rejected_parity`
2. `legacy_next_open_gtc_post_cancel_unsupported_target_cancel_rejected_parity`

对应冻结的 target kind 为：

- `missing_target`
- `unsupported_target`

### 10.2 bridge helper 结果

本轮没有继续扩 repo-local V1 bridge helper。

原因是上一轮引入的最小 target classification helper 已经足够覆盖：

- `missing_target`
- `unsupported_target`
- `future_target`
- `incompatible_target`
- `inactive_target`

因此这轮的收益主要来自 fixed shadow evidence 扩充，而不是 bridge 结构继续膨胀。

### 10.3 实际验证结果

已完成并通过：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_kind
```

实际结果：

- `projects/engine_v2/tests/test_cli_shadow.py -q` -> `48 passed`
- `projects/engine_v2/tests -q` -> `210 passed`
- `tests/test_documentation_contracts.py -q` -> `3 passed`
- full CLI `v2_shadow` suite -> `38` 个 case 全部 `unexpected_diffs=0`
- 临时目录 `projects/engine_v2/.tmp_shadow_terminal_target_kind` 已清理

### 10.4 实际收口结果

suite manifest 实际已更新为：

- `case_count = 38`
- `expected_parity_verified = 30`
- `intentional_divergence_verified = 8`
- parity blind-spot slice = `27`

terminal target kind 的最小固定证据现已覆盖：

- `missing_target`
- `unsupported_target`
- `future_target`
- `incompatible_target`
- `inactive_target`

### 10.5 下一步建议

下一轮不应回退去重复补已经冻结的 target kind；更高收益的方向应转向：

1. 更深的 `missing / unsupported` crossover，而不是只补单点 target kind
2. 更复杂的 multi-branch `future / incompatible` crossover
3. 继续保持 `Phase 4 forced-closeout / house-rule` deferred
