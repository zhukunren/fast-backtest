# Engine V2 shadow adapter consumer-boundary freeze plan

**文档状态**: completed
**创建日期**: 2026-04-22
**适用范围**: `projects/engine_v2/` 独立子项目
**主线主题**: 在 non-CLI adapter contract gap 已拆成四条 checklist 之后，优先把 `adapter_consumer_boundary_frozen` 继续冻结成 machine-readable consumer-boundary contract

---

## 1. 背景

上一轮 `projects/engine_v2/docs/ENGINE_V2_SHADOW_NON_CLI_ADAPTER_CONTRACT_PLAN_2026-04-22.md` 已完成：

- `adapter_gate` 中原先过粗的 `non_cli_adapter_contract_frozen` 已拆成：
  - `adapter_input_contract_frozen`
  - `adapter_output_contract_frozen`
  - `adapter_consumer_boundary_frozen`
  - `adapter_invocation_ownership_frozen`
- 当前 `adapter_gate` 仍明确是 `not_ready`

但这四条 item 里，当前 ROI 最高的仍是 `adapter_consumer_boundary_frozen`，因为它直接回答：

1. 当前到底允许谁消费 V2 shadow；
2. 哪些 caller surface 仍明确禁止；
3. “repo-local CLI-only” 这句话究竟是口头描述，还是 machine-readable contract。

如果这条边界不再往前冻结，后续即使继续补 input/output/ownership，也仍然缺少“谁能消费、谁不能消费”的显式边界。

---

## 2. 目标

本轮要完成：

1. 把 `adapter_consumer_boundary_frozen` 从一条 blocked checklist，推进成带 machine-readable boundary evidence 的 contract item；
2. 显式冻结当前允许的 consumer surface 与仍 blocked 的 consumer surface；
3. 保持 `adapter_gate = not_ready` 不变，不把 boundary freeze 误写成 boundary 已打开；
4. 同步测试、README、索引、assessment、sequence、standalone 总计划与 validation 文档。

---

## 3. 本轮范围

### 3.1 要做

- 新建本轮计划文档并持续回写进度
- 在 `projects/engine_v2/src/engine_v2/adapters/cli.py` 中补强 `adapter_consumer_boundary_frozen` 的 evidence contract
- 至少显式冻结：
  - 当前唯一允许的 consumer surface
  - 当前明确 blocked 的 consumer surfaces
  - default entrypoint / main-project runtime chain 的边界状态
  - boundary contract 的当前结论仍是 `cli_only_not_frozen`
- 更新测试与文档，使这些边界成为 machine-readable assertion，而不是只写在 prose 里

### 3.2 不做

- 不新增 shadow case
- 不改变 runtime / bridge / accounting 语义
- 不真正实现 CLI 之外的新 adapter caller
- 不打开 adapter gate 或 rollout gate
- 不处理 input/output/ownership contract 的实际落地

---

## 4. 为什么现有边界本身就不对

当前虽然已经有 `adapter_consumer_boundary_frozen` 这条 item，但它仍只有一句 blocked summary，问题在于：

1. 它没有 machine-readably 说清“允许消费”的 surface 是谁；
2. 它没有 machine-readably 说清“明确禁止消费”的 surface 有哪些；
3. 它没有把 `default entrypoint`、`main-project runtime chain`、更广义非 CLI caller 这些边界拆开。

这会导致两个问题：

1. 调用方看到 `cli_only_boundary`，仍要靠长文猜测“到底哪些 surface 当前还能碰”；
2. 后续即使要推进主项目接入，也没有一个稳定的 boundary matrix 作为对照。

所以这轮要修正的，不是 adapter 的运行能力，而是“消费边界只存在于自然语言里”的问题。

---

## 5. 涉及文件

- `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_CONSUMER_BOUNDARY_PLAN_2026-04-22.md`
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

1. 新建本计划文档，冻结 consumer-boundary 主线范围
2. 在 CLI gate assessment 中补强 `adapter_consumer_boundary_frozen` 的 boundary evidence
3. 回写 full-suite `v2_shadow` 测试断言
4. 更新 README / docs index / assessment / sequence / standalone 总计划
5. 执行验证并回写本文档

---

## 7. 实施进度

- [x] 已创建本轮计划文档
- [x] consumer-boundary contract 已实现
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
  - `adapter_consumer_boundary_frozen.status = blocked`
  - `adapter_consumer_boundary_frozen.evidence.allowed_consumer_surfaces = [repo_local_cli_v2_shadow]`
  - `adapter_consumer_boundary_frozen.evidence.blocked_consumer_surfaces = [main_project_cli_entrypoint, main_project_runtime_chain, default_engine_entrypoint, web_surface, ai_surface, non_cli_adapter_callers]`
  - `adapter_consumer_boundary_frozen.evidence.boundary_contract_status = cli_only_not_frozen`
  - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`，`replace_gate.readiness_items = []`

---

## 9. 风险与遗留项

1. 这轮只把 consumer boundary 从自然语言推进成 machine-readable matrix，不代表任何新的 consumer surface 已开放
2. `adapter_gate` 仍明确关闭，当前只是在更精确地表达“哪些消费面被允许、哪些仍 blocked”
3. Windows `tmp_path` 权限问题仍未处理，targeted `pytest` 仍继续不作为本轮主验收路径

---

## 10. 完成判定

- [x] `adapter_consumer_boundary_frozen` 已具备 machine-readable boundary evidence
- [x] full-suite `v2_shadow` 已能稳定回答 allowed / blocked consumer surfaces
- [x] `adapter_gate` 顶层结论仍保持 `not_ready`
- [x] 文档已回写
- [x] 验证已执行并记录
