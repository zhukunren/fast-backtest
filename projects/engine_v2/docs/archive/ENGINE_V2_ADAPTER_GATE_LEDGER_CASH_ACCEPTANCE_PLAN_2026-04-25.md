# Engine V2 adapter-gate ledger-cash acceptance plan

**文档状态**: completed
**创建日期**: 2026-04-25
**适用范围**: `projects/engine_v2/` 独立子项目
**主线主题**: 在 non-fixed runtime adapter contract 已冻结后，把 suite-wide `ledger.cash` deferred-by-design 从 adapter-gate blocker 修正为 adapter-facing consumer policy，从而打开 adapter gate 但继续关闭 rollout gate

---

## 1. 背景

截至 2026-04-25，上一轮已经完成：

- `RuntimeAdapterRequest / RuntimeAdapterResult / run_runtime_adapter` 已落地；
- `fixed_shadow_only_boundary_lifted = ready`；
- `non_fixed_runtime_surface_contract_frozen = ready`；
- V2 内部 `non_fixed_input_space` 已冻结为 `v2_internal_runtime_adapter_frozen`；
- full-suite `v2_shadow` 仍保持 `117` cases、`unexpected_diff_total = 0`；
- `adapter_gate` 唯一 blocker 已收敛为 `suite_wide_ledger_cash_parity_deferred`。

但这个 blocker 现在语义过强：之前的结论不是“没有 ledger cash policy”，而是“不能把 suite-wide `ledger.cash` 全局提升成 expected-parity contract”。对于 adapter gate 来说，更合理的 contract 是：

- adapter consumers 可以使用 V2 runtime/shadow adapter；
- 但必须按 contract-scoped ledger policy 解读 intermediate ledger rows；
- 不得把 `ledger.cash` 误读成 suite-wide expected-parity field；
- production IO 与 default entrypoint 仍留给 rollout gate。

因此本轮目标不是改变 ledger/accounting 语义，而是把 deferred-by-design 的 ledger cash 结论从“阻止 adapter gate”改为“adapter-facing consumer policy 已冻结”。

---

## 2. 目标

本轮要完成：

1. 将 `suite_wide_ledger_cash_policy_decided` 从 `deferred` 推进为 `ready`；
2. 保留 `global_expected_parity_contract = not_frozen`，但把它标成 adapter consumer caveat，而不是 adapter-gate blocker；
3. 将 `adapter_gate.status` 从 `not_ready` 推进为 `ready`；
4. 将 `adapter_gate.blocking_reasons` 清空；
5. 将 `rollout_gate` 继续保持 `not_ready`，并仍由 production/runtime/default-entrypoint blockers 关闭；
6. 更新 manifest stage，让 full-suite `v2_shadow` 明确处于 adapter-gate ready、rollout-gate closed 的阶段。

---

## 3. 本轮范围

### 3.1 要做

- 更新 `projects/engine_v2/src/engine_v2/adapters/cli.py` 中 gate assessment：
  - `adapter_gate.status = ready`
  - `adapter_gate.blocking_reasons = []`
  - `suite_wide_ledger_cash_policy_decided.status = ready`
  - `suite_wide_ledger_cash_policy_decided.evidence` 增加 adapter-facing policy/caveat 字段
  - `stage = adapter_gate_ready_rollout_gate_closed`
  - rollout gate 不再用 `adapter_gate_not_ready`，改为仅保留 production/default blockers
- 更新 `projects/engine_v2/tests/test_cli_shadow.py` full-suite gate contract 断言
- 更新 V2 README / docs index / sequence / assessment / standalone / validation 文档
- 执行 py_compile、targeted pytest、direct harness 验证

### 3.2 不做

- 不改变 ledger/accounting/runtime 语义
- 不新增 shadow case
- 不把 `ledger.cash` 改成 suite-wide expected-parity contract
- 不接主项目默认入口
- 不接 Web / AI / app surface
- 不打开 rollout gate

---

## 4. 为什么现有边界本身就不对

当前 `suite_wide_ledger_cash_policy_decided` 的 evidence 已经明确：

- `policy_decision_status = intentionally_deferred`
- `suite_wide_cash_policy = contract_scoped_only`
- `global_expected_parity_contract = not_frozen`

这其实已经是一个明确 policy decision，而不是“policy 尚未决定”。将其继续作为 adapter-gate blocker，会让 adapter consumers 误以为 V2 还没有 ledger cash 解读规则。真正需要阻止的是 rollout/default cutover，不是 V2 内部 adapter 使用。

因此本轮把该结论重新归类：adapter gate 可以打开，但必须把 `ledger.cash` caveat 写进 ready evidence；生产 IO、默认入口与更宽 runtime surface 继续由 rollout gate 阻断。

---

## 5. 涉及文件

- `projects/engine_v2/docs/ENGINE_V2_ADAPTER_GATE_LEDGER_CASH_ACCEPTANCE_PLAN_2026-04-25.md`
- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `docs/validation/pydantic.md`

---

## 6. 分步计划

1. 新建本计划文档，冻结 adapter-gate ledger-cash acceptance 范围；
2. 更新 gate assessment evidence；
3. 回写 full-suite gate contract test；
4. 更新文档与 validation 说明；
5. 执行验证并回写本文档；
6. 提交本轮 V2 相关文件。

---

## 7. 实施进度

- [x] 已创建本轮计划文档
- [x] gate evidence 已更新
- [x] 测试已回写
- [x] 文档已同步
- [x] 验证已执行
- [x] 已提交本轮 V2 相关文件

---

## 8. 验证记录

已执行：

```powershell
python -m py_compile src/engine_v2/adapters/cli.py tests/test_cli_shadow.py
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp tmp_pytest_adapter_gate_ledger_cash_acceptance
python -m pytest ..\..\tests\test_documentation_contracts.py -q -p no:cacheprovider --basetemp tmp_pytest_docs_adapter_gate_ledger_cash_acceptance
```

- 结果：
  - `py_compile` 通过
  - `test_shadow_suite_manifest_summarizes_coverage_contract` 通过（`1 passed`）
  - `tests/test_documentation_contracts.py` 通过（`4 passed`）

补充 direct harness 已执行：

- full-suite `run_shadow_suite(engine_mode="v2_shadow")`
- 实测结果：
  - `stage = adapter_gate_ready_rollout_gate_closed`
  - `case_count = 117`
  - `unexpected_diff_total = 0`
  - `adapter_gate.status = ready`
  - `adapter_gate.blocking_reasons = []`
  - `adapter_gate.readiness_items` 全部为 `ready`
  - `suite_wide_ledger_cash_policy_decided.evidence.adapter_gate_policy = ready_with_ledger_cash_caveat`
  - `rollout_gate.status = not_ready`
  - `rollout_gate.blocking_reasons = [production_runtime_surfaces_unclosed, default_entrypoint_not_open]`

---

## 9. 风险与遗留项

1. 本轮打开 adapter gate，不代表 rollout gate 打开；
2. `ledger.cash` 仍不是 suite-wide expected-parity contract；
3. production runtime surface 与 default entrypoint 仍未冻结；
4. 主项目、Web、AI surface 仍不可消费 V2 作为默认 runtime。

---

## 10. 完成判定

- [x] `adapter_gate.status = ready`
- [x] `adapter_gate.blocking_reasons = []`
- [x] `suite_wide_ledger_cash_policy_decided.status = ready`
- [x] manifest 保留 ledger cash caveat，且 `global_expected_parity_contract = not_frozen`
- [x] `rollout_gate.status = not_ready`
- [x] 文档已回写
- [x] 验证已执行并记录

