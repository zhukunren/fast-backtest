# Engine V2 execution control-order split plan

**文档状态**: completed
**创建日期**: 2026-04-28
**适用范围**: `projects/engine_v2/` 独立子项目
**主线类型**: debt-stop / no-behavior refactor

---

## 1. 背景

上一轮已完成 `shadow_case_registry.py` family 拆分，V2 当前继续保持清债优先。执行层仍有两个主要大文件：

- `src/engine_v2/execution/simulator.py` 约 3.5k 行。
- `src/engine_v2/execution/long_short_simulator.py` 约 2.9k 行。

其中 `simulator.py` 同时承载 long-only execution 主流程、GTC cancel / replace / modify control-order 选择、modify ack event 构造、orderbook / liquidity、cash / margin / forced closeout 等多个边界。control-order 逻辑被 long-only 与 long-short 共享，是低风险优先拆分点。

当前 gate 仍保持：

- `replace_gate = ready`
- `adapter_gate = ready`
- `rollout_gate = not_ready`

本轮只做无行为拆分，不打开 rollout。

---

## 2. 目标

1. 将 long-only / long-short 共用的 GTC control-order helper 从 `simulator.py` 拆到独立模块。
2. 保持 `LongOnlyNextOpenExecutionPolicy` 与 `LongShortNextOpenExecutionPolicy` 外部行为不变。
3. 保持 existing tests、shadow CLI manifest 与 gate assessment 不变。
4. 为后续拆 `orderbook / liquidity`、`cash / margin closeout` 边界留出清晰入口。

---

## 3. 本轮范围

- 新增 `src/engine_v2/execution/order_control.py`。
- 迁移 `_OrderControlAction`、`_OrderModifyAction`、`_SelectedOrderInteractions` 与 control-order helper methods。
- 让 `LongOnlyNextOpenExecutionPolicy` 通过 mixin 继续暴露原 private helper methods。
- 更新 quick-check 文档与当前状态快照。

---

## 4. 非目标 / 不做项

- 不改订单排序、control-order rejection、modify ack event 或 pending GTC 行为。
- 不改 liquidity / orderbook fill 逻辑。
- 不改 cash、margin、settlement、forced closeout 逻辑。
- 不改 long-short borrow / locate 行为。
- 不打开 production runtime、default cutover、Web / AI / main-project consumer。

---

## 5. 涉及文件

- `src/engine_v2/execution/simulator.py`
- `src/engine_v2/execution/order_control.py`
- `docs/ENGINE_V2_EXECUTION_CONTROL_ORDER_SPLIT_PLAN_2026-04-28.md`
- `README.md`
- `docs/README.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`

---

## 6. 分步计划

1. 建立 `order_control.py`，迁移 control action dataclasses 与 mixin。
2. 调整 `simulator.py` 继承 mixin 并保留所需类型 import。
3. 跑 py_compile 与 targeted execution / shadow regressions。
4. 更新文档进度、验证记录和完成状态。
5. 提交保存本轮清债。

---

## 7. 实施进度

- [x] 计划文档落盘。
- [x] `order_control.py` 拆分完成。
- [x] `simulator.py` 接入 mixin 完成。
- [x] 文档入口更新完成。
- [x] 验证完成。

---

## 8. 验证记录

已执行：

```powershell
python -m py_compile src/engine_v2/execution/order_control.py src/engine_v2/execution/simulator.py src/engine_v2/execution/long_short_simulator.py tests/test_execution_policy.py tests/test_cli_shadow.py
python -m pytest tests/test_execution_policy.py -q
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q --basetemp=.tmp_pytest_base
$env:PYTHONPATH=(Resolve-Path 'src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir .tmp_shadow_smoke
```

结果：

- `py_compile` 通过。
- `tests/test_execution_policy.py` 通过：`66 passed, 132 warnings`。
- `test_shadow_suite_manifest_summarizes_coverage_contract` 通过：`1 passed, 2 warnings`。
- shadow CLI all-case smoke 通过：117 cases, all `unexpected_diffs=0`。
- 曾尝试 `python -m pytest tests -q --basetemp=.tmp_pytest_all`，30 分钟超时停在 53% 进度，未输出失败；本轮收口以 execution policy、manifest gate 与 all-case shadow smoke 作为可复现验证。

---

## 9. 风险与遗留项

- Mixin 仍调用 `simulator.py` 中的 `_order_sort_key()` 与 `_priority_metadata_from_order()`；本轮只移动边界，不重写调用关系。
- `_OrderControlAction` 仍被 `simulator.py` 后续 ack / rejection builder 使用，已从新模块导入保持类型一致。
- `simulator.py` 中 orderbook / liquidity 与 cash / margin closeout 仍是后续拆分候选。

---

## 10. 完成状态

已完成。control-order 选择与 modify ack 逻辑已独立在 `order_control.py`，rollout gate 继续关闭。
