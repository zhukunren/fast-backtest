# Engine V2 shadow non-CLI adapter API plan

**文档状态**: completed
**创建日期**: 2026-04-25
**适用范围**: `projects/engine_v2/` 独立子项目
**主线主题**: 在 CLI shadow contract 已冻结后，新增 V2 内部 Python adapter API，让 adapter input/output/consumer/invocation 四层从 CLI-only blocker 推进到 non-CLI contract evidence

---

## 1. 背景

截至 2026-04-25，V2 gate-focused supporting line 已经完成：

- `replace_gate = ready`
- `adapter_gate = not_ready`
- `rollout_gate = not_ready`
- `fixed_shadow_only_boundary_lifted` 已有 machine-readable fixed-boundary evidence
- `suite_wide_ledger_cash_policy_decided` 已有 machine-readable deferred-by-design policy evidence
- `adapter_input_contract_frozen` / `adapter_output_contract_frozen` / `adapter_consumer_boundary_frozen` / `adapter_invocation_ownership_frozen` 都已有 CLI-only evidence

但这四条 adapter contract item 仍然是 `blocked`，原因很直接：当前唯一可消费入口仍是 repo-local CLI `main()` / argparse / JSON artifact surface。也就是说，V2 现在能解释 shadow gate，但不能让非 CLI 调用方用一个稳定的 request/result 对象调用 shadow adapter。

本轮的目标不是接入主项目，也不是打开 rollout，而是在 V2 子项目内部先建立最小 Python adapter API：

- `ShadowAdapterRequest`
- `ShadowAdapterResult`
- `run_shadow_adapter(request)`

这样后续讨论 adapter gate 时，`CLI-only` 不再是事实；剩余 blocker 可以更准确地聚焦到 fixed-shadow-only boundary 与 deferred ledger-cash policy。

---

## 2. 目标

本轮要完成：

1. 新增 V2 内部 non-CLI shadow adapter API；
2. 把 selector / engine mode / output root 从 argparse 参数提升为显式 request object；
3. 把 suite manifest / gate assessment / unexpected diff total / artifact root 提升为显式 result object；
4. 更新 gate evidence：
   - `adapter_input_contract_frozen` -> `ready`
   - `adapter_output_contract_frozen` -> `ready`
   - `adapter_consumer_boundary_frozen` -> `ready`
   - `adapter_invocation_ownership_frozen` -> `ready`
5. 保持 `adapter_gate = not_ready`，因为 fixed-shadow-only boundary 与 ledger-cash policy 仍未满足 adapter gate 的整体成熟度要求。

---

## 3. 本轮范围

### 3.1 要做

- 新建 `projects/engine_v2/src/engine_v2/adapters/shadow.py`
- 在 `projects/engine_v2/src/engine_v2/adapters/__init__.py` 暴露最小 public symbols
- 新增或更新测试，覆盖：
  - Python adapter 可以不经 CLI argparse 运行单个 shadow case
  - request/result 对象字段稳定
  - full-suite gate manifest 中四条 non-CLI adapter contract item 状态变为 `ready`
  - adapter gate 顶层仍保持 `not_ready`
- 更新 README / docs index / assessment / sequence / standalone / validation 文档

### 3.2 不做

- 不接主项目默认入口
- 不接 Web / AI / app surface
- 不改变 shadow case 数量
- 不改变 execution / accounting / ledger runtime 语义
- 不把 `fixed_shadow_only_boundary_lifted` 改成 ready
- 不把 `suite_wide_ledger_cash_policy_decided` 改成 ready
- 不打开 rollout gate

---

## 4. 为什么现有边界本身就不对

当前 input/output/consumer/invocation 四层虽然都有 evidence，但 evidence 仍然全部指向 CLI：

1. input 仍是 `argparse_cli`
2. output 仍是 CLI JSON artifact surface
3. consumer 仍只允许 `repo_local_cli_v2_shadow`
4. invocation owner 仍是 `main`

这会导致两个问题：

1. 非 CLI 调用方没有稳定 request/result object，只能绕回 CLI；
2. gate blocker 会把“没有 Python adapter contract”和“fixed shadow 还没 lifted”混在一起。

所以这轮要修正的是 adapter 边界，而不是 runtime 语义。

---

## 5. 涉及文件

- `projects/engine_v2/docs/ENGINE_V2_SHADOW_NON_CLI_ADAPTER_API_PLAN_2026-04-25.md`
- `projects/engine_v2/src/engine_v2/adapters/shadow.py`
- `projects/engine_v2/src/engine_v2/adapters/__init__.py`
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

1. 新建本计划文档，冻结 non-CLI adapter API 主线范围
2. 新增 `adapters/shadow.py` request/result API
3. 更新 gate assessment 中四条 adapter contract item 的 status / evidence
4. 回写测试
5. 更新 README / docs index / assessment / sequence / standalone 总计划
6. 执行验证并回写本文档

---

## 7. 实施进度

- [x] 已创建本轮计划文档
- [x] non-CLI adapter API 已实现
- [x] gate evidence 已更新
- [x] 测试已回写
- [x] 文档已同步
- [x] 验证已执行

---

## 8. 验证记录

已执行：

```powershell
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/src/engine_v2/adapters/shadow.py projects/engine_v2/src/engine_v2/adapters/__init__.py projects/engine_v2/tests/test_cli_shadow.py
python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider --basetemp projects/engine_v2/tmp_pytest_docs_non_cli_adapter
```

- 结果：
  - `py_compile` 通过
  - `tests/test_documentation_contracts.py` 通过（`4 passed`）

targeted pytest 已尝试：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py::test_shadow_adapter_runs_single_case_without_cli_argparse projects/engine_v2/tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp projects/engine_v2/tmp_pytest_non_cli_adapter
```

- 结果：
  - 仍受 Windows pytest temp 目录权限问题影响，未作为本轮验收口径

direct harness 已执行：

- `run_shadow_adapter(ShadowAdapterRequest(selector="legacy_next_open_hold", engine_mode="v2_shadow"))`
- full-suite `run_shadow_suite(engine_mode="v2_shadow")`
- partial selector `main(["--case", "cash_runtime_contract", "--engine", "v1"])`

- 实测结果：
  - single-case adapter API -> `case_count = 1`、`unexpected_diff_total = 0`、`evaluation_scope = not_evaluated`
  - full-suite `v2_shadow` -> `case_count = 117`
  - `unexpected_diff_total = 0`
  - `stage = replace_gate_ready_adapter_gate_closed`
  - `adapter_gate.blocking_reasons = [fixed_shadow_only, suite_wide_ledger_cash_parity_deferred]`
  - `adapter_input_contract_frozen.status = ready`
  - `adapter_output_contract_frozen.status = ready`
  - `adapter_consumer_boundary_frozen.status = ready`
  - `adapter_invocation_ownership_frozen.status = ready`
  - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`，`replace_gate.readiness_items = []`

---

## 9. 风险与遗留项

1. 本轮只开放 V2 内部 Python adapter API，不代表主项目入口已经接入
2. `adapter_gate` 仍应保持 `not_ready`
3. `fixed_shadow_only_boundary_lifted` 与 `suite_wide_ledger_cash_policy_decided` 仍继续阻止 adapter gate 打开
4. Windows `tmp_path` 权限问题仍未处理，必要时继续使用 direct harness 作为补充验证

---

## 10. 完成判定

- [x] `ShadowAdapterRequest / ShadowAdapterResult / run_shadow_adapter` 已可用
- [x] 四条 non-CLI adapter contract item 已从 CLI-only blocked 推进为 non-CLI-ready evidence
- [x] `adapter_gate` 顶层结论仍保持 `not_ready`
- [x] 文档已回写
- [x] 验证已执行并记录
