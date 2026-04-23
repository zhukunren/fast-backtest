# Engine V2 shadow adapter input-contract freeze plan

**文档状态**: completed
**创建日期**: 2026-04-23
**适用范围**: `projects/engine_v2/` 独立子项目
**主线主题**: 在 consumer-boundary 已冻结后，继续把 `adapter_input_contract_frozen` 推进成 machine-readable input contract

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
- `adapter_consumer_boundary_frozen` 又已进一步冻结成 machine-readable boundary matrix，显式说明当前唯一允许的 consumer surface 仍是 `repo_local_cli_v2_shadow`。

在剩余三条 gap 里，当前 ROI 最高的是 `adapter_input_contract_frozen`，因为它直接决定：

1. 非 CLI caller 如果未来要存在，究竟应该交给 adapter 什么输入；
2. 当前 CLI 输入面里，哪些字段/模式只是 CLI convenience，哪些能被视作更一般的 adapter contract 候选；
3. 后续 output / ownership contract 应当建立在什么输入面之上。

如果输入面不先冻结，后续 output/ownership 仍会缺少稳定的请求边界。

---

## 2. 目标

本轮要完成：

1. 把 `adapter_input_contract_frozen` 从一条 blocked checklist，推进成带 machine-readable input evidence 的 contract item；
2. 显式冻结当前 CLI input surface 的关键组成；
3. 显式区分哪些输入面仍只是 CLI-local convenience，而不是更广义 adapter contract；
4. 保持 `adapter_gate = not_ready` 不变，不把 input freeze 误写成 gate 已打开。

---

## 3. 本轮范围

### 3.1 要做

- 新建本轮计划文档并持续回写进度
- 在 `projects/engine_v2/src/engine_v2/adapters/cli.py` 中补强 `adapter_input_contract_frozen` 的 evidence contract
- 至少显式冻结：
  - 当前输入 surface 的 invocation mode
  - 当前输入的 case-selector / engine-mode / output-dir 形态
  - 当前 full-suite 与 partial selector 的输入边界
  - 当前仍未冻结为 non-CLI contract 的输入面结论
- 更新测试与文档，使这些输入边界成为 machine-readable assertion

### 3.2 不做

- 不新增 shadow case
- 不改变 runtime / bridge / accounting 语义
- 不真正实现新的 non-CLI caller
- 不打开 adapter gate 或 rollout gate
- 不处理 output / ownership contract 的实际落地

---

## 4. 为什么现有边界本身就不对

当前虽然已经有 `adapter_input_contract_frozen` 这条 item，但它仍只有一句 blocked summary，这个边界仍然太粗：

1. 它没有 machine-readably 说明当前输入究竟是“CLI args + selector + output-dir”这组 surface；
2. 它没有 machine-readably 说明 full-suite 与 partial selector 的输入边界如何区分；
3. 它没有说明哪些输入面只是 CLI convenience，而不是更广义 adapter request contract。

这会导致两个问题：

1. 后续如果讨论非 CLI caller，仍然不知道当前 CLI 输入面哪些部分能复用；
2. output / ownership contract 会失去稳定的 request-side 对照。

所以这轮要修正的，不是运行能力，而是输入边界仍停留在自然语言层的问题。

---

## 5. 涉及文件

- `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_INPUT_CONTRACT_PLAN_2026-04-23.md`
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

1. 新建本计划文档，冻结 input-contract 主线范围
2. 在 CLI gate assessment 中补强 `adapter_input_contract_frozen` 的 input evidence
3. 回写 full-suite `v2_shadow` 测试断言
4. 更新 README / docs index / assessment / sequence / standalone 总计划
5. 执行验证并回写本文档

---

## 7. 实施进度

- [x] 已创建本轮计划文档
- [x] input-contract 已实现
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
  - `adapter_input_contract_frozen.status = blocked`
  - `adapter_input_contract_frozen.evidence.invocation_mode = argparse_cli`
  - `adapter_input_contract_frozen.evidence.supported_selectors = [all, cash_runtime_contract, portfolio_runtime_contract, ledger_runtime_contract, execution_runtime_contract, control_runtime_contract, runtime_contract, replace_gate_contract, exact_order_cash_runtime_contract, exact_order_portfolio_runtime_contract, exact_order_execution_runtime_contract, exact_order_bridge_contract, exact_order_multi_order_contract]`
  - `adapter_input_contract_frozen.evidence.supported_engine_modes = [v1, v2_shadow, v2]`
  - `adapter_input_contract_frozen.evidence.non_cli_request_object = not_frozen`
  - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`，`replace_gate.readiness_items = []`

---

## 9. 风险与遗留项

1. 这轮只把 input surface 从自然语言推进成 machine-readable request contract，不代表任何新的 non-CLI request object 已开放
2. `adapter_gate` 仍明确关闭，当前只是在更精确地表达“当前输入面究竟由哪些 CLI 参数与 selector 构成”
3. Windows `tmp_path` 权限问题仍未处理，targeted `pytest` 仍继续不作为本轮主验收路径

---

## 10. 完成判定

- [x] `adapter_input_contract_frozen` 已具备 machine-readable input evidence
- [x] full-suite `v2_shadow` 已能稳定回答当前 input surface 的关键组成
- [x] `adapter_gate` 顶层结论仍保持 `not_ready`
- [x] 文档已回写
- [x] 验证已执行并记录
