# Engine V2 production runtime surface contract plan

**文档状态**: completed
**创建日期**: 2026-04-26
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: limited incubation / production runtime surface contract descriptor / rollout remains closed

---

## 1. 背景

上一轮 limited incubation 已完成 `ENGINE_V2_INTERNAL_RUNTIME_SURFACE_CONTRACT_PLAN_2026-04-26.md`：

- `RuntimeSurfaceContract` / `describe_runtime_surface_contract()` 已冻结 V2 内部 non-fixed runtime adapter surface。
- `RuntimeAdapterRequest` 继续拒绝明确的 production / default / Web / AI / main-project surface tag。
- `adapter_gate = ready`，但 `rollout_gate = not_ready`，production runtime surface 与 default entrypoint cutover 仍关闭。

继续孵化 V2 时，下一步不应直接接主项目生产链路，而应先把 production runtime surface 的 machine-readable contract descriptor 冻结出来，让 manifest 和文档都能清楚表达：production surface 已有合同坐标，但 runtime entrypoint 仍未开放。

---

## 2. 目标

- 在 `src/engine_v2/adapters/runtime.py` 中新增 `ProductionRuntimeSurfaceContract` 与 `describe_production_runtime_surface_contract()`。
- 明确 production runtime surface 的依赖、尚未开放的 entrypoint、必须补齐的 production 边界与 blocked consumer。
- 在 gate assessment 中引用该 descriptor，表达 production runtime surface contract 已冻结，但 production surface 仍未 closed。
- 保持 `rollout_gate = not_ready`，并保留 `production_runtime_surfaces_unclosed` 与 `default_entrypoint_not_open` blockers。
- 不改变 `run_backtest_v2()`、`run_runtime_adapter()` 或任何交易 / 会计语义。

---

## 3. 本轮范围

- 修改 `src/engine_v2/adapters/runtime.py`。
- 修改 `src/engine_v2/adapters/__init__.py`。
- 修改 `src/engine_v2/adapters/gate_assessment.py`。
- 修改 `tests/test_runtime_adapter.py` 与必要的 gate manifest 断言。
- 更新 `README.md`、`docs/README.md`、`docs/ARCHIVE_INDEX.md` 与当前状态快照。

---

## 4. 非目标 / 不做项

- 不接主项目 production runtime chain。
- 不打开 default engine entrypoint。
- 不新增 Web / AI / CLI 主项目 consumer。
- 不把 production runtime surface 标记为可调用或可 rollout。
- 不修改 shadow case、V1 bridge、diff builder、execution、ledger、accounting 或 portfolio 语义。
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
- `projects/engine_v2/docs/ENGINE_V2_PRODUCTION_RUNTIME_SURFACE_CONTRACT_PLAN_2026-04-26.md`

---

## 6. 分步计划

1. 新增 production runtime surface contract 常量与 descriptor。
2. 将 descriptor 导出到 adapters public API。
3. 将 gate assessment 中的 production runtime evidence 从“无坐标”推进为“contract descriptor frozen, rollout closed”。
4. 补充 runtime adapter contract tests 与 gate manifest 断言。
5. 同步 README / docs 入口与当前状态快照。
6. 执行 focused 验证并提交。

---

## 7. 实施进度

- [x] 确认 V2 子项目当前无未提交改动；非 V2 根项目 / web 改动继续忽略。
- [x] 用户明确要求继续孵化 V2。
- [x] 新增 production runtime surface contract descriptor。
- [x] 更新 gate assessment production runtime evidence。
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
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_runtime_surface_contract_runtime
```

结果：通过，`5 passed, 10 warnings in 0.92s`。

```powershell
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_production_runtime_surface_contract_gate
```

结果：Windows pytest basetemp cleanup 触发 `PermissionError: [WinError 5]`，功能断言未作为最终结果采信；随后使用 `.tmp_pytest_site/sitecustomize.py` 临时放宽 pytest mkdir mode 后重跑：

```powershell
$env:PYTHONPATH = (Resolve-Path '.tmp_pytest_site').Path + [IO.Path]::PathSeparator + (Resolve-Path 'src').Path; python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_production_runtime_surface_contract_gate2
```

结果：通过，`1 passed, 2 warnings in 129.07s`。

```powershell
python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_runtime_surface_contract_core
```

结果：通过，`18 passed, 36 warnings in 0.64s`。

---

## 9. 风险与遗留项

- production runtime surface contract descriptor 不是 runtime entrypoint；如果消费方只看名称，可能误以为 production surface 已开放，因此必须在 manifest / README 中反复标注 `rollout_gate = not_ready`。
- 本轮仍不解决 main-project consumer ownership、production IO、calendar / corporate action、margin / short / borrow / house-rule 的实现闭环。
- default entrypoint cutover 仍是单独决策，不随 production contract descriptor 自动开放。

---

## 10. 完成状态

本轮 limited incubation 已完成：

- 新增 `ProductionRuntimeSurfaceContract` 与 `describe_production_runtime_surface_contract()`，冻结 production runtime surface 的 machine-readable descriptor。
- descriptor 明确依赖 `v2_internal_non_fixed_runtime_adapter` / `RuntimeAdapterRequest_to_RuntimeAdapterResult`，但 `callable_entrypoint = not_open`。
- gate assessment 新增 `production_runtime_surface_contract_frozen` readiness item，并把 `production_runtime_surfaces_closed` 继续保持为 `blocked`。
- `rollout_gate.status` 继续为 `not_ready`，blocking reasons 仍为 `production_runtime_surfaces_unclosed` 与 `default_entrypoint_not_open`。
- 本轮未接主项目 production runtime chain，未打开 default entrypoint，未修改 Web / AI / 主项目 consumer。

下一步建议：继续孵化时先拆 production runtime implementation boundary / consumer ownership；不要直接打开 default entrypoint cutover。
