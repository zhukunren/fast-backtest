# Engine V2 non-fixed runtime adapter contract plan

**文档状态**: completed
**创建日期**: 2026-04-25
**适用范围**: `projects/engine_v2/` 独立子项目
**主线主题**: 在 shadow entry 已扩展为 CLI + Python adapter 后，新增 V2 内部非固定用例 runtime adapter request/result contract，把 fixed-shadow-only blocker 推进到 runtime-surface 层

---

## 1. 背景

截至 2026-04-25，上一轮已经完成 fixed-boundary runtime-surface split：

- `ShadowAdapterRequest / ShadowAdapterResult / run_shadow_adapter` 已落地；
- `fixed_shadow_only_boundary_lifted` 已不再误写为 CLI-only；
- manifest 已明确当前 shadow entry 是 `repo_local_cli_and_python_adapter`；
- 但 runtime maturity 仍只覆盖 repo-local fixed shadow suite；
- 下一步 required surface 已写成 `non_fixed_runtime_surface_contract`。

因此当前需要继续推进的不是新增 shadow case，也不是接主项目入口，而是先在 V2 内部冻结一个稳定的非固定 runtime adapter contract，让任意 `EngineRequest` 可以通过显式 request/result object 调用 `run_backtest_v2()`，并把该事实回写到 gate evidence。

---

## 2. 目标

本轮要完成：

1. 新增 V2 内部非固定 runtime adapter API：
   - `RuntimeAdapterRequest`
   - `RuntimeAdapterResult`
   - `run_runtime_adapter(request)`
2. 将 `EngineRequest -> RunResult` 的非固定输入/输出边界从“已有函数但未冻结 adapter surface”推进为 machine-readable contract；
3. 更新 full-suite `gate_assessment`：
   - `fixed_shadow_only_boundary_lifted` 从 blocked 推进为 ready；
   - `non_fixed_input_space` 从 `not_frozen` 推进为 `v2_internal_runtime_adapter_frozen`；
   - `covered_surfaces` 增加 `v2_internal_non_fixed_runtime_adapter`；
   - `required_next_surface` 推进到 `production_runtime_surface_contract`；
4. 保持 `adapter_gate = not_ready`，因为 suite-wide `ledger.cash` parity 仍 deferred；
5. 保持 `rollout_gate = not_ready`，不接主项目默认入口、不接 Web/AI surface。

---

## 3. 本轮范围

### 3.1 要做

- 新建 `projects/engine_v2/src/engine_v2/adapters/runtime.py`
- 在 `projects/engine_v2/src/engine_v2/adapters/__init__.py` 暴露 runtime adapter public symbols
- 更新 `projects/engine_v2/src/engine_v2/adapters/cli.py` 中 gate evidence
- 新增 runtime adapter contract 测试
- 更新 full-suite gate contract 断言
- 更新 README / docs index / sequence / assessment / standalone / validation 文档
- 执行 py_compile、targeted tests 与 direct harness 验证

### 3.2 不做

- 不新增 shadow case
- 不改变 execution / accounting / ledger / portfolio runtime 语义
- 不改变 `run_backtest_v2()` 调用链
- 不把 suite-wide `ledger.cash` parity 改成 ready
- 不接主项目默认入口
- 不接 Web / AI / app surface
- 不打开 adapter gate 或 rollout gate

---

## 4. 为什么现有边界本身就不对

上一轮已经证明“只能通过 CLI 调 shadow”不再成立，但 fixed-boundary evidence 仍把 `non_fixed_input_space` 标成 `not_frozen`。这会导致两个误读：

1. 读 manifest 的人会以为 V2 仍没有任何非固定 runtime adapter contract；
2. `fixed_shadow_only` blocker 会继续混淆“fixed suite shadow evidence”和“V2 内部任意 `EngineRequest` runtime 调用 surface”。

实际上 `run_backtest_v2(EngineRequest)` 已经存在，但它还没有 adapter-facing request/result wrapper，也没有被 gate manifest 明确冻结为非固定 runtime surface。因此本轮只冻结 V2 内部 `EngineRequest -> RunResult` adapter contract，不声称 production IO、默认入口或全局 ledger cash parity 已闭环。

---

## 5. 涉及文件

- `projects/engine_v2/docs/ENGINE_V2_NON_FIXED_RUNTIME_ADAPTER_CONTRACT_PLAN_2026-04-25.md`
- `projects/engine_v2/src/engine_v2/adapters/runtime.py`
- `projects/engine_v2/src/engine_v2/adapters/__init__.py`
- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/tests/test_runtime_adapter.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `docs/validation/pydantic.md`

---

## 6. 分步计划

1. 新建本计划文档，冻结本轮非固定 runtime adapter contract 范围；
2. 新增 `adapters/runtime.py` request/result API；
3. 更新 adapter gate evidence 与 full-suite test 断言；
4. 新增 runtime adapter contract tests；
5. 更新 V2 文档与 validation 说明；
6. 执行验证并回写本文档。

---

## 7. 实施进度

- [x] 已创建本轮计划文档
- [x] runtime adapter API 已实现
- [x] gate evidence 已更新
- [x] 测试已回写
- [x] 文档已同步
- [x] 验证已执行

---

## 8. 验证记录

已执行：

```powershell
python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/runtime.py src/engine_v2/adapters/__init__.py tests/test_cli_shadow.py tests/test_runtime_adapter.py
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp tmp_pytest_runtime_adapter_contract
python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp tmp_pytest_runtime_adapter_core
python -m pytest tests/test_cli_shadow.py::test_shadow_adapter_runs_single_case_without_cli_argparse -q -p no:cacheprovider --basetemp tmp_pytest_shadow_adapter_single
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp tmp_pytest_non_fixed_runtime_surface_contract
python -m pytest ..\..\tests\test_documentation_contracts.py -q -p no:cacheprovider --basetemp tmp_pytest_docs_non_fixed_runtime_adapter_contract
```

- 结果：
  - `py_compile` 通过
  - `tests/test_runtime_adapter.py` 通过（`2 passed`）
  - core runtime/API targeted suite 通过（`20 passed`）
  - `test_shadow_adapter_runs_single_case_without_cli_argparse` 通过（`1 passed`）
  - `test_shadow_suite_manifest_summarizes_coverage_contract` 通过（`1 passed`）
  - `tests/test_documentation_contracts.py` 通过（`4 passed`）

补充 direct harness 已执行：

- full-suite `run_shadow_suite(engine_mode="v2_shadow")`
- 实测结果：
  - `case_count = 117`
  - `unexpected_diff_total = 0`
  - `adapter_gate.status = not_ready`
  - `adapter_gate.blocking_reasons = [suite_wide_ledger_cash_parity_deferred]`
  - `fixed_shadow_only_boundary_lifted.status = ready`
  - `non_fixed_runtime_surface_contract_frozen.status = ready`
  - `fixed_shadow_only_boundary_lifted.evidence.required_next_surface = production_runtime_surface_contract`
  - `fixed_shadow_only_boundary_lifted.evidence.non_fixed_input_space = v2_internal_runtime_adapter_frozen`

---

## 9. 风险与遗留项

1. 本轮只冻结 V2 内部非固定 runtime adapter contract，不代表主项目入口已接入；
2. `suite_wide_ledger_cash_policy_decided` 仍保持 deferred-by-design；
3. `production_runtime_surface_contract` 与 `default_entrypoint_cutover_decision` 仍属于后续 rollout/gate 项；
4. Windows `tmp_path` 权限问题仍可能影响 pytest cleanup，必要时继续使用 direct harness 补充验证。

---

## 10. 完成判定

- [x] `RuntimeAdapterRequest / RuntimeAdapterResult / run_runtime_adapter` 已可用
- [x] manifest 能说明 `non_fixed_input_space` 已具备 V2 内部 runtime adapter contract
- [x] `fixed_shadow_only_boundary_lifted` 已从 blocked 推进为 ready
- [x] `adapter_gate` 顶层仍保持 `not_ready`
- [x] 文档已回写
- [x] 验证已执行并记录
