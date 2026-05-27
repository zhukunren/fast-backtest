# Engine V2 execution orderbook liquidity split plan

**文档状态**: completed
**创建日期**: 2026-04-28
**完成日期**: 2026-04-28
**适用范围**: `projects/engine_v2/` 独立子项目
**主线类型**: debt-stop / no-behavior refactor

---

## 1. 背景

上一轮已完成 pending-GTC control-order helper 拆分，`simulator.py` 从约 3.55k 行降到约 3.00k 行。执行层仍有明显结构债：

- `src/engine_v2/execution/simulator.py` 仍约 3.0k 行。
- `src/engine_v2/execution/long_short_simulator.py` 仍约 3.0k 行。
- orderbook / liquidity helper 被 long-only 与 long-short 共用，但仍落在 long-only simulator 主文件内。

当前 V2 gate 仍保持：

- `replace_gate = ready`
- `adapter_gate = ready`
- `rollout_gate = not_ready`

本轮只做无行为拆分，不打开 rollout。

---

## 2. 目标

1. 将 orderbook depth、side-specific price / volume column、liquidity pool、VWAP / depth execution pricing helper 从 `simulator.py` 拆到独立模块。
2. 保持 `LongOnlyNextOpenExecutionPolicy` 与 `LongShortNextOpenExecutionPolicy` 外部行为不变。
3. 保持 all-case shadow smoke 与 gate manifest 不变。
4. 为后续拆 cash / margin closeout 与 borrow / locate 边界留出清晰入口。

---

## 3. 本轮范围

- 新增 `src/engine_v2/execution/orderbook_liquidity.py`。
- 迁移 `_DepthLevel`、`_PricedExecution`。
- 迁移 depth / liquidity helper methods：
  - `_depth_bases_for_side`
  - `_price_column_for_side`
  - `_coerce_reference_price`
  - `_coerce_price_from_column`
  - `_coerce_liquidity_from_column`
  - `_has_multi_level_depth`
  - `_single_level_liquidity_column_for_side`
  - `_depth_levels_for_side`
  - `_effective_depth_levels`
  - `_remaining_depth_levels`
  - `_current_reference_price`
  - `_liquidity_column_for_side`
  - `_liquidity_pool_name`
  - `_liquidity_key`
  - `_max_liquidity_quantity`
  - `_bar_liquidity_capacity`
  - `_executable_liquidity_quantity`
  - `_price_execution_from_depth`
  - `_max_affordable_quantity_from_depth`
  - `_consume_bar_liquidity`
- 调整 `simulator.py` 继承 mixin 并保留 existing helper surface。
- 更新当前状态与 docs index。

---

## 4. 非目标 / 不做项

- 不改 orderbook price path、depth VWAP、volume cap、limit marketability、FOK/IOC 行为。
- 不改 cash、margin、settlement、forced closeout 逻辑。
- 不改 short borrow / locate 逻辑。
- 不改 shadow case、manifest schema、gate policy。
- 不打开 production runtime、default cutover、Web / AI / main-project consumer。

---

## 5. 涉及文件

- `src/engine_v2/execution/simulator.py`
- `src/engine_v2/execution/orderbook_liquidity.py`
- `docs/ENGINE_V2_EXECUTION_ORDERBOOK_LIQUIDITY_SPLIT_PLAN_2026-04-28.md`
- `README.md`
- `docs/README.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`

---

## 6. 分步计划

1. 建立 `orderbook_liquidity.py`，迁移 orderbook / liquidity dataclasses 与 mixin。
2. 调整 `simulator.py` 继承 mixin，清理本地重复定义。
3. 跑 py_compile、targeted execution tests、manifest gate 与 shadow CLI smoke。
4. 更新文档进度、验证记录和完成状态。
5. 提交保存本轮清债。

---

## 7. 实施进度

- [x] 计划文档落盘。
- [x] `orderbook_liquidity.py` 拆分完成。
- [x] `simulator.py` 接入 mixin 完成。
- [x] 文档入口更新完成。
- [x] 验证完成。

---

## 8. 验证记录

已执行：

```powershell
python -m py_compile src/engine_v2/execution/orderbook_liquidity.py src/engine_v2/execution/order_control.py src/engine_v2/execution/simulator.py src/engine_v2/execution/long_short_simulator.py tests/test_execution_policy.py tests/test_cli_shadow.py
python -m pytest tests/test_execution_policy.py -q
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q --basetemp=.tmp_pytest_base
$env:PYTHONPATH=(Resolve-Path 'src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir .tmp_shadow_smoke
```

结果：

- `py_compile` 通过。
- `tests/test_execution_policy.py`: `66 passed, 132 warnings`。
- `test_shadow_suite_manifest_summarizes_coverage_contract`: `1 passed, 2 warnings`。
- shadow CLI all-case smoke: `117` cases，`unexpected_diffs=0`。
- 本轮未重跑完整 `python -m pytest tests -q`；该套件此前耗时较长，当前使用 execution targeted tests + manifest gate + all-case shadow smoke 作为本轮无行为拆分回归。

---

## 9. 风险与遗留项

- Mixin 仍调用 `simulator.py` 中的 `_normalize_fill_quantity()` 与 `_limit_order_is_marketable()`；本轮只移动边界，不重写 execution semantics。
- `long_short_simulator.py` 继续通过继承复用 orderbook / liquidity helper；本轮通过 execution targeted tests 与 all-case shadow smoke 覆盖回归。
- cash / margin closeout 与 borrow / locate 仍是后续大文件结构债。

---

## 10. 完成状态

已完成。orderbook / liquidity helper 已独立在 `orderbook_liquidity.py`，`LongOnlyNextOpenExecutionPolicy` 通过 `LongOnlyOrderbookLiquidityMixin` 继续暴露原 private helper surface；`simulator.py` 从约 3.13k 行降到约 2.68k 行。`replace_gate = ready`、`adapter_gate = ready`、`rollout_gate = not_ready` 保持不变。
