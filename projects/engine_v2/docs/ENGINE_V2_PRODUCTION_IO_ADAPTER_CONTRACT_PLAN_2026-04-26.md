# Engine V2 production IO adapter contract plan

**文档状态**: completed
**创建日期**: 2026-04-26
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: limited incubation / production IO adapter contract descriptor / rollout remains closed

---

## 1. 背景

上一轮 `ENGINE_V2_PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_PLAN_2026-04-26.md` 已冻结 production runtime implementation boundary 与 consumer ownership：

- `ProductionRuntimeImplementationBoundaryContract` / `describe_production_runtime_implementation_boundary_contract()` 已可读。
- `ProductionRuntimeConsumerOwnershipContract` / `describe_production_runtime_consumer_ownership_contract()` 已可读。
- production runtime 仍是 descriptor-only，`callable_entrypoint = not_open`，`implementation_entrypoint = not_implemented`。
- `rollout_gate = not_ready`，default entrypoint cutover 仍关闭。

继续孵化 V2 时，下一刀应先拆 production implementation boundary 中最大的 blocker：production IO adapter。该轮只冻结 IO 输入 / 输出 / 确定性 / 安全边界合同，不实现真实生产数据源或持久化，也不接主项目。

---

## 2. 目标

- 新增 `ProductionIOAdapterContract` 与 `describe_production_io_adapter_contract()`。
- 明确 production IO adapter 的 required input channels、output channels、deterministic requirements、open implementation items 与 blocked callers。
- 将 production implementation boundary descriptor 引用 `production_io_adapter_contract`。
- 在 gate assessment 中新增 `production_io_adapter_contract_frozen` readiness item。
- 保持 `production_runtime_surfaces_closed = blocked`、`rollout_gate = not_ready` 与 default entrypoint cutover blocked。

---

## 3. 本轮范围

- 修改 `src/engine_v2/adapters/runtime.py`。
- 修改 `src/engine_v2/adapters/__init__.py`。
- 修改 `src/engine_v2/adapters/gate_assessment.py`。
- 修改 `tests/test_runtime_adapter.py` 与必要的 gate manifest 断言。
- 更新 `README.md`、`docs/README.md`、`docs/ARCHIVE_INDEX.md` 与当前状态快照。

---

## 4. 非目标 / 不做项

- 不实现 production IO adapter。
- 不接数据库、文件系统生产目录、主项目 config 或真实 broker / calendar provider。
- 不接主项目 production runtime chain。
- 不打开 default engine entrypoint。
- 不新增 Web / AI / CLI 主项目 consumer。
- 不修改 `run_backtest_v2()`、`run_runtime_adapter()`、execution、ledger、accounting 或 portfolio 语义。
- 不新增 shadow case。

---

## 5. 涉及文件

- `projects/engine_v2/src/engine_v2/adapters/runtime.py`
- `projects/engine_v2/src/engine_v2/adapters/__init__.py`
- `projects/engine_v2/src/engine_v2/adapters/gate_assessment.py`
- `projects/engine_v2/tests/test_runtime_adapter.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ARCHIVE_INDEX.md`
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_PRODUCTION_IO_ADAPTER_CONTRACT_PLAN_2026-04-26.md`

---

## 6. 分步计划

1. 新增 production IO adapter 常量与 dataclass descriptor。
2. 更新 production implementation boundary descriptor，引用 IO adapter contract。
3. 将新 descriptor 导出到 adapters public API。
4. 更新 gate assessment readiness items 与 evidence。
5. 补充 runtime descriptor tests 与 gate manifest 断言。
6. 同步 README / docs 入口与当前状态快照。
7. 执行 focused 验证并提交。

---

## 7. 实施进度

- [x] 确认 V2 子项目当前无未提交 tracked 改动；非 V2 根项目 / engine_v3 / web 改动继续忽略。
- [x] 用户要求继续孵化 V2。
- [x] 新增 production IO adapter descriptor。
- [x] 更新 production implementation boundary 与 gate assessment evidence。
- [x] 更新测试与文档入口。
- [x] 执行验证。

---

## 8. 验证记录

执行记录：

```powershell
python -m py_compile src/engine_v2/adapters/runtime.py src/engine_v2/adapters/__init__.py src/engine_v2/adapters/gate_assessment.py tests/test_runtime_adapter.py tests/test_cli_shadow.py
```

结果：通过。

```powershell
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_io_adapter_contract_runtime
```

结果：通过，`8 passed, 16 warnings in 1.01s`。

```powershell
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_production_io_adapter_contract_gate
```

结果：通过，`1 passed, 2 warnings in 226.08s`。本轮沿用 `.tmp_pytest_site/sitecustomize.py` 避免 Windows pytest basetemp ACL 问题。

```powershell
python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_io_adapter_contract_core
```

结果：通过，`18 passed, 36 warnings in 0.57s`。

---

## 9. 风险与遗留项

- IO adapter contract 不是 IO adapter 实现；`adapter_entrypoint = not_implemented`，`callable_entrypoint = not_open`。
- 本轮不验证真实 production data schema，只冻结未来 schema / channel / determinism 责任边界。
- calendar / corporate action adapter、broker rule profile 与 rollout observability 仍需后续拆分。

---

## 10. 完成状态

本轮 limited incubation 已完成：

- 新增 `ProductionIOAdapterContract` 与 `describe_production_io_adapter_contract()`，冻结 production IO adapter 的 machine-readable descriptor。
- descriptor 明确 input channels、output channels、determinism requirements、open items 与 blocked callers。
- `ProductionRuntimeImplementationBoundaryContract` 现引用 `production_io_adapter_contract`，并将其记录为 frozen child contract。
- gate assessment 新增 `production_io_adapter_contract_frozen` readiness item。
- `production_runtime_surfaces_closed` 继续保持 `blocked`，`rollout_gate.status` 继续为 `not_ready`。
- 本轮未实现 production IO adapter，未接真实 production source，未接主项目 runtime chain，未打开 default entrypoint。

下一步建议：继续孵化时先拆 calendar / corporate action adapter、broker rule profile、rollout observability，或再写 production IO implementation plan；仍不要打开 default entrypoint cutover。
