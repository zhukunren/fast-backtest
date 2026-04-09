# Engine V2 shadow terminal target-crossover blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-10
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中继续补 terminal lineage 之后的 target-resolution crossover coverage，优先冻结 `unsupported > future` 与 `future > incompatible` 这两段 precedence 不会只停留在分类代码里

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_KIND_PLAN_2026-04-10.md` 完成并提交后，fixed shadow suite 已有：

- `case_count = 38`
- `expected_parity_verified = 30`
- `intentional_divergence_verified = 8`
- 已覆盖 `27` 类最小 parity blind-spot slice

最近三轮已经把 terminal target-resolution 的三层关键边界冻结出来：

1. target-boundary：`inactive_target` 不再只在单一 action 上有局部证据
2. target-precedence：`future_target` / `incompatible_target` 不再被过早塌缩成 `inactive_target`
3. target-kind：`missing_target` / `unsupported_target` 不再只停留在 runtime contract 文本里

但当前 fixed shadow 仍然缺一层更深的证据：**当多个 target kind 条件同时成立时，究竟哪一个 precedence 应该先赢。**

当前分类顺序已经在代码里明确写成：

1. `missing_target`
2. `unsupported_target`
3. `future_target`
4. `incompatible_target`
5. `inactive_target`

可问题是，fixed shadow 还没有冻结“同时命中两层条件”的 crossover 证据，尤其还差两段高收益边界：

1. `unsupported_target` 是否真的优先于 `future_target`
2. `future_target` 是否真的优先于 `incompatible_target`

如果这两段还没有 fixed parity evidence，那么当前 terminal target-resolution 仍然更像“分类函数看起来合理”，而不是“replace-gate 已冻结 precedence crossover”。

---

## 2. 目标

**把 fixed shadow 再扩 2 个 expected-parity cases，补齐 terminal target-resolution 中两段高收益 crossover precedence。**

本轮完成后应做到：

1. 新增 2 个 `expected_parity` shadow cases：
   - `legacy_next_open_gtc_post_cancel_future_unsupported_target_cancel_rejected_parity`
   - `legacy_next_open_gtc_post_cancel_future_incompatible_target_replace_rejected_parity`
2. fixed shadow suite 从 `38` 个 case 扩到 `40` 个 case
3. `expected_parity_verified` 从 `30` 增到 `32`
4. parity blind-spot slice 从 `27` 类增到 `29` 类
5. fixed shadow 不只冻结单点 target kind，也冻结两段 crossover precedence：
   - `unsupported_target > future_target`
   - `future_target > incompatible_target`

---

## 3. 本轮范围

### 3.1 要做

1. 新增 `future + unsupported` crossover 的 post-cancel `cancel` rejected parity case
2. 新增 `future + incompatible` crossover 的 post-cancel `replace` rejected parity case
3. 更新 fixed shadow registry / manifest contract / 覆盖计数 / CLI tests
4. 优先复用现有 target classification helper，不新增 bridge 层通用 precedence engine
5. 更新 V2 文档索引、replace-gate assessment、next-step sequence 与 standalone plan 的进度快照

### 3.2 不做

- 不重开 `Phase 4 forced-closeout / house-rule`
- 不把 target matrix 一次性扩成全排列
- 不顺手扩主项目入口
- 不把 repo-local V1 bridge 重构成通用 target-resolution framework
- 不继续补已经冻结完的单点 `missing / unsupported / future / incompatible / inactive`

---

## 4. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_CROSSOVER_PLAN_2026-04-10.md`
4. `projects/engine_v2/docs/README.md`
5. `projects/engine_v2/README.md`
6. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
7. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
8. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
9. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
10. `docs/README.md`

---

## 5. 分步计划

### Step 1 - 文档落盘并锁定 crossover blind spot

- 新建本实施文档
- 明确本轮只补两段 precedence crossover：
  - `unsupported > future`
  - `future > incompatible`
- 先更新文档索引，再进入代码改动

### Step 2 - 扩 fixed shadow cases

- 新增 2 个 expected-parity cases
- 保持 case 结构最小化，只引入必要的 future/unsupported 或 future/incompatible 叠加条件
- 优先证明 precedence，而不是顺手引入更多 portfolio/runtime 噪声

### Step 3 - 收口测试合同

- 更新 registry、suite manifest summary、coverage axis counts
- 为两个新 case 各自补 CLI-level assertions

### Step 4 - 验证、回写与提交

- 跑 fixed shadow targeted tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回填实际结果、风险与下一步建议
- 完成后提交保存，再进入下一轮主线

---

## 6. 实施进度

- [x] Step 1 已完成：本轮 blind spot 已定义为 terminal precedence crossover coverage
- [x] Step 2 已完成：新增 2 个 parity cases，并保持 case 结构最小化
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
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_crossover
```

通过门槛：

- 新增 2 个 terminal crossover parity case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过
- 无非预期旧 case 回归

---

## 8. 风险与遗留项

1. 本轮即使补齐两段 precedence crossover，也不代表 terminal target matrix 的更深组合已经完成
2. 如果这轮不需要新增 bridge helper，只能说明当前最小 classification helper 已足够，不代表 repo-local bridge 已演化为通用 target-resolution framework
3. fixed shadow 仍只是 fixed evidence，不是 runtime-scale coverage

---

## 9. 完成判定

完成必须同时满足：

1. 2 个新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `40` / `32` / `8`
3. CLI shadow / V2 tests / doc-contract tests 均通过
4. 本文档已回填实际结果、风险与下一步建议
5. 本轮改动已提交保存

---

## 10. 完成后回填区

### 10.1 实际新增 case

本轮实际新增 2 个 `expected_parity` cases：

1. `legacy_next_open_gtc_post_cancel_future_unsupported_target_cancel_rejected_parity`
2. `legacy_next_open_gtc_post_cancel_future_incompatible_target_replace_rejected_parity`

对应冻结的 crossover precedence 为：

- `unsupported_target > future_target`
- `future_target > incompatible_target`

### 10.2 bridge helper 结果

本轮没有继续扩 repo-local V1 bridge helper。

原因是上一轮已完成的最小 target classification helper 已经足够承载：

- `missing_target`
- `unsupported_target`
- `future_target`
- `incompatible_target`
- `inactive_target`

本轮收益主要来自 **crossover precedence evidence** 落盘，而不是 bridge 层继续膨胀。

### 10.3 实际验证结果

已完成并通过：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_crossover
```

实际结果：

- `projects/engine_v2/tests/test_cli_shadow.py -q` -> `50 passed`
- `projects/engine_v2/tests -q` -> `212 passed`
- `tests/test_documentation_contracts.py -q` -> `3 passed`
- full CLI `v2_shadow` suite -> `40` 个 case 全部 `unexpected_diffs=0`
- 临时目录 `projects/engine_v2/.tmp_shadow_terminal_target_crossover` 已清理

### 10.4 实际收口结果

suite manifest 实际已更新为：

- `case_count = 40`
- `expected_parity_verified = 32`
- `intentional_divergence_verified = 8`
- parity blind-spot slice = `29`

这意味着 fixed shadow 现在不只冻结单点 target kind，也开始冻结 target-resolution 中最关键的 crossover precedence。

### 10.5 下一步建议

下一轮不应重复补已经冻结的两段 precedence；更高收益的方向应转向：

1. 更深的三段式 multi-branch crossover，而不是只补两两 precedence
2. 尤其是 `missing / unsupported / future / incompatible` 在同一 terminal branch 上的更复杂叠加
3. 继续保持 `Phase 4 forced-closeout / house-rule` deferred
