# Engine V2 shadow fixed-boundary runtime-surface plan

**文档状态**: completed
**创建日期**: 2026-04-25
**适用范围**: `projects/engine_v2/` 独立子项目
**主线主题**: 在 V2 内部 Python shadow adapter 已落地后，把 `fixed_shadow_only_boundary_lifted` 从“入口仍像 CLI-only”修正为“入口已扩展，但 runtime surface 仍 fixed-only”的 machine-readable contract

---

## 1. 背景

截至 2026-04-25，上一轮已经新增：

- `ShadowAdapterRequest`
- `ShadowAdapterResult`
- `run_shadow_adapter`

并且 full-suite `v2_shadow` manifest 中的四条 adapter contract item 已推进为 `ready`：

- `adapter_input_contract_frozen`
- `adapter_output_contract_frozen`
- `adapter_consumer_boundary_frozen`
- `adapter_invocation_ownership_frozen`

因此当前 `adapter_gate` 不再被 “CLI-only” 卡住。剩余 blocker 只剩：

1. `fixed_shadow_only`
2. `suite_wide_ledger_cash_parity_deferred`

但当前 `fixed_shadow_only_boundary_lifted` 的 evidence 仍保留 `shadow_entry_boundary = repo_local_cli_only`。这在 non-CLI adapter API 落地后已经不准确：当前问题不再是“只能通过 CLI 调用”，而是“CLI 与 Python adapter 都仍只关闭 repo-local fixed shadow suite，不代表 non-fixed runtime input、production runtime surface 或 default entrypoint 已闭环”。

---

## 2. 目标

本轮要完成：

1. 修正 `fixed_shadow_only_boundary_lifted` 的 evidence 维度；
2. 把 invocation boundary 与 runtime-surface boundary 拆开表达；
3. 显式冻结当前已覆盖 surface：
   - `repo_local_fixed_shadow_suite`
   - `repo_local_cli_v2_shadow`
   - `repo_local_python_shadow_adapter`
4. 显式冻结当前未覆盖 surface：
   - `non_fixed_input_space`
   - `production_runtime_surface`
   - `default_entrypoint_surface`
5. 保持 `fixed_shadow_only_boundary_lifted.status = blocked`；
6. 保持 `adapter_gate = not_ready` 与 `rollout_gate = not_ready`。

---

## 3. 本轮范围

### 3.1 要做

- 新建本计划文档并持续回写进度
- 更新 `projects/engine_v2/src/engine_v2/adapters/cli.py` 中的 gate evidence
- 将 `shadow_entry_boundary` 从 stale 的 `repo_local_cli_only` 修正为 `repo_local_cli_and_python_adapter`
- 新增 runtime-surface lift matrix，至少包含：
  - 当前 invocation surface 已覆盖 CLI 与 Python adapter
  - 当前 runtime surface 仍只覆盖 fixed suite
  - non-fixed input / production runtime / default entrypoint 仍未冻结
  - 下一步 required surface 明确为 `non_fixed_runtime_surface_contract`
- 更新测试断言
- 更新 V2 README / docs index / sequence / assessment / standalone 计划
- 如 validation 协议说明涉及 V2 gate evidence，同步更新 `docs/validation/pydantic.md`

### 3.2 不做

- 不新增 shadow case
- 不改变 runtime / accounting / ledger / bridge 语义
- 不接主项目默认入口
- 不接 Web / AI surface
- 不把 `suite_wide_ledger_cash_policy_decided` 改成 `ready`
- 不打开 adapter gate 或 rollout gate

---

## 4. 为什么现有边界本身就不对

现有 `fixed_shadow_only_boundary_lifted` evidence 把两个不同问题混在一起：

1. **调用入口边界**：是否只能通过 CLI 调用；
2. **runtime surface 边界**：是否已经覆盖 fixed suite 之外的真实输入空间与生产入口。

上一轮 non-CLI adapter API 已经解决了第 1 个问题，所以继续在 fixed-boundary evidence 中写 `repo_local_cli_only` 会产生误导：读 manifest 的人会以为 adapter gate 仍因为 CLI-only 被 blocked。

真正仍不对的是第 2 个问题：

- 当前 `replace_gate_contract = 117` 只证明 repo-local fixed shadow diagnostics 已闭环；
- 当前 `runtime_contract = 111 + baseline parity floor = 6` 只说明 fixed suite 内部边界组成；
- 当前没有 non-fixed runtime input matrix；
- 当前没有 production runtime surface contract；
- 当前 default entrypoint 仍未批准 cutover。

因此本轮修正的是 boundary model：入口已经从 CLI-only 扩展为 V2 内部 CLI + Python adapter，但 runtime maturity 仍停在 fixed diagnostics boundary。

---

## 5. 涉及文件

- `projects/engine_v2/docs/ENGINE_V2_SHADOW_FIXED_BOUNDARY_RUNTIME_SURFACE_PLAN_2026-04-25.md`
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

1. 新建本计划文档，冻结本轮 runtime-surface boundary 范围
2. 更新 gate assessment evidence
3. 回写 full-suite `v2_shadow` 测试断言
4. 更新 V2 文档与 validation 说明
5. 执行验证并回写本文档
6. 只暂存并提交本轮 V2 相关文件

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
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py
python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider --basetemp projects/engine_v2/tmp_pytest_docs_fixed_boundary_runtime_surface
```

- 结果：
  - `py_compile` 通过
  - `tests/test_documentation_contracts.py` 通过（`4 passed`）

targeted pytest 已尝试：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp projects/engine_v2/tmp_pytest_fixed_boundary_runtime_surface
```

- 结果：
  - 断言阶段未发现 failure 输出
  - pytest 在 Windows `tmp_path` cleanup / `cleanup_dead_symlinks` 阶段触发 `PermissionError: [WinError 5]`
  - 因此 targeted pytest 不作为本轮验收口径，继续用 direct harness 补充验证

direct harness 已执行：

- full-suite `run_shadow_suite(engine_mode="v2_shadow")`
- 实测结果：
  - `case_count = 117`
  - `unexpected_diff_total = 0`
  - `stage = replace_gate_ready_adapter_gate_closed`
  - `adapter_gate.blocking_reasons = [fixed_shadow_only, suite_wide_ledger_cash_parity_deferred]`
  - `fixed_shadow_only_boundary_lifted.status = blocked`
  - `fixed_shadow_only_boundary_lifted.evidence.shadow_entry_boundary = repo_local_cli_and_python_adapter`
  - `fixed_shadow_only_boundary_lifted.evidence.runtime_boundary_status = fixed_diagnostics_only`
  - `fixed_shadow_only_boundary_lifted.evidence.covered_surfaces = [repo_local_fixed_shadow_suite, repo_local_cli_v2_shadow, repo_local_python_shadow_adapter]`
  - `fixed_shadow_only_boundary_lifted.evidence.uncovered_surfaces = [non_fixed_input_space, production_runtime_surface, default_entrypoint_surface]`
  - `fixed_shadow_only_boundary_lifted.evidence.required_next_surface = non_fixed_runtime_surface_contract`

---

## 9. 风险与遗留项

1. 本轮只修正 boundary evidence，不代表 fixed-shadow-only blocker 已消除
2. `non_fixed_runtime_surface_contract` 仍未实现
3. `suite_wide_ledger_cash_policy_decided` 仍保持 deferred-by-design
4. 主项目默认入口、Web、AI surface 仍在 rollout gate 外
5. Windows `tmp_path` 权限问题仍可能影响 targeted pytest，必要时继续使用 direct harness 补充验证

---

## 10. 完成判定

- [x] `fixed_shadow_only_boundary_lifted` 不再声称 shadow entry 仍是 CLI-only
- [x] manifest 能区分 invocation boundary 与 runtime-surface boundary
- [x] manifest 能列出当前 covered / uncovered surfaces
- [x] `adapter_gate` 顶层仍保持 `not_ready`
- [x] 文档已回写
- [x] 验证已执行并记录
