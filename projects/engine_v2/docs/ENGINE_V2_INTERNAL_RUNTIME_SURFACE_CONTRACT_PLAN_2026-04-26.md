# Engine V2 internal runtime surface contract plan

**文档状态**: completed
**创建日期**: 2026-04-26
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: limited incubation / internal runtime surface contract / rollout remains closed

---

## 1. 背景

前 5 轮 debt-stop 已完成 adapter 层的关键结构债收口：

- `ENGINE_V2_CLI_ADAPTER_SPLIT_PLAN_2026-04-26.md`
- `ENGINE_V2_SHADOW_CONTRACT_SPLIT_PLAN_2026-04-26.md`
- `ENGINE_V2_SHADOW_REGISTRY_SPLIT_PLAN_2026-04-26.md`
- `ENGINE_V2_SHADOW_RUNNER_ARTIFACT_SPLIT_PLAN_2026-04-26.md`
- `ENGINE_V2_SHADOW_BRIDGE_DIFF_SPLIT_PLAN_2026-04-26.md`

当前可以从“只清债”切到“有限孵化”：只冻结 V2 内部 runtime surface contract，不打开 production runtime surface、default entrypoint、Web / AI / 主项目 consumer。

---

## 2. 目标

- 在 `src/engine_v2/adapters/runtime.py` 中新增 machine-readable internal runtime surface contract。
- 显式冻结 `v2_internal_non_fixed_runtime_adapter` 的 request / result / entrypoint / blocked rollout surfaces。
- 保持 `run_runtime_adapter(RuntimeAdapterRequest) -> RuntimeAdapterResult` 行为不变。
- 对明确的 production / default / Web / AI / main-project surface tag 做 guardrail 拒绝，避免把内部 adapter 误当 rollout surface 使用。
- 继续保持 `rollout_gate = not_ready`。

---

## 3. 本轮范围

- 修改 `src/engine_v2/adapters/runtime.py`。
- 修改 `src/engine_v2/adapters/__init__.py`。
- 修改 `tests/test_runtime_adapter.py`。
- 更新 `README.md`、`docs/README.md`、`docs/ARCHIVE_INDEX.md` 与当前状态快照。

---

## 4. 非目标 / 不做项

- 不接主项目 production runtime chain。
- 不打开 default engine entrypoint。
- 不接 Web / AI / CLI 主项目 consumer。
- 不改变 `run_backtest_v2()`、execution、ledger、accounting 或 portfolio 语义。
- 不新增 shadow case。
- 不把 suite-wide `ledger.cash` 提升为 global expected-parity contract。

---

## 5. 涉及文件

- `projects/engine_v2/src/engine_v2/adapters/runtime.py`
- `projects/engine_v2/src/engine_v2/adapters/__init__.py`
- `projects/engine_v2/tests/test_runtime_adapter.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ARCHIVE_INDEX.md`
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_INTERNAL_RUNTIME_SURFACE_CONTRACT_PLAN_2026-04-26.md`

---

## 6. 分步计划

1. 新增 `RuntimeSurfaceContract` 与 `describe_runtime_surface_contract()`。
2. 将 runtime adapter surface / count fields / blocked rollout surfaces 抽成常量。
3. 对明确 blocked surface tag 做 request guardrail。
4. 更新 adapters public export。
5. 增加 runtime adapter contract tests。
6. 更新文档入口与状态快照。
7. 执行 focused 验证并提交。

---

## 7. 实施进度

- [x] 确认 V2 子项目当前干净；非 V2 根项目 / web 改动继续忽略。
- [x] 用户同意从清债切到有限孵化。
- [x] 新增 runtime surface contract descriptor。
- [x] 增加 blocked production/default/Web/AI/main-project surface guardrail。
- [x] 更新文档入口与状态快照。
- [x] 执行验证。

---

## 8. 验证记录

执行记录：

```powershell
python -m py_compile src/engine_v2/adapters/runtime.py src/engine_v2/adapters/__init__.py tests/test_runtime_adapter.py
```

结果：通过。

```powershell
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_internal_runtime_surface_contract_runtime
```

结果：通过，`4 passed, 8 warnings in 0.97s`。

```powershell
python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp .tmp_pytest_internal_runtime_surface_contract_core
```

结果：通过，`18 passed, 36 warnings in 0.60s`。

---

## 9. 风险与遗留项

- 本轮只冻结 V2 内部 adapter-facing runtime contract，不代表 production runtime IO 已有主项目级 contract。
- blocked surface guardrail 只防止明确误用，不负责主项目入口迁移。
- rollout blocker 继续是 production runtime surface 与 default entrypoint cutover。

---

## 10. 完成状态

本轮 limited incubation 已完成：

- 新增 `RuntimeSurfaceContract` 与 `describe_runtime_surface_contract()`，以 machine-readable descriptor 冻结 V2 内部 runtime adapter surface。
- `RuntimeAdapterRequest.surface` 继续默认为 `v2_internal_non_fixed_runtime_adapter`。
- 对 `production_runtime_surface`、`default_entrypoint_surface`、`main_project_runtime_chain`、`main_project_cli_entrypoint`、`web_surface`、`ai_surface` 这些明确 rollout surface tag 增加 guardrail，防止误把内部 adapter 当 production surface 使用。
- `run_runtime_adapter(RuntimeAdapterRequest) -> RuntimeAdapterResult` 继续委托 `run_backtest_v2()`，既有 runtime 行为不变。
- rollout 继续暂缓：本轮未接 production runtime chain，未打开 default entrypoint，未修改 Web / AI / 主项目 consumer。

下一步建议：如继续孵化，先写 production runtime surface contract plan；如继续清债，优先按 family 拆 `shadow_case_registry.py`。
