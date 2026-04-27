# Engine V2 gate production evidence split plan

**文档状态**: completed
**创建日期**: 2026-04-27
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: debt-stop / no-behavior gate production evidence split

---

## 1. 背景

上一轮清债已把 production descriptor 从 `src/engine_v2/adapters/runtime.py` 拆到 `production_contracts.py`，`runtime.py` 已恢复为较薄的 V2 内部 runtime adapter 入口。

但 `src/engine_v2/adapters/gate_assessment.py` 仍同时承担三类职责：

- replace / adapter / rollout 三层 gate 组装。
- production descriptor 实例化与 manifest 转换。
- production rollout readiness items 与 `production_runtime_surfaces_closed` 大块 evidence 组装。

如果继续孵化 broker rule profile / rollout observability execution approval descriptor，新增 evidence 还会继续压进 `gate_assessment.py`。因此本轮继续清债，先把 production rollout evidence builder 从 gate assessment 中拆出，保持 manifest 语义完全不变。

---

## 2. 目标

1. 新增 production gate evidence 专属模块，集中 production contracts 的实例化、adapter evidence 片段与 rollout readiness item 构造。
2. 让 `gate_assessment.py` 只保留 gate 主流程和非 production 的 adapter / replace gate 证据。
3. 保持 `shadow_suite_manifest.json` 的 gate 字段、readiness item 顺序、状态、blocker 和 evidence 值不变。
4. 不引入任何 production callable entrypoint，不批准 execution，不改变 rollout gate 关闭状态。

---

## 3. 本轮范围

- 新增 `src/engine_v2/adapters/gate_production_evidence.py`。
- 更新 `src/engine_v2/adapters/gate_assessment.py`，调用新 helper。
- 如需要，补充 focused boundary assertion，确保拆分模块和 manifest contract 没有漂移。
- 更新 README / docs 当前入口与本计划文档。

---

## 4. 非目标 / 不做项

- 不新增 broker rule profile implementation execution approval descriptor。
- 不新增 rollout observability implementation execution approval descriptor。
- 不执行任何 production implementation plan，不授予任何 execution approval。
- 不实现 production IO、calendar / corporate action、broker rule profile 或 observability provider / pipeline。
- 不打开 production runtime callable entrypoint、default entrypoint cutover、Web / AI / 主项目 consumer。
- 不修改 `run_backtest_v2()`、runtime adapter、shadow case registry 或 fixed shadow case 语义。

---

## 5. 涉及文件

- `projects/engine_v2/src/engine_v2/adapters/gate_production_evidence.py`
- `projects/engine_v2/src/engine_v2/adapters/gate_assessment.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ARCHIVE_INDEX.md`
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_GATE_PRODUCTION_EVIDENCE_SPLIT_PLAN_2026-04-27.md`

---

## 6. 分步计划

1. 记录当前工作树状态与 gate assessment 中的 production evidence 边界。
2. 新增 `gate_production_evidence.py`，抽出 production descriptor bundle、adapter production evidence helper 与 rollout production readiness items。
3. 更新 `gate_assessment.py`，移除直接 production descriptor 实例化与大块 rollout production evidence。
4. 运行 py_compile 与 focused tests，必要时用 full-suite manifest smoke 对比 gate 结论。
5. 更新 README / docs / 当前状态快照与本计划进度。
6. 完成后提交保存，不夹带 V2 以外文件。

---

## 7. 实施进度

- [x] 确认 `projects/engine_v2` tracked 状态干净。
- [x] 建立本轮实施文档。
- [x] 抽出 production gate evidence helper。
- [x] 更新 gate assessment 调用边界。
- [x] 更新 README / docs 当前入口。
- [x] 执行验证。
- [x] 回写文档完成状态。

---

## 8. 验证记录

已执行：

```powershell
python -m py_compile src/engine_v2/adapters/gate_assessment.py src/engine_v2/adapters/gate_production_evidence.py tests/test_cli_shadow.py
```

结果：通过。

```powershell
python -m pytest tests/test_runtime_adapter.py tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp .tmp_pytest_gate_production_evidence_split_core
```

结果：`36 passed, 72 warnings in 0.53s`。

```powershell
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_gate_production_evidence_split_gate
```

结果：`1 passed, 2 warnings in 139.53s`。

补充 no-behavior 对比：代码拆分前后各执行一次 full-suite `run_shadow_suite(engine_mode="v2_shadow")` 并对 `gate_assessment` 的 `sort_keys=True` JSON 做文本对比，结果为 `gate_assessment_sorted_json_unchanged`。两次 full-suite 均输出：

```text
117 0 adapter_gate_ready_rollout_gate_closed ready not_ready
```

临时产物清理：本轮新增 `.tmp_pytest_gate_production_evidence_split_gate`、`.tmp_shadow_gate_production_evidence_split_before`、`.tmp_shadow_gate_production_evidence_split_after` 已清理；仓库中仍有上一轮遗留 ignored temp 目录，不进入 git。

---

## 9. 风险与遗留项

- `tests/test_cli_shadow.py` 对 rollout readiness item 的顺序与 evidence 有精确断言；本轮 focused test 与 sorted JSON 对比均确认未漂移。
- Windows 下 focused pytest 本轮未复现 basetemp `PermissionError`；上一轮遗留 ignored temp 目录仍未纳入本轮处理。
- 本轮只拆 production evidence builder；`shadow_case_registry.py` 和执行 / 会计大文件仍是后续结构债。

---

## 10. 完成状态

本轮清债已完成：

- 新增 `src/engine_v2/adapters/gate_production_evidence.py`，集中 `ProductionGateContracts`、production adapter evidence 片段、production rollout readiness items 与 `production_runtime_surfaces_closed` evidence。
- `src/engine_v2/adapters/gate_assessment.py` 不再直接实例化 production descriptor bundle，也不再内联大块 production rollout evidence；主文件从约 `1.11k` 行降到约 `0.64k` 行。
- `shadow_suite_manifest.json` gate 语义不变：sorted JSON 对比确认 `gate_assessment` 未改变，focused manifest test 通过。
- production callable entrypoint、execution approval、implementation plan execution、default cutover、Web / AI / 主项目 consumer 均保持关闭。

下一步建议：继续清债，优先拆 `shadow_case_registry.py` family 或执行 / 会计大文件边界；若恢复孵化，只能继续 descriptor / approval contract，不得打开 rollout。
