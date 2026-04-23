# Engine V2 shadow fixed-boundary lift freeze plan

**文档状态**: completed
**创建日期**: 2026-04-23
**适用范围**: `projects/engine_v2/` 独立子项目
**主线主题**: 在 `adapter_input/output/consumer/invocation` 四层 contract 已冻结后，继续把 `fixed_shadow_only_boundary_lifted` 推进成 machine-readable fixed-boundary evidence

---

## 1. 背景

截至 2026-04-23，V2 这条 gate-focused supporting line 已完成：

- `replace_gate / adapter_gate / rollout_gate` 三层 maturity judgment 已拆开；
- `adapter_gate / rollout_gate` 已从 blocker-only 结构推进到 machine-readable checklist；
- `non_cli_adapter_contract_frozen` 已拆成：
  - `adapter_input_contract_frozen`
  - `adapter_output_contract_frozen`
  - `adapter_consumer_boundary_frozen`
  - `adapter_invocation_ownership_frozen`
- 其中四条 non-CLI adapter gap 已都具备 machine-readable evidence。

当前 `adapter_gate` 剩余 checklist 里，ROI 最高的下一项是 `fixed_shadow_only_boundary_lifted`，因为它直接决定：

1. 当前 replace-gate 证据到底只覆盖哪一层 fixed shadow boundary；
2. `replace_gate_contract`、`runtime_contract` 与 baseline parity floor 之间的关系是否已经明确；
3. 当前哪些 surface 仍然在 fixed suite 之外，不能被误读成 adapter-facing runtime closure。

如果这条边界仍只是一句 blocked summary，那么前面已经冻结的 input / output / consumer / ownership contract 仍然会缺少“它们为什么还只能依附于 fixed shadow diagnostics”的 machine-readable 前提。

---

## 2. 目标

本轮要完成：

1. 把 `fixed_shadow_only_boundary_lifted` 从一条粗粒度 blocked checklist，推进成带 machine-readable evidence 的 boundary item；
2. 显式冻结当前 fixed shadow boundary 的组成；
3. 显式区分“已冻结的 fixed replace-gate contract”与“仍未 lifted 的更一般 adapter/runtime surface”；
4. 保持 `adapter_gate = not_ready` 不变，不把 boundary freeze 误写成 gate 已打开。

---

## 3. 本轮范围

### 3.1 要做

- 新建本轮计划文档并持续回写进度
- 在 `projects/engine_v2/src/engine_v2/adapters/cli.py` 中补强 `fixed_shadow_only_boundary_lifted` 的 evidence contract
- 至少显式冻结：
  - 当前 evaluation scope 仍是 full-suite `v2_shadow`
  - 当前 fixed shadow boundary 仍是 repo-local fixed suite，而不是更一般 runtime surface
  - 当前 `replace_gate_contract` / `runtime_contract` / baseline parity floor 的构成关系
  - 当前 fixed suite 中的 `case_count / expected_parity / intentional_divergence` 计数
  - 当前仍未 lifted 的 broader runtime / non-fixed / production-facing surface
- 更新测试与文档，使这些 fixed-boundary 组成成为 machine-readable assertion

### 3.2 不做

- 不新增 shadow case
- 不改变 runtime / bridge / accounting 语义
- 不重新定义 `suite_wide_ledger_cash_policy_decided`
- 不真正实现 non-fixed runtime matrix
- 不打开 adapter gate 或 rollout gate

---

## 4. 为什么现有边界本身就不对

当前虽然已经有 `fixed_shadow_only_boundary_lifted` 这条 item，但它仍只有一句 blocked summary，这个边界仍然太粗：

1. 它没有 machine-readably 说明当前 fixed boundary 到底是 `all` selector、`replace_gate_contract`，还是更一般 runtime family；
2. 它没有 machine-readably 说明当前 `117` 条 fixed cases 里，`111` 条是 broader runtime family、`6` 条是 baseline parity floor；
3. 它没有明确哪些 surface 仍然不在 fixed suite 内，例如 non-fixed inputs、production-facing entrypoint 与更一般 adapter runtime。

这会导致两个问题：

1. 既有 adapter contract 虽然都已冻结，但仍缺少“为什么这些 contract 还只能绑定在 fixed diagnostics 上”的边界前提；
2. 后续如果讨论 adapter gate 何时能打开，仍然不知道到底要从 fixed suite 外再补哪些 surface。

所以这轮要修正的，不是 replace-gate 本身，而是 fixed-shadow-only 边界仍停留在自然语言层的问题。

---

## 5. 涉及文件

- `projects/engine_v2/docs/ENGINE_V2_SHADOW_FIXED_BOUNDARY_LIFT_PLAN_2026-04-23.md`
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

1. 新建本计划文档，冻结 fixed-boundary 主线范围
2. 在 CLI gate assessment 中补强 `fixed_shadow_only_boundary_lifted` 的 boundary evidence
3. 回写 full-suite `v2_shadow` 测试断言
4. 更新 README / docs index / assessment / sequence / standalone 总计划
5. 执行验证并回写本文档

---

## 7. 实施进度

- [x] 已创建本轮计划文档
- [x] fixed-boundary evidence 已实现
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
  - `fixed_shadow_only_boundary_lifted.status = blocked`
  - `fixed_shadow_only_boundary_lifted.evidence.current_boundary_surface = repo_local_fixed_shadow_suite`
  - `fixed_shadow_only_boundary_lifted.evidence.replace_gate_contract_case_count = 117`
  - `fixed_shadow_only_boundary_lifted.evidence.runtime_contract_case_count = 111`
  - `fixed_shadow_only_boundary_lifted.evidence.baseline_parity_floor_case_count = 6`
  - `fixed_shadow_only_boundary_lifted.evidence.expected_parity_case_count = 52`
  - `fixed_shadow_only_boundary_lifted.evidence.intentional_divergence_case_count = 65`
  - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`，`replace_gate.readiness_items = []`

---

## 9. 风险与遗留项

1. 这轮只把 fixed-shadow-only boundary 从自然语言推进成 machine-readable boundary contract，不代表 adapter gate 已经打开
2. `suite_wide_ledger_cash_policy_decided` 仍明确保持 deferred，不在本轮修改范围内
3. Windows `tmp_path` 权限问题仍未处理，targeted `pytest` 仍继续不作为本轮主验收路径

---

## 10. 完成判定

- [x] `fixed_shadow_only_boundary_lifted` 已具备 machine-readable boundary evidence
- [x] full-suite `v2_shadow` 已能稳定回答当前 fixed boundary 的关键组成
- [x] `adapter_gate` 顶层结论仍保持 `not_ready`
- [x] 文档已回写
- [x] 验证已执行并记录
