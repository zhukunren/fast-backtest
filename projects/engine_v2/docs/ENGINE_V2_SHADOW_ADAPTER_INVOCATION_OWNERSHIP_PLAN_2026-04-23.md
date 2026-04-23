# Engine V2 shadow adapter invocation-ownership freeze plan

**文档状态**: completed
**创建日期**: 2026-04-23
**适用范围**: `projects/engine_v2/` 独立子项目
**主线主题**: 在 input/output/consumer contract 已冻结后，继续把 `adapter_invocation_ownership_frozen` 推进成 machine-readable invocation ownership contract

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
  - `adapter_input_contract_frozen` 已冻结当前 CLI request surface；
  - `adapter_output_contract_frozen` 已冻结当前 CLI artifact surface。

在剩余 adapter gap 里，当前 ROI 最高的是 `adapter_invocation_ownership_frozen`，因为它直接决定：

1. 当前由谁创建 runtime output root 与 case output dir；
2. 当前由谁负责 artifact 落盘；
3. 当前由谁定义 list-cases / run / exit-code / unexpected-diff failure semantics；
4. 后续 non-CLI caller 如果出现，哪些 ownership 语义必须从 CLI 剥离。

如果 ownership 不冻结，input / output / consumer 三层 contract 仍然缺少真正的 orchestration 边界。

---

## 2. 目标

本轮要完成：

1. 把 `adapter_invocation_ownership_frozen` 从一条 blocked checklist，推进成带 machine-readable ownership evidence 的 contract item；
2. 显式冻结当前 CLI invocation ownership 的关键组成；
3. 显式区分“谁负责目录创建 / 文件落盘 / 控制台输出 / exit code 决策”；
4. 保持 `adapter_gate = not_ready` 不变，不把 ownership freeze 误写成 gate 已打开。

---

## 3. 本轮范围

### 3.1 要做

- 新建本轮计划文档并持续回写进度
- 在 `projects/engine_v2/src/engine_v2/adapters/cli.py` 中补强 `adapter_invocation_ownership_frozen` 的 evidence contract
- 至少显式冻结：
  - 当前 output root / case dir 创建 ownership
  - 当前 JSON artifact 持久化 ownership
  - 当前 stdout progress / summary 输出 ownership
  - 当前 unexpected diff 对 exit code 的决策 ownership
  - 当前 ownership contract 仍只是 CLI-local orchestration 的结论
- 更新测试与文档，使这些 ownership 边界成为 machine-readable assertion

### 3.2 不做

- 不新增 shadow case
- 不改变 runtime / bridge / accounting 语义
- 不真正实现新的 non-CLI orchestrator
- 不打开 adapter gate 或 rollout gate
- 不处理 fixed-shadow-only boundary lift 或 suite-wide ledger cash policy

---

## 4. 为什么现有边界本身就不对

当前虽然已经有 `adapter_invocation_ownership_frozen` 这条 item，但它仍只有一句 blocked summary，这个边界仍然太粗：

1. 它没有 machine-readably 说明当前由谁创建 output root / case dir；
2. 它没有 machine-readably 说明当前由谁负责写 `case_manifest.json`、`v1_result.json`、`v2_result.json`、`shadow_diff.json`、`shadow_suite_manifest.json`；
3. 它没有说明当前 stdout 进度输出与 exit code 判定也是 CLI-owned orchestration contract。

这会导致两个问题：

1. 后续如果讨论 non-CLI orchestrator，仍然不知道需要从 CLI 剥离哪些 ownership 责任；
2. input / output contract 虽然已冻结，但 orchestration side 仍缺少显式 owner matrix。

所以这轮要修正的，不是运行结果本身，而是 invocation ownership 边界仍停留在自然语言层的问题。

---

## 5. 涉及文件

- `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_INVOCATION_OWNERSHIP_PLAN_2026-04-23.md`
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

1. 新建本计划文档，冻结 invocation-ownership 主线范围
2. 在 CLI gate assessment 中补强 `adapter_invocation_ownership_frozen` 的 ownership evidence
3. 回写 full-suite `v2_shadow` 测试断言
4. 更新 README / docs index / assessment / sequence / standalone 总计划
5. 执行验证并回写本文档

---

## 7. 实施进度

- [x] 已创建本轮计划文档
- [x] invocation-ownership 已实现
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
  - `adapter_invocation_ownership_frozen.status = blocked`
  - `adapter_invocation_ownership_frozen.evidence.output_root_owner = run_shadow_suite`
  - `adapter_invocation_ownership_frozen.evidence.case_output_directory_owner = run_shadow_case`
  - `adapter_invocation_ownership_frozen.evidence.json_persistence_owner = _write_json`
  - `adapter_invocation_ownership_frozen.evidence.stdout_progress_owner = main`
  - `adapter_invocation_ownership_frozen.evidence.unexpected_diff_exit_code_owner = main`
  - `adapter_invocation_ownership_frozen.evidence.unexpected_diff_exit_code_rule = any_unexpected_diff_sets_exit_code_1`
  - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`，`replace_gate.readiness_items = []`

---

## 9. 风险与遗留项

1. 这轮只把 orchestration ownership 从自然语言推进成 machine-readable ownership contract，不代表任何新的 non-CLI orchestrator 已开放
2. `adapter_gate` 仍明确关闭，当前只是在更精确地表达“当前由谁拥有目录创建、artifact 持久化、stdout 与 exit code 语义”
3. Windows `tmp_path` 权限问题仍未处理，targeted `pytest` 仍继续不作为本轮主验收路径

---

## 10. 完成判定

- [x] `adapter_invocation_ownership_frozen` 已具备 machine-readable ownership evidence
- [x] full-suite `v2_shadow` 已能稳定回答当前 invocation ownership 的关键组成
- [x] `adapter_gate` 顶层结论仍保持 `not_ready`
- [x] 文档已回写
- [x] 验证已执行并记录
