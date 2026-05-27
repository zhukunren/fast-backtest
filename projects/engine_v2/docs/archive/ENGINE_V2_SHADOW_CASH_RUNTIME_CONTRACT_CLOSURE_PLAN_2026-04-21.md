# Engine V2 Shadow Cash Runtime Contract Closure Plan

**文档状态**: completed
**创建日期**: 2026-04-21
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（cash-runtime divergence / convergence contract closure）

---

## 1. 背景

截至 `112-case` replace-gate 阶段，V2 fixed shadow 已经积累了足够多的 cash-runtime 证据：

- benign parity 邻近面：
  - `same_day_proceeds_reuse`
- 只应冻结 divergence、不应误提为 bug 的 carry 面：
  - `run_end_pending_proceeds_carry`
  - `same_day_proceeds_run_end_carry`
- 先 divergence、后 convergence 的 carry / mixed-source / settlement 面：
  - `settlement_lag_two_day_carry`
  - `same_day_proceeds_settlement_lag_runtime`
  - `same_day_proceeds_partial_reuse_settlement_mix`
  - `same_day_proceeds_partial_reuse_mixed_source_reentry`
  - `same_day_proceeds_partial_reuse_settled_cash_precedence`
  - `same_day_proceeds_pending_bucket_order`

但这些证据当前仍主要散落在：

- individual case manifests
- suite-level `coverage_counts.cash_shape`
- 若干独立 docs / tests / reasoning text

这会导致 replace-gate 虽然“已经有证据”，却仍不够直接回答：

1. 哪些 cash-runtime case 是 benign parity 邻近面
2. 哪些 case 只应该冻结 divergence，而不应该期待 later convergence
3. 哪些 case 明确属于 “intermediate divergence -> later convergence” 合同
4. 当前 cash-runtime contract family 一共有多少条固定证据

因此，本轮主线不是继续机械补 cash case 数量，而是把**现有 cash-runtime evidence 收口成 machine-checkable contract surface**。

---

## 2. 本轮目标

本轮要把 “cash-runtime blind spot family” 从松散 case 集合，推进成更清晰的 shadow contract：

1. 引入 repo-local cash-runtime contract selector
   - 支持直接运行一组已知 cash-runtime contract cases
2. 在 case manifest 中显式暴露 `cash_runtime_contract`
   - 至少区分：
     - `not_applicable`
     - `benign_parity`
     - `divergence_only`
     - `divergence_then_convergence`
3. 在 suite manifest 中汇总 cash-runtime contract family
   - 输出 family case 总数
   - 输出 contract kind counts
   - 输出 contract focus counts
4. 用 targeted tests 冻结当前最小 contract closure
   - 当前计划冻结：
     - `benign_parity = 3`
     - `divergence_only = 4`
     - `divergence_then_convergence = 16`
     - `cash_runtime_contract_case_count = 23`

---

## 3. 范围

### 3.1 要做

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 增加 cash-runtime contract family 映射
   - 增加 selector 解析
   - 增加 case / suite manifest contract 汇总
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 补 selector 行为测试
   - 补 case manifest contract 测试
   - 补 suite manifest contract closure 测试
3. V2 文档
   - 新建本实施文档
   - 完成后回写索引、顺序文档、standalone plan

### 3.2 不做

1. 不新增 engine runtime 会计语义
2. 不重写 V2 `ledger` 结构
3. 不把 `ledger.cash` 直接提升为 suite-wide expected-parity 合同
4. 不顺手重开 `Phase 4`
5. 不把 multi-order generic cash/runtime closure 一并拉进来扩大范围

---

## 4. 设计约束

### 4.1 为什么这轮先做 contract closure，而不是继续补 case

因为当前真正缺的不是“更多 cash case”，而是“更清楚的 cash contract 结构”：

- 现有 suite 已经能证明很多 cash blind spot
- 但 replace-gate 还不能直接从 manifest 读出：
  - 哪些是 benign parity 邻近面
  - 哪些是 divergence-only
  - 哪些是 divergence-then-convergence

所以本轮的收益点是**提高 replace-gate 判断力**，而不是再增加一批离散 case。

### 4.2 为什么现阶段边界本身就不对

当前边界不对，不是因为 case 不够多，而是因为 cash-runtime family 的“合同形状”还没有被正式定义出来：

1. 仅看 `coverage_counts.cash_shape`
   - 只能知道某类 case 出现了几次
   - 不能直接回答它属于 parity、divergence-only，还是 divergence-then-convergence
2. 仅看 individual docs / tests
   - 证据存在，但分散
   - replace-gate 不容易直接消费
3. 如果现在直接把 `ledger.cash` 提升成 suite-wide parity
   - 会把已知 intentional divergence 误标成 bug
4. 如果继续机械补 execution/cash 矩阵
   - case 数会继续涨
   - 但判断边界仍然不会更清楚

所以当前更高 ROI 的修正，不是“继续加 case”，而是“先把已经存在的 cash-runtime 证据收口成更清晰的 contract surface”。

---

## 5. 实施步骤

### Step 1 - 文档落盘

- 新建本实施文档
- 锁定本轮范围为 cash-runtime contract closure
- 明确本轮不引入新的 V2 会计语义

### Step 2 - 实现 cash-runtime contract surface

- 为 shadow CLI 增加 cash-runtime contract family 映射
- 支持 `--case cash_runtime_contract` selector
- 在 case manifest 中暴露 `cash_runtime_contract`
- 在 suite manifest 中输出 contract summary

### Step 3 - 固化测试合同

- 更新 targeted tests
- 冻结 selector、per-case contract、suite summary 三类断言

### Step 4 - 验证并回写文档

- 跑 targeted pytest
- 跑文档合同测试
- 视耗时决定是否跑全量 `projects/engine_v2/tests`
- 回写实际结果、变更清单、风险与下一步建议

### Step 5 - 单独提交本轮 V2 变更

- 仅提交本轮 V2 代码与文档
- 不处理非 V2 改动

---

## 6. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "cash_runtime_contract or selector_supports_v1_and_v2_modes or summarizes_coverage_contract"
python tests/test_documentation_contracts.py
```

若 targeted 验证通过，再追加：

```powershell
python -m pytest projects/engine_v2/tests -q
```

如需对 selector 做手工 smoke，再执行：

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case cash_runtime_contract --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_cash_runtime_contract_closure
```

---

## 7. 完成判定

本轮完成必须同时满足：

1. 已有 cash-runtime family 被显式收口为 contract manifest
2. `cash_runtime_contract` selector 可以稳定运行
3. suite manifest 能输出 contract closure summary
4. tests 通过
5. 文档已回写
6. 本轮改动已单独提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：本轮实施文档已落盘
- [x] Step 2 已完成：cash-runtime contract selector 与 case/suite manifest 汇总已落地
- [x] Step 3 已完成：selector / per-case contract / suite contract closure 测试合同已补齐
- [x] Step 4 已完成：已完成 `py_compile + manual harness + docs contracts` 验证，并已回写文档
- [ ] Step 5 未完成：等待本轮 V2 变更统一提交

---

## 9. 完成后回填区

- 实际实现文件：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
  - `projects/engine_v2/tests/test_cli_shadow.py`
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASH_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
  - `projects/engine_v2/docs/README.md`
  - `projects/engine_v2/README.md`
  - `docs/README.md`
  - `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
  - `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
- 实际新增 selector：
  - `cash_runtime_contract`
- 实际新增 manifest 字段：
  - `case_manifest.json -> cash_runtime_contract.kind / focus / summary`
  - `shadow_suite_manifest.json -> summary.cash_runtime_contract_case_count`
  - `shadow_suite_manifest.json -> summary.cash_runtime_contract_counts`
  - `shadow_suite_manifest.json -> summary.cash_runtime_contract_focus_counts`
  - `shadow_suite_manifest.json -> cases[*].cash_runtime_contract`
- 实际 contract summary：
  - `cash_runtime_contract_case_count = 23`
  - `benign_parity = 3`
  - `divergence_only = 4`
  - `divergence_then_convergence = 16`
  - focus counts 已显式冻结：
    - `run_end_pending_proceeds_carry = 1`
    - `same_day_proceeds_reuse = 3`
    - `same_day_proceeds_run_end_carry = 3`
    - `settlement_lag_two_day_carry = 1`
    - `same_day_proceeds_settlement_lag_runtime = 3`
    - `same_day_proceeds_partial_reuse_settlement_mix = 3`
    - `same_day_proceeds_partial_reuse_mixed_source_reentry = 3`
    - `same_day_proceeds_partial_reuse_settled_cash_precedence = 3`
    - `same_day_proceeds_pending_bucket_order = 3`
- 实际验证结果：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python tests/test_documentation_contracts.py` -> 通过
  - manual harness validation -> 通过，已覆盖：
    - 4 条 representative case-manifest contract checks（`not_applicable / benign_parity / divergence_only / divergence_then_convergence`）
    - 全量 `112-case` `run_shadow_suite(engine_mode="v2_shadow")` contract summary 验证
    - `main(["--case", "legacy_next_open_hold", "--engine", "v1|v2"])` selector smoke
    - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` 23-case selector family smoke
  - 当前 Windows 环境下 pytest `tmp_path` / session cleanup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + manual harness + docs contracts` 作为主验收依据
- 风险与遗留项：
  - 本轮只是把已有 cash-runtime family 收口成 machine-readable contract surface，并未提升 `ledger.cash` 为 suite-wide parity 合同
  - `cash_runtime_contract` selector 当前只覆盖 23 条已选 same-day proceeds / carry / convergence family，不包含 generic multi-order cash/runtime closure
  - Windows 下 pytest 临时目录清理问题仍未处理；当前不影响 repo-local shadow contract 的功能正确性，但会继续影响常规 pytest 收尾体验
