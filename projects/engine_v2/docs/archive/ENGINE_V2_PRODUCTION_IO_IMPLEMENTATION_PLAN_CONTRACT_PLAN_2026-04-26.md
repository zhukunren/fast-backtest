# Engine V2 production IO implementation plan contract plan

**文档状态**: completed
**创建日期**: 2026-04-26
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: limited incubation / production IO implementation plan contract descriptor / no IO implementation

---

## 1. 背景

上一轮 `ENGINE_V2_PRODUCTION_ROLLOUT_OBSERVABILITY_CONTRACT_PLAN_2026-04-26.md` 已冻结 production rollout observability descriptor：

- `ProductionRolloutObservabilityContract` / `describe_production_rollout_observability_contract()` 已可读。
- rollout observability 仍是 descriptor-only，`pipeline_entrypoint = not_implemented`，`callable_entrypoint = not_open`。
- `ProductionRuntimeImplementationBoundaryContract` 已引用 production IO、calendar / corporate action、broker rule profile 与 rollout observability child contracts。
- `rollout_gate = not_ready`，default entrypoint cutover 仍关闭。

继续孵化 V2 时，下一刀先冻结 production IO implementation plan contract descriptor，用机器可读形式描述未来 IO 实现的阶段、工作项、验证门、回滚约束与禁止调用方。本轮仍不实现 production IO，不绑定真实数据源，不打开生产 runtime surface。

---

## 2. 目标

- 新增 `ProductionIOImplementationPlanContract` 与 `describe_production_io_implementation_plan_contract()`。
- 明确 production IO implementation plan 的 phases、required work items、validation gates、rollback constraints、blocked callers 与 non-goals。
- 将 `ProductionIOAdapterContract` 关联到该 implementation plan contract。
- 将 `ProductionRuntimeImplementationBoundaryContract` 的 frozen child contracts 扩展到该 plan descriptor。
- 在 gate assessment 中新增 `production_io_implementation_plan_contract_frozen` readiness item 与 evidence。
- 保持 `implementation_status = not_executed`、`callable_entrypoint = not_open`、`production_runtime_surfaces_closed = blocked`、`rollout_gate = not_ready`。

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
- 不读取、写入、绑定任何真实 production source / sink。
- 不改变 `run_backtest_v2()`、`run_runtime_adapter()`、shadow CLI 或 artifact persistence 行为。
- 不新增 CLI / Web / AI / 主项目 consumer。
- 不打开 callable production runtime entrypoint、default entrypoint cutover 或 rollout gate。
- 不把 plan descriptor 当作实现完成信号；本轮只冻结 plan contract。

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
- `projects/engine_v2/docs/ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-26.md`

---

## 6. 分步计划

1. 新增 production IO implementation plan 常量与 dataclass descriptor。
2. 更新 production IO adapter descriptor 与 implementation boundary descriptor，引用 plan contract。
3. 将新 descriptor 导出到 adapters public API。
4. 更新 gate assessment readiness items 与 blocked surface evidence。
5. 补充 runtime descriptor tests 与 gate manifest 断言。
6. 同步 README / docs 入口与当前状态快照。
7. 执行 focused 验证并提交。

---

## 7. 实施进度

- [x] 确认 V2 子项目当前 tracked 状态干净；非 V2 / engine_v3 改动继续不触碰。
- [x] 用户同意继续孵化 V2。
- [x] 新增 production IO implementation plan descriptor。
- [x] 更新 gate assessment evidence 与测试断言。
- [x] 更新文档入口与当前状态。
- [x] 执行验证。

---

## 8. 验证记录

执行记录：

```powershell
python -m py_compile src/engine_v2/adapters/runtime.py src/engine_v2/adapters/__init__.py src/engine_v2/adapters/gate_assessment.py tests/test_runtime_adapter.py tests/test_cli_shadow.py
```

结果：通过。

```powershell
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_io_implementation_plan_contract_runtime
```

结果：通过，`12 passed, 24 warnings in 0.69s`。

```powershell
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_production_io_implementation_plan_contract_gate
```

结果：通过，`1 passed, 2 warnings in 92.77s`。本轮沿用 `.tmp_pytest_site/sitecustomize.py` 避免 Windows pytest basetemp ACL 问题。

```powershell
python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_io_implementation_plan_contract_core
```

结果：通过，`18 passed, 36 warnings in 0.53s`。

```powershell
git diff --check -- README.md docs/README.md docs/ARCHIVE_INDEX.md docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md docs/ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-26.md src/engine_v2/adapters/runtime.py src/engine_v2/adapters/__init__.py src/engine_v2/adapters/gate_assessment.py tests/test_runtime_adapter.py tests/test_cli_shadow.py
```

结果：通过；仅出现 Git `LF will be replaced by CRLF` 工作区换行提示，无 whitespace error。

---

## 9. 风险与遗留项

- implementation plan contract 不是 production IO 实现；它只能作为下一轮拆分实现前的冻结计划。
- 未来仍需单独实现 source binding、schema validation、result persistence、audit redaction 与 rollback-safe IO cutover。
- calendar / corporate action、broker rule profile 与 rollout observability implementation plans 仍需后续拆分。
- `production_runtime_surfaces_closed` 与 default entrypoint cutover 必须继续 blocked。

---

## 10. 完成状态

本轮 limited incubation 已完成：

- 新增 `ProductionIOImplementationPlanContract` 与 `describe_production_io_implementation_plan_contract()`，冻结 production IO implementation plan 的 machine-readable descriptor。
- `ProductionIOAdapterContract` 现引用 `production_io_implementation_plan_contract`。
- `ProductionRuntimeImplementationBoundaryContract` 现引用该 plan contract，并将其纳入 frozen child contracts。
- gate assessment 新增 `production_io_implementation_plan_contract_frozen` readiness item，并在 `production_runtime_surfaces_closed` blocked evidence 中记录 implementation plan status / entrypoint / validation gates / required work items。
- `implementation_status = not_executed`，`implementation_entrypoint = not_implemented`，`callable_entrypoint = not_open`，`production_runtime_surfaces_closed` 继续 `blocked`，`rollout_gate.status` 继续 `not_ready`。
- 本轮未实现 production IO，未绑定真实 source / sink，未接主项目 runtime chain，未打开 default entrypoint。

下一步建议：继续孵化时先冻结 calendar / corporate action implementation plan、broker rule profile implementation plan 或 rollout observability implementation plan；production IO execution approval 与 default entrypoint cutover 继续延后。
