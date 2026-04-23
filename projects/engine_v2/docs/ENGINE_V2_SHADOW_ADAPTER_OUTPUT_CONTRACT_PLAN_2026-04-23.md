# Engine V2 shadow adapter output-contract freeze plan

**文档状态**: completed
**创建日期**: 2026-04-23
**适用范围**: `projects/engine_v2/` 独立子项目
**主线主题**: 在 input-contract 已冻结后，继续把 `adapter_output_contract_frozen` 推进成 machine-readable output contract

---

## 1. 背景

截至 2026-04-23，V2 这条 gate-focused supporting line 已完成：

- `replace_gate / adapter_gate / rollout_gate` 三层 maturity judgment 已拆开；
- `adapter_gate` 已从 blocker-only 结构推进到 machine-readable checklist；
- non-CLI adapter gap 已拆成：
  - `adapter_input_contract_frozen`
  - `adapter_output_contract_frozen`
  - `adapter_consumer_boundary_frozen`
  - `adapter_invocation_ownership_frozen`
- 其中：
  - `adapter_consumer_boundary_frozen` 已冻结当前允许/禁止的 consumer surface；
  - `adapter_input_contract_frozen` 已冻结当前 CLI request surface。

在剩余两条主要 adapter gap 里，当前 ROI 最高的是 `adapter_output_contract_frozen`，因为它直接决定：

1. 当前 CLI 到底向调用方产出哪些 artifact / manifest / result surface；
2. 哪些输出是 per-case，哪些是 suite-level；
3. 哪些输出只在 `v2_shadow` 下存在，哪些在 `v1 / v2` 单模态下也有；
4. 后续 invocation ownership contract 应当管理哪一组 output surface。

如果输出面不先冻结，ownership contract 仍会缺少稳定的 artifact-side 对照。

---

## 2. 目标

本轮要完成：

1. 把 `adapter_output_contract_frozen` 从一条 blocked checklist，推进成带 machine-readable output evidence 的 contract item；
2. 显式冻结当前 CLI output surface 的关键组成；
3. 显式区分 case-level artifact、suite-level artifact 与 shadow-only output；
4. 保持 `adapter_gate = not_ready` 不变，不把 output freeze 误写成 gate 已打开。

---

## 3. 本轮范围

### 3.1 要做

- 新建本轮计划文档并持续回写进度
- 在 `projects/engine_v2/src/engine_v2/adapters/cli.py` 中补强 `adapter_output_contract_frozen` 的 evidence contract
- 至少显式冻结：
  - 当前 suite-level output artifact
  - 当前 case-level output artifacts
  - 当前 artifact presence 的 shadow / non-shadow mode 边界
  - 当前 output contract 仍只是 CLI-local diagnostics surface 的结论
- 更新测试与文档，使这些输出边界成为 machine-readable assertion

### 3.2 不做

- 不新增 shadow case
- 不改变 runtime / bridge / accounting 语义
- 不真正实现新的 non-CLI output adapter
- 不打开 adapter gate 或 rollout gate
- 不处理 invocation ownership contract 的实际落地

---

## 4. 为什么现有边界本身就不对

当前虽然已经有 `adapter_output_contract_frozen` 这条 item，但它仍只有一句 blocked summary，这个边界仍然太粗：

1. 它没有 machine-readably 说明当前输出究竟包含哪些 JSON artifact；
2. 它没有 machine-readably 区分 case-level output 与 suite-level output；
3. 它没有说明 `v1 / v2 / v2_shadow` 三种 mode 下的 artifact presence 边界。

这会导致两个问题：

1. 后续如果讨论 non-CLI caller，仍然不知道当前 CLI output 面哪些结果结构可复用；
2. invocation ownership contract 会失去稳定的 artifact-side 对照。

所以这轮要修正的，不是运行结果本身，而是输出边界仍停留在自然语言层的问题。

---

## 5. 涉及文件

- `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_OUTPUT_CONTRACT_PLAN_2026-04-23.md`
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

1. 新建本计划文档，冻结 output-contract 主线范围
2. 在 CLI gate assessment 中补强 `adapter_output_contract_frozen` 的 output evidence
3. 回写 full-suite `v2_shadow` 测试断言
4. 更新 README / docs index / assessment / sequence / standalone 总计划
5. 执行验证并回写本文档

---

## 7. 实施进度

- [x] 已创建本轮计划文档
- [x] output-contract 已实现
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
- `main(["--case", "cash_runtime_contract", "--engine", "v1"])`

- 实测结果：
  - full-suite `v2_shadow` -> `case_count = 117`
  - `unexpected_diff_total = 0`
  - `stage = replace_gate_ready_adapter_gate_closed`
  - `replace_gate = ready`
  - `adapter_gate = not_ready`
  - `rollout_gate = not_ready`
  - `adapter_output_contract_frozen.status = blocked`
  - `adapter_output_contract_frozen.evidence.suite_level_artifacts = [shadow_suite_manifest.json]`
  - `adapter_output_contract_frozen.evidence.case_level_artifacts = [case_manifest.json, v1_result.json, v2_result.json, shadow_diff.json]`
  - `adapter_output_contract_frozen.evidence.case_artifact_presence_by_engine_mode.v2_shadow = [case_manifest.json, v1_result.json, v2_result.json, shadow_diff.json]`
  - `adapter_output_contract_frozen.evidence.shadow_diff_presence_by_engine_mode = {v1: absent, v2_shadow: present, v2: absent}`
  - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`，`replace_gate.readiness_items = []`

---

## 9. 风险与遗留项

1. 这轮只把 output surface 从自然语言推进成 machine-readable artifact contract，不代表任何新的 non-CLI output object 已开放
2. `adapter_gate` 仍明确关闭，当前只是在更精确地表达“当前输出面究竟由哪些 suite/case artifact 构成”
3. Windows `tmp_path` 权限问题仍未处理，targeted `pytest` 仍继续不作为本轮主验收路径

---

## 10. 完成判定

- [x] `adapter_output_contract_frozen` 已具备 machine-readable output evidence
- [x] full-suite `v2_shadow` 已能稳定回答当前 output surface 的关键组成
- [x] `adapter_gate` 顶层结论仍保持 `not_ready`
- [x] 文档已回写
- [x] 验证已执行并记录
