# Engine V2 shadow ledger-cash policy decision freeze plan

**文档状态**: completed
**创建日期**: 2026-04-24
**适用范围**: `projects/engine_v2/` 独立子项目
**主线主题**: 在 fixed-boundary / non-CLI adapter contract 已冻结后，继续把 `suite_wide_ledger_cash_policy_decided` 推进成 machine-readable policy decision contract

---

## 1. 背景

截至 2026-04-24，V2 这条 gate-focused supporting line 已完成：

- `replace_gate / adapter_gate / rollout_gate` 三层 maturity judgment 已拆开；
- `adapter_gate / rollout_gate` 已从 blocker-only 结构推进到 machine-readable checklist；
- `adapter_input_contract_frozen` / `adapter_output_contract_frozen` / `adapter_consumer_boundary_frozen` / `adapter_invocation_ownership_frozen` 四条 non-CLI adapter gap 已都具备 machine-readable evidence；
- `fixed_shadow_only_boundary_lifted` 也已具备 machine-readable fixed-boundary evidence。

当前 `adapter_gate` 剩余 checklist 里，唯一仍是 `deferred` 且尚未具备稳定 policy evidence 的项，就是 `suite_wide_ledger_cash_policy_decided`。

它之所以是高 ROI 主线，不是因为要马上把 `ledger.cash` 提升为 suite-wide parity，而是因为：

1. 当前文案虽然说明了“继续 deferred”，但还不能 machine-readably 表达“为什么 deferred”；
2. 当前已有 `cash_runtime_contract` / `portfolio_runtime_contract` / `ledger_runtime_contract` 三层 contract surface，但还没有把“这些 contract 只支持 contract-scoped closure，不支持全局 `ledger.cash` parity”明确冻结成 policy decision；
3. 如果没有这层 policy evidence，后续 adapter-facing 讨论仍容易把“已有 ledger-runtime closure”误读成“已经可以把 intermediate ledger rows 全部当成 parity contract”。

---

## 2. 目标

本轮要完成：

1. 把 `suite_wide_ledger_cash_policy_decided` 从一条 `deferred` checklist，推进成带 machine-readable evidence 的 policy decision item；
2. 显式冻结当前对 suite-wide `ledger.cash` 的结论不是“未知”，而是“刻意继续 deferred”；
3. 显式区分 contract-scoped ledger runtime closure 与 global ledger-cash parity policy；
4. 保持 `adapter_gate = not_ready` 不变，不把 policy freeze 误写成 gate 已打开。

---

## 3. 本轮范围

### 3.1 要做

- 新建本轮计划文档并持续回写进度
- 在 `projects/engine_v2/src/engine_v2/adapters/cli.py` 中补强 `suite_wide_ledger_cash_policy_decided` 的 policy evidence
- 至少显式冻结：
  - 当前 policy decision 仍是 deferred-by-design
  - 当前 relevant contract selector 仍是 `cash_runtime_contract` / `portfolio_runtime_contract` / `ledger_runtime_contract`
  - 当前 `ledger_runtime_contract` 的 case-count / kind distribution
  - 当前存在 intentional divergence 与 divergence-then-convergence intermediate ledger rows，因此不能直接提升成 suite-wide parity
  - 当前 intermediate ledger rows 仍只能按 contract-scoped interpretation 消费
- 更新测试与文档，使这些 policy decision 成为 machine-readable assertion

### 3.2 不做

- 不新增 shadow case
- 不改变 ledger / accounting / funding / settlement 语义
- 不把 `ledger.cash` 提升为 suite-wide expected-parity contract
- 不重开 `Phase 4`
- 不打开 adapter gate 或 rollout gate

---

## 4. 为什么现有边界本身就不对

当前虽然已经有 `suite_wide_ledger_cash_policy_decided` 这条 item，但它的 evidence 仍只有两个 case count，这个边界仍然太粗：

1. 它没有 machine-readably 说明当前决策是“明确继续 deferred”，而不是“还没分析”；
2. 它没有 machine-readably 说明为什么已有 `ledger_runtime_contract` closure 仍不能推导出 suite-wide `ledger.cash` parity；
3. 它没有显式指出 intermediate ledger rows 仍包含 intentional divergence / later convergence path，因此不能直接提升成全局 parity。

这会导致两个问题：

1. 调用方会把“已有 broader ledger-runtime contract”误读成“全局 `ledger.cash` 已经闭环”；
2. 后续 adapter gate 讨论仍然缺少对 `ledger.cash` policy status 的稳定、可消费的 machine-readable 坐标。

所以这轮要修正的，不是 ledger runtime 能力，而是 suite-wide `ledger.cash` policy decision 仍停留在自然语言层的问题。

---

## 5. 涉及文件

- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEDGER_CASH_POLICY_DECISION_PLAN_2026-04-24.md`
- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `docs/validation/pydantic.md`

---

## 6. 分步计划

1. 新建本计划文档，冻结 ledger-cash policy 主线范围
2. 在 CLI gate assessment 中补强 `suite_wide_ledger_cash_policy_decided` 的 policy evidence
3. 回写 full-suite `v2_shadow` 测试断言
4. 更新 README / docs index / assessment / sequence / standalone 总计划
5. 执行验证并回写本文档

---

## 7. 实施进度

- [x] 已创建本轮计划文档
- [x] ledger-cash policy evidence 已实现
- [x] 测试已回写
- [x] 文档已同步
- [x] 验证已执行

---

## 8. 验证记录

已执行：

```powershell
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py
python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider
```

- 结果：
  - `py_compile` 通过
  - `tests/test_documentation_contracts.py` 通过（`4 passed`）

direct harness 已执行：

- full-suite `run_shadow_suite(engine_mode="v2_shadow")`
- partial selector `main(["--case", "cash_runtime_contract", "--engine", "v1"])`

- 实测结果：
  - full-suite `v2_shadow` -> `case_count = 117`
  - `unexpected_diff_total = 0`
  - `stage = replace_gate_ready_adapter_gate_closed`
  - `suite_wide_ledger_cash_policy_decided.status = deferred`
  - `suite_wide_ledger_cash_policy_decided.evidence.policy_decision_status = intentionally_deferred`
  - `suite_wide_ledger_cash_policy_decided.evidence.ledger_runtime_contract_case_count = 35`
  - `suite_wide_ledger_cash_policy_decided.evidence.ledger_runtime_contract_counts = {benign_parity: 8, divergence_only: 5, divergence_then_convergence: 22}`
  - `suite_wide_ledger_cash_policy_decided.evidence.intermediate_ledger_rows_status = contains_intentional_divergence_and_later_convergence`
  - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`，`replace_gate.readiness_items = []`

---

## 9. 风险与遗留项

1. 这轮只把 suite-wide `ledger.cash` policy 从自然语言推进成 machine-readable policy contract，不代表 suite-wide parity 已被打开
2. `fixed_shadow_only_boundary_lifted` 与 non-CLI adapter gap 仍继续保持未打开状态，不在本轮修改范围内
3. Windows `tmp_path` 权限问题仍未处理，targeted `pytest` 仍继续不作为本轮主验收路径

---

## 10. 完成判定

- [x] `suite_wide_ledger_cash_policy_decided` 已具备 machine-readable policy evidence
- [x] full-suite `v2_shadow` 已能稳定回答当前 suite-wide `ledger.cash` 的 policy status
- [x] `adapter_gate` 顶层结论仍保持 `not_ready`
- [x] 文档已回写
- [x] 验证已执行并记录
