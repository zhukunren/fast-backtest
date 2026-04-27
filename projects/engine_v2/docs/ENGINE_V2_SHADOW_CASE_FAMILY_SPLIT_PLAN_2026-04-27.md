# Engine V2 shadow case family split plan

**文档状态**: completed
**创建日期**: 2026-04-27
**适用范围**: `projects/engine_v2/` 独立子项目
**主线类型**: debt-stop / no-behavior refactor

---

## 1. 背景

`src/engine_v2/adapters/shadow_case_registry.py` 在前序 registry 拆分后仍承载所有 shadow case factory 与 shared construction helper，当前约 7.9k 行，是 adapter 层最大的结构债之一。继续在该文件上追加 case 或 descriptor 容易导致入口事实、case family 与 helper 边界混杂。

当前 V2 gate 仍保持：

- `replace_gate = ready`
- `adapter_gate = ready`
- `rollout_gate = not_ready`

本轮只做无行为拆分，服务后续维护，不打开 rollout。

---

## 2. 目标

1. 将 `shadow_case_registry.py` 缩小为 registry / compatibility entrypoint。
2. 按 case family 拆出 focused modules，降低单文件阅读和变更成本。
3. 保持 `build_shadow_case_registry()`、`list_shadow_case_ids()` 与既有 private builder imports 的兼容。
4. 保持 fixed shadow suite case id、manifest、gate assessment 与 artifact payload 不变。

---

## 3. 本轮范围

- 新增 `src/engine_v2/adapters/shadow_cases/` package。
- 拆出 shared builder helper 到独立模块。
- 按 family 拆出基础 case、control / GTC case、cash / proceeds case、microstructure / limit case、legacy trade-function bridge case。
- 调整 `shadow_case_registry.py` 从 family modules 组装 registry。
- 更新当前入口文档与验证命令。

---

## 4. 非目标 / 不做项

- 不新增、删除或重命名任何 shadow case id。
- 不改变任何 expected-parity / intentional-divergence expectation。
- 不改变 manifest schema、gate policy、runtime adapter、production descriptor 或 rollout gate。
- 不拆 `execution/simulator.py` / `execution/long_short_simulator.py`，该项留给后续清债。
- 不接入 production/default/Web/AI/main-project consumer。

---

## 5. 涉及文件

- `src/engine_v2/adapters/shadow_case_registry.py`
- `src/engine_v2/adapters/shadow_cases/__init__.py`
- `src/engine_v2/adapters/shadow_cases/builders.py`
- `src/engine_v2/adapters/shadow_cases/basic.py`
- `src/engine_v2/adapters/shadow_cases/control.py`
- `src/engine_v2/adapters/shadow_cases/cash.py`
- `src/engine_v2/adapters/shadow_cases/microstructure.py`
- `src/engine_v2/adapters/shadow_cases/trade_function.py`
- `README.md`
- `docs/README.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`

---

## 6. 分步计划

1. 建立 family module 边界与 shared builder 边界。
2. 迁移 case factory 与 helper，保持函数体语义不变。
3. 将 `shadow_case_registry.py` 改为 registry 组装与兼容 re-export。
4. 跑 py_compile、case-id stability、manifest gate 与完整 tests。
5. 更新文档进度、风险和完成状态。

---

## 7. 实施进度

- [x] 计划文档落盘。
- [x] family module 拆分完成。
- [x] registry 兼容入口完成。
- [x] 文档入口更新完成。
- [x] 验证完成。

---

## 8. 验证记录

已执行：

```powershell
python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/gate_assessment.py src/engine_v2/adapters/gate_production_evidence.py src/engine_v2/adapters/shadow_contracts.py src/engine_v2/adapters/shadow_case_registry.py src/engine_v2/adapters/shadow_cases/__init__.py src/engine_v2/adapters/shadow_cases/builders.py src/engine_v2/adapters/shadow_cases/basic.py src/engine_v2/adapters/shadow_cases/control.py src/engine_v2/adapters/shadow_cases/cash.py src/engine_v2/adapters/shadow_cases/microstructure.py src/engine_v2/adapters/shadow_cases/trade_function.py src/engine_v2/adapters/shadow_runner.py src/engine_v2/adapters/shadow_v1_bridge.py src/engine_v2/adapters/shadow_diff.py src/engine_v2/adapters/shadow_utils.py src/engine_v2/adapters/shadow.py tests/test_cli_shadow.py tests/test_runtime_adapter.py
python -m pytest tests/test_cli_shadow.py::test_shadow_case_registry_is_stable -q
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q
python -m pytest tests -q
$env:PYTHONPATH=(Resolve-Path 'src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir .tmp_shadow_smoke
```

结果：

- `py_compile` 通过。
- `test_shadow_case_registry_is_stable` 通过。
- `test_shadow_suite_manifest_summarizes_coverage_contract` 通过。
- `python -m pytest tests -q` 通过：`401 passed, 802 warnings in 670.69s`。
- shadow CLI all-case smoke 通过：`unexpected_diffs=0`，临时 `.tmp_shadow_smoke` 已清理。

---

## 9. 风险与遗留项

- 已通过 py_compile 与 full tests 验证无循环 import。
- Private helper 继续从 `shadow_case_registry.py` re-export，`shadow_runner.py` / `shadow_v1_bridge.py` 兼容性保留。
- `execution/simulator.py` 与 `execution/long_short_simulator.py` 仍是后续大文件结构债。

---

## 10. 完成状态

已完成。`shadow_case_registry.py` 现在只承担 registry 入口与兼容 re-export；具体 case factories 按 family 拆入 `shadow_cases/`，rollout gate 继续关闭。
