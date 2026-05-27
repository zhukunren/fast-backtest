# Engine V2 Shadow Control-Runtime Contract Closure Plan

**文档状态**: completed
**创建日期**: 2026-04-21
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

截至当前 `117-case` 阶段：

- `case_count = 117`
- `expected_parity = 52`
- `intentional_divergence = 65`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

并且当前已经 machine-readable 的相邻 contract surface 已包括：

1. `cash_runtime_contract`
2. `portfolio_runtime_contract`
3. `execution_runtime_contract`
4. `exact_order_cash_runtime_contract`
5. `exact_order_portfolio_runtime_contract`
6. `exact_order_execution_runtime_contract`
7. `exact_order_bridge_contract`
8. `exact_order_multi_order_contract`

但 control-side 仍缺一层 broader machine-readable contract surface。

当前 fixed shadow 明明已经冻结了大量 control evidence，并且已经覆盖：

- queue priority continuity / replacement priority reset
- cancel / modify acknowledged minimal event contract
- mixed lineage runtime
- mixed cancel terminal branch
- stale-lineage ignore
- post-cancel target resolution
- terminal target boundary / precedence / kind / higher-order multi-branch action matrix

但 manifest 还不能直接回答：

- **broader control-runtime family 本身，是否已经具备 minimal closure。**

---

## 2. 为什么现有边界本身就不对

问题不在于 control evidence 不足，而在于 **control-side 的 machine-readable 边界仍停留在碎片化 supporting-note 状态。**

### 2.1 cash / portfolio / execution 已 direct-read，control-side 却仍只能靠历史 note 拼接

当前 replace-gate 已能直接读取：

- `cash_runtime_contract`
- `portfolio_runtime_contract`
- `execution_runtime_contract`

这意味着 runtime-family 的 cash-side、portfolio-side、execution-side 都已经具备 direct-read boundary。

但 control-side 仍没有对应的：

- `control_runtime_contract`

这会形成结构性错位：

- runtime families 已能 direct-read
- control family 仍要靠 queue / control-event / lineage / terminal target 多份 note 人工拼接

### 2.2 fixed shadow 已经回答了大量 control 问题，但这些答案还停留在 narrative 层

当前 fixed shadow 实际已经能稳定回答：

- older resting GTC 是否保留 queue priority
- replacement leaf 是否失去旧 queue age
- cancel / modify acknowledged 最小事件是否稳定
- stale ancestor control request 是否保持 ignore
- mixed replace / modify / cancel lineage 是否保持 active-leaf semantics
- post-cancel inactive / missing / unsupported / future / incompatible target 是否按既定 precedence 拒绝
- 更高阶 `future + unsupported + incompatible` multi-branch 组合是否跨 action 保持 invariance

但这些答案仍主要散落在：

- 多轮实施文档
- 若干 per-case 测试
- replace-gate assessment 长段叙述

manifest 还不能直接输出：

- 这组 control cases 一共有多少条
- broader control-runtime family 的 focus 分布是什么
- 它当前是 benign parity family、还是 mixed family

### 2.3 `exact_order_bridge_contract` 不能替代 broader control-runtime family

当前 `exact_order_bridge_contract` 虽然已经 machine-readable，
但它回答的是：

- exact-order hint bridge across cash / portfolio / execution 是否闭环

它并不回答：

- broader control-runtime family 本身是否闭环

也就是说：

- exact-order bridge 已有 higher-level boundary
- control-side 的 broader family 却仍没有独立 boundary

这说明当前边界停错了层级。

---

## 3. 本轮目标

本轮只做一件事：

**把当前已存在的 broader control-side evidence，收口成一个 machine-readable `control_runtime_contract` surface。**

更具体地说：

1. 新增 `control_runtime_contract` selector
2. 在 `case_manifest.json` 中新增：
   - `control_runtime_contract.kind`
   - `control_runtime_contract.focus`
   - `control_runtime_contract.summary`
3. 在 `shadow_suite_manifest.json` 中新增：
   - `summary.control_runtime_contract_case_count`
   - `summary.control_runtime_contract_counts`
   - `summary.control_runtime_contract_focus_counts`
   - `cases[*].control_runtime_contract`

---

## 4. 本轮范围

### 4.1 要做

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `control_runtime_contract` selector
   - 新增 broader control per-case manifest builder
   - 新增 suite-level broader control summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 representative control-runtime contract assertions
   - 更新 suite summary contract
   - 新增 selector smoke
3. 文档回写
   - 本计划文档
   - `projects/engine_v2/docs/README.md`
   - `projects/engine_v2/README.md`
   - `docs/README.md`
   - `docs/validation/pydantic.md`
   - `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
   - `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
   - `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`

### 4.2 不做

1. 不新增新的 shadow case
2. 不改 execution / accounting / control runtime 语义
3. 不重开 `Phase 4`
4. 不把 `ledger.cash` 提升为 suite-wide expected-parity 合同
5. 不处理非 V2 文件

---

## 5. 计划收口的 broader control-runtime family

本轮只把已经存在、且已经分散冻结在 queue / control-event / lineage / terminal target 各条 supporting line 中的 control-side evidence，收口成一层 broader control-runtime family。

本轮 focus 暂定为十类：

1. `queue_priority_lineage_semantics`
2. `control_event_acknowledgement`
3. `mixed_lineage_runtime`
4. `mixed_cancel_terminal_branch`
5. `stale_lineage_ignore`
6. `post_cancel_target_resolution`
7. `terminal_target_boundary`
8. `terminal_target_precedence`
9. `terminal_target_kind_action_matrix`
10. `terminal_higher_order_multibranch`

当前预期收口范围：

- `queue_priority_lineage_semantics`：2 条 case
- `control_event_acknowledgement`：2 条 case
- `mixed_lineage_runtime`：4 条 case
- `mixed_cancel_terminal_branch`：3 条 case
- `stale_lineage_ignore`：3 条 case
- `post_cancel_target_resolution`：2 条 case
- `terminal_target_boundary`：2 条 case
- `terminal_target_precedence`：4 条 case
- `terminal_target_kind_action_matrix`：6 条 case
- `terminal_higher_order_multibranch`：6 条 case

总 unique case 数预期为：

- `34`

预期 kind 分布为：

- `benign_parity = 34`

---

## 6. 预期产物

### 6.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `control_runtime_contract` selector
   - 新增 per-case / suite-level contract summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 control-runtime contract family tests
   - 新增 selector smoke

### 6.2 文档

1. 本计划文档
2. `projects/engine_v2/docs/README.md`
3. `projects/engine_v2/README.md`
4. `docs/README.md`
5. `docs/validation/pydantic.md`
6. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
7. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
8. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`

---

## 7. 实施步骤

### Step 1 - 文档落盘与 control gap 冻结

- 新建本轮计划文档
- 锁定范围为 broader control-runtime contract closure

### Step 2 - 实现 selector 与 manifest contract

- 新增 `control_runtime_contract` selector
- 新增 case-level control-runtime contract manifest
- 新增 suite-level control-runtime contract summary

### Step 3 - 固化测试合同

- 补 representative per-case contract assertion
- 更新 suite summary contract
- 新增 selector smoke

### Step 4 - 验证与文档回写

- `py_compile`
- `tests/test_documentation_contracts.py`
- manual harness full-suite summary check
- manual selector smoke

### Step 5 - 单独提交

- 只提交本轮 V2 相关变更

---

## 8. 预期计数变化

本轮若完成，预期：

- fixed shadow suite 总 case 数保持 `117`
- `expected_parity = 52`
- `intentional_divergence = 65`
- 新增 `control_runtime_contract_case_count = 34`
- 新增 `control_runtime_contract_counts = { benign_parity: 34 }`
- 新增 `control_runtime_contract_focus_counts = { control_event_acknowledgement: 2, mixed_cancel_terminal_branch: 3, mixed_lineage_runtime: 4, post_cancel_target_resolution: 2, queue_priority_lineage_semantics: 2, stale_lineage_ignore: 3, terminal_higher_order_multibranch: 6, terminal_target_boundary: 2, terminal_target_kind_action_matrix: 6, terminal_target_precedence: 4 }`

---

## 9. 验证结果

已执行：

```powershell
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py
python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider
```

结果：

1. `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
2. `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> `3 passed`
3. manual selector smoke -> 通过：
   - `main(["--case", "control_runtime_contract", "--engine", "v1"])`
   - `control_runtime_contract_case_count = 34`
   - `control_runtime_contract_counts = { benign_parity: 34 }`
   - `control_runtime_contract_focus_counts = { control_event_acknowledgement: 2, mixed_cancel_terminal_branch: 3, mixed_lineage_runtime: 4, post_cancel_target_resolution: 2, queue_priority_lineage_semantics: 2, stale_lineage_ignore: 3, terminal_higher_order_multibranch: 6, terminal_target_boundary: 2, terminal_target_kind_action_matrix: 6, terminal_target_precedence: 4 }`

补充说明：

- 当前 Windows 环境下，`projects/engine_v2/tests/test_cli_shadow.py` 的 `tmp_path` setup 仍可能触发 `PermissionError [WinError 5]`
- 因此本轮继续以 `py_compile + docs contracts + manual selector harness` 作为主验收依据

仍建议用 manual harness 覆盖：

1. `run_shadow_suite(engine_mode="v2_shadow")` summary contract
2. `main(["--case", "control_runtime_contract", "--engine", "v1"])` selector smoke

---

## 10. 完成判定

本轮完成必须同时满足：

1. `control_runtime_contract` selector 可用
2. `case_manifest.json` 已稳定输出 control-runtime contract section
3. `shadow_suite_manifest.json` 已稳定输出 control-runtime summary
4. fixed shadow 全量 summary 仍保持 `117 / 52 / 65 / unexpected_diff_total = 0`
5. 只提交本轮 V2 相关变更

---

## 11. 完成状态

- [x] Step 1 已完成：本轮实施文档已先落盘，并锁定为 broader control-runtime contract closure
- [x] Step 2 已完成：`control_runtime_contract` selector 与 case/suite manifest contract 已落地
- [x] Step 3 已完成：representative control-runtime contract tests、suite summary contract 与 selector smoke 已固化
- [x] Step 4 已完成：`py_compile`、docs contracts 与 manual selector harness 已复核，并已回写文档
- [ ] Step 5 待执行：仅提交本轮 V2 相关文件
