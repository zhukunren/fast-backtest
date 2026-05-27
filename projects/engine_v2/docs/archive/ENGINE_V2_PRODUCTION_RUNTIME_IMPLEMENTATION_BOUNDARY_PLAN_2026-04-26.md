# Engine V2 production runtime implementation boundary plan

**文档状态**: completed
**创建日期**: 2026-04-26
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: limited incubation / production runtime implementation boundary and consumer ownership / rollout remains closed

---

## 1. 背景

上一轮 `ENGINE_V2_PRODUCTION_RUNTIME_SURFACE_CONTRACT_PLAN_2026-04-26.md` 已冻结 production runtime surface descriptor：

- `ProductionRuntimeSurfaceContract` / `describe_production_runtime_surface_contract()` 已可读。
- production surface 仍是 descriptor-only，`callable_entrypoint = not_open`。
- `rollout_gate = not_ready`，blocking reasons 仍为 `production_runtime_surfaces_unclosed` 与 `default_entrypoint_not_open`。

继续孵化 V2 时，本轮不直接实现 production runtime 或接主项目，而是把 production runtime 的实现边界与 consumer ownership 继续拆成可机器读取的合同坐标，避免后续把“surface descriptor 已冻结”误读成“生产入口已可调用”。

---

## 2. 目标

- 新增 production runtime implementation boundary descriptor，明确 production entrypoint 仍未实现、未开放。
- 新增 production runtime consumer ownership descriptor，明确 pre-rollout 允许 / 禁止 consumer 与 invocation owner。
- 将 production surface descriptor 引用这两个子合同。
- 在 gate assessment 中新增对应 readiness item，表达两个边界已冻结，但 `production_runtime_surfaces_closed` 仍 blocked。
- 保持 `rollout_gate = not_ready` 与 default entrypoint cutover blocked。

---

## 3. 本轮范围

- 修改 `src/engine_v2/adapters/runtime.py`。
- 修改 `src/engine_v2/adapters/__init__.py`。
- 修改 `src/engine_v2/adapters/gate_assessment.py`。
- 修改 `tests/test_runtime_adapter.py` 与必要的 gate manifest 断言。
- 更新 `README.md`、`docs/README.md`、`docs/ARCHIVE_INDEX.md` 与当前状态快照。

---

## 4. 非目标 / 不做项

- 不实现 callable production runtime entrypoint。
- 不接主项目 production runtime chain。
- 不打开 default engine entrypoint。
- 不新增 Web / AI / CLI 主项目 consumer。
- 不修改 `run_backtest_v2()`、`run_runtime_adapter()`、execution、ledger、accounting 或 portfolio 语义。
- 不新增 shadow case。
- 不把 suite-wide `ledger.cash` 提升为 global expected-parity contract。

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
- `projects/engine_v2/docs/ENGINE_V2_PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_PLAN_2026-04-26.md`

---

## 6. 分步计划

1. 新增 production runtime implementation boundary / consumer ownership 常量与 dataclass descriptor。
2. 更新 `ProductionRuntimeSurfaceContract`，引用两个子合同并收窄 remaining blockers。
3. 将新 descriptor 导出到 adapters public API。
4. 更新 gate assessment readiness items 与 evidence。
5. 补充 runtime descriptor tests 与 gate manifest 断言。
6. 同步 README / docs 入口与当前状态快照。
7. 执行 focused 验证并提交。

---

## 7. 实施进度

- [x] 确认 V2 子项目当前无未提交 tracked 改动；非 V2 根项目 / web 改动继续忽略。
- [x] 用户同意继续孵化 V2。
- [x] 新增 implementation boundary / consumer ownership descriptor。
- [x] 更新 gate assessment evidence。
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
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_runtime_impl_boundary_runtime
```

结果：通过，`7 passed, 14 warnings in 0.51s`。

```powershell
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_production_runtime_impl_boundary_gate
```

结果：通过，`1 passed, 2 warnings in 93.42s`。本轮沿用 `.tmp_pytest_site/sitecustomize.py` 避免 Windows pytest basetemp ACL 问题。

```powershell
python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_runtime_impl_boundary_core
```

结果：通过，`18 passed, 36 warnings in 0.44s`。

---

## 9. 风险与遗留项

- implementation boundary descriptor 不是实现本身；production runtime callable entrypoint 仍不得开放。
- consumer ownership descriptor 只冻结 pre-rollout ownership，不批准主项目 consumer 调用。
- production IO、calendar / corporate action、margin / short / borrow / house-rule profile 与 rollout approval 仍需后续拆分。

---

## 10. 完成状态

本轮 limited incubation 已完成：

- 新增 `ProductionRuntimeImplementationBoundaryContract` 与 `describe_production_runtime_implementation_boundary_contract()`，冻结 production implementation boundary descriptor。
- 新增 `ProductionRuntimeConsumerOwnershipContract` 与 `describe_production_runtime_consumer_ownership_contract()`，冻结 pre-rollout consumer ownership descriptor。
- `ProductionRuntimeSurfaceContract` 现引用两个 frozen child contracts，并继续声明 `callable_entrypoint = not_open`。
- gate assessment 新增 `production_runtime_implementation_boundary_frozen` 与 `production_runtime_consumer_ownership_frozen` readiness items。
- `production_runtime_surfaces_closed` 继续保持 `blocked`，`rollout_gate.status` 继续为 `not_ready`。
- 本轮未实现 production runtime entrypoint，未接主项目 runtime chain，未打开 default entrypoint，未修改 Web / AI / 主项目 consumer。

下一步建议：继续孵化时先拆 production IO adapter、calendar / corporate action adapter、broker rule profile 或 rollout observability contract；仍不要打开 default entrypoint cutover。
