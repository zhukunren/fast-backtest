# Engine V2 runtime production descriptor split plan

**文档状态**: in_progress
**创建日期**: 2026-04-27
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: debt-stop / no-behavior runtime descriptor split

---

## 1. 背景

当前 V2 已处于 `adapter_gate = ready`、`rollout_gate = not_ready`。上一轮有限孵化连续把 production runtime surface、implementation boundary、IO、calendar / corporate action、broker rule profile、rollout observability 以及部分 execution approval descriptor 放入 `src/engine_v2/adapters/runtime.py`。

这使 `runtime.py` 同时承担两类职责：

- V2 内部 non-fixed runtime adapter 的真实可调用入口：`RuntimeAdapterRequest` / `RuntimeAdapterResult` / `run_runtime_adapter()`。
- pre-rollout production descriptor 合同集合：大量 `Production*Contract` dataclass、常量和 `describe_production_*()`。

继续追加孵化 descriptor 会让 `runtime.py`、`gate_assessment.py` 与相关测试进一步膨胀。因此本轮先做无行为变更清债：把 production descriptor surface 从 runtime adapter 入口中拆出。

---

## 2. 目标

1. 新增 production descriptor 专属模块，承载 `Production*Contract`、production 常量和 `describe_production_*()`。
2. 新增共享 runtime surface 常量模块，避免 runtime adapter 与 production descriptor 互相循环引用。
3. 保持现有 public API 兼容：`engine_v2.adapters.runtime` 与 `engine_v2.adapters` 仍可导出既有名称。
4. 更新 gate assessment 内部依赖，让 production descriptor evidence 直接来自新模块。
5. 不改变 shadow manifest 字段、runtime adapter 行为、gate 状态或任何 production rollout 状态。

---

## 3. 本轮范围

- 新增 `src/engine_v2/adapters/runtime_surfaces.py`。
- 新增 `src/engine_v2/adapters/production_contracts.py`。
- 瘦身 `src/engine_v2/adapters/runtime.py`，保留 runtime adapter 入口与向后兼容 re-export。
- 更新 `src/engine_v2/adapters/__init__.py` 与 `src/engine_v2/adapters/gate_assessment.py` 的导入边界。
- 更新 runtime / gate focused tests 需要的 import 断言。
- 更新 README / docs 当前入口和本计划文档。

---

## 4. 非目标 / 不做项

- 不新增 broker rule profile 或 rollout observability execution approval descriptor。
- 不批准任何 production execution，不执行 production implementation plan。
- 不实现 production IO、calendar / corporate action、broker rule profile 或 observability provider / pipeline。
- 不打开 callable production runtime entrypoint、default entrypoint cutover、Web / AI / 主项目 consumer。
- 不修改 `run_backtest_v2()`、execution、accounting、portfolio 或 shadow case 语义。
- 不拆 `shadow_case_registry.py`；该项留到后续清债主线。

---

## 5. 涉及文件

- `projects/engine_v2/src/engine_v2/adapters/runtime_surfaces.py`
- `projects/engine_v2/src/engine_v2/adapters/production_contracts.py`
- `projects/engine_v2/src/engine_v2/adapters/runtime.py`
- `projects/engine_v2/src/engine_v2/adapters/__init__.py`
- `projects/engine_v2/src/engine_v2/adapters/gate_assessment.py`
- `projects/engine_v2/tests/test_runtime_adapter.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ARCHIVE_INDEX.md`
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_RUNTIME_PRODUCTION_DESCRIPTOR_SPLIT_PLAN_2026-04-27.md`

---

## 6. 分步计划

1. 抽出 runtime surface / blocked surface 常量。
2. 抽出 production descriptor 常量、dataclass 与 describe 函数。
3. 让 `runtime.py` 保持 thin runtime adapter 入口，并 re-export 既有 production descriptor API。
4. 更新 package-level exports 与 gate assessment imports。
5. 补充 focused API boundary 断言。
6. 执行 py_compile、runtime/core tests、gate manifest focused test。
7. 更新 README / docs / 当前状态快照。

---

## 7. 实施进度

- [x] 确认 `projects/engine_v2` tracked 状态干净。
- [x] 建立本轮实施文档。
- [x] 抽出 runtime surface constants。
- [x] 抽出 production descriptor contracts。
- [x] 更新导入 / re-export / tests。
- [x] 执行验证。
- [x] 回写文档完成状态。

---

## 8. 验证记录

已执行：

```powershell
python -m py_compile src/engine_v2/adapters/runtime_surfaces.py src/engine_v2/adapters/production_contracts.py src/engine_v2/adapters/runtime.py src/engine_v2/adapters/__init__.py src/engine_v2/adapters/gate_assessment.py tests/test_runtime_adapter.py tests/test_cli_shadow.py
```

结果：通过。

```powershell
python -m pytest tests/test_runtime_adapter.py tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp .tmp_pytest_runtime_production_descriptor_split_core
```

结果：`36 passed, 72 warnings in 0.56s`。

```powershell
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_runtime_production_descriptor_split_gate
```

结果：未取得 pytest pass/fail 结论；测试主体运行后在 pytest session finish 清理 `basetemp` 时触发 Windows `PermissionError: [WinError 5] 拒绝访问`。

补充执行等价 full-suite manifest smoke：

```powershell
$env:PYTHONPATH=(Resolve-Path 'src').Path
python -c "from pathlib import Path; from engine_v2.adapters.shadow_runner import run_shadow_suite; root=Path('.tmp_shadow_runtime_descriptor_split_manual'); artifacts=run_shadow_suite(engine_mode='v2_shadow', output_root=root); m=artifacts.suite_manifest; print(m['summary']['case_count'], m['summary']['unexpected_diff_total'], m['gate_assessment']['stage'], m['gate_assessment']['adapter_gate']['status'], m['gate_assessment']['rollout_gate']['status'])"
```

结果：`117 0 adapter_gate_ready_rollout_gate_closed ready not_ready`。

临时产物清理：manual shadow 输出已清理；三个 pytest `basetemp` 目录因相同 Windows permission 问题仍无法删除，但均位于 ignored `.tmp*` / `tmp*` 路径，不进入 git。

---

## 9. 风险与遗留项

- `runtime.py` 需要继续 re-export 旧名称，避免破坏既有 adapter imports。
- `gate_assessment.py` 仍偏大；本轮只调整 production descriptor 依赖，不拆 gate evidence builder。
- `shadow_case_registry.py` 仍是最大结构债，后续应按 family 继续拆。

---

## 10. 完成状态

本轮清债已完成：

- 新增 `src/engine_v2/adapters/runtime_surfaces.py`，集中 runtime / blocked surface 常量。
- 新增 `src/engine_v2/adapters/production_contracts.py`，承载 production descriptor constants、dataclass 与 `describe_production_*()`。
- `src/engine_v2/adapters/runtime.py` 已瘦身为 V2 内部 runtime adapter 入口、`RuntimeSurfaceContract` 与兼容 re-export。
- `src/engine_v2/adapters/gate_assessment.py` 直接依赖 production descriptor module，不再从 runtime adapter module 读取 production contracts。
- `src/engine_v2/adapters/__init__.py` 保持 package-level public API 不变。
- `tests/test_runtime_adapter.py` 新增 split-module 与 runtime re-export manifest 等价断言。
- 未改变 gate 语义：manual full-suite manifest 仍输出 `case_count = 117`、`unexpected_diff_total = 0`、`adapter_gate = ready`、`rollout_gate = not_ready`。

下一步建议：继续清债，优先拆 `gate_assessment.py` 的 production rollout evidence builder，或按 family 拆 `shadow_case_registry.py`。
