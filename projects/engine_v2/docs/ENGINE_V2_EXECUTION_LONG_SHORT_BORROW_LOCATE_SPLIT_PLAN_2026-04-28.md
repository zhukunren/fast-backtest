# Engine V2 execution long-short borrow locate split plan

**文档状态**: completed
**创建日期**: 2026-04-28
**完成日期**: 2026-04-28
**适用范围**: `projects/engine_v2/` 独立子项目
**主线类型**: debt-stop / no-behavior refactor

---

## 1. 背景

上一轮已完成 long-only cash / margin closeout helper 拆分，`simulator.py` 从约 2.68k 行降到约 1.44k 行。执行层剩余最大结构债集中在 `long_short_simulator.py`：

- `src/engine_v2/execution/long_short_simulator.py` 仍约 3.0k 行。
- short borrow / locate capacity、locate recall closeout、short borrow fee accrual 与 long-short fill state 更新仍混在主 simulator 文件内。
- long-only cash / margin 与 orderbook / liquidity 已拆成 mixin，long-short borrow / locate 也适合继续无行为拆分。

当前 V2 gate 仍保持：

- `replace_gate = ready`
- `adapter_gate = ready`
- `rollout_gate = not_ready`

本轮只做无行为拆分，不打开 rollout。

---

## 2. 目标

1. 将 long-short fill state、short borrow / locate capacity、locate recall closeout 与 short borrow fee accrual helper 从 `long_short_simulator.py` 拆到独立模块。
2. 保持 `LongShortNextOpenExecutionPolicy` 外部行为不变。
3. 保持 all-case shadow smoke 与 gate manifest 不变。
4. 为后续拆 long-short maintenance closeout 边界留出清晰入口。

---

## 3. 本轮范围

- 新增 `src/engine_v2/execution/long_short_borrow_locate.py`。
- 迁移 shared helper：
  - `_effective_short_borrow_daily_rate`
  - `_short_position_quantity`
- 迁移 long-short borrow / locate helper methods：
  - `_apply_fill_to_state`
  - `_apply_forced_locate_closeouts_for_date`
  - `_resolve_short_borrow_daily_rate`
  - `_locate_capacity_before_order`
  - `_locate_capacity_after_fill`
  - `_borrow_capacity_before_order`
  - `_consume_borrow_capacity`
  - `_roll_cash_state_to_execution_date`
  - `_accrue_short_borrow_fee_for_date`
- 调整 `LongShortNextOpenExecutionPolicy` 继承 mixin 并保留 existing helper surface。
- 更新当前状态与 docs index。

---

## 4. 非目标 / 不做项

- 不改 short borrow tier allocation、locate capacity、borrow capacity、covering power、locate recall closeout、borrow fee accrual 数值语义。
- 不改 long-short maintenance closeout 逻辑。
- 不改 orderbook price path、liquidity cap、FOK/IOC/limit marketability 行为。
- 不改 shadow case、manifest schema、gate policy。
- 不打开 production runtime、default cutover、Web / AI / main-project consumer。

---

## 5. 涉及文件

- `src/engine_v2/execution/long_short_simulator.py`
- `src/engine_v2/execution/long_short_borrow_locate.py`
- `docs/ENGINE_V2_EXECUTION_LONG_SHORT_BORROW_LOCATE_SPLIT_PLAN_2026-04-28.md`
- `README.md`
- `docs/README.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`

---

## 6. 分步计划

1. 建立 `long_short_borrow_locate.py`，迁移 borrow / locate helper functions 与 mixin。
2. 调整 `long_short_simulator.py` 继承 mixin，清理本地重复定义。
3. 跑 py_compile、targeted execution tests、manifest gate 与 shadow CLI smoke。
4. 更新文档进度、验证记录和完成状态。
5. 提交保存本轮清债。

---

## 7. 实施进度

- [x] 计划文档落盘。
- [x] `long_short_borrow_locate.py` 拆分完成。
- [x] `long_short_simulator.py` 接入 mixin 完成。
- [x] 文档入口更新完成。
- [x] 验证完成。

---

## 8. 验证记录

已执行：

```powershell
python -m py_compile src/engine_v2/execution/long_short_borrow_locate.py src/engine_v2/execution/cash_margin_closeout.py src/engine_v2/execution/orderbook_liquidity.py src/engine_v2/execution/order_control.py src/engine_v2/execution/simulator.py src/engine_v2/execution/long_short_simulator.py tests/test_execution_policy.py tests/test_cli_shadow.py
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

- Mixin 仍调用 orderbook / liquidity helper、cash / margin helper 与 long-short maintenance helper；本轮只移动 borrow / locate 边界，不重写 execution semantics。
- `long_short_simulator.py` 仍保留 long-short maintenance closeout 大段逻辑，是下一轮结构债候选。
- 必须跑 all-case shadow smoke，确认 locate recall、borrow capacity 与 cash / margin case manifest 不漂移。

---

## 10. 完成状态

已完成。long-short fill state、locate recall closeout、borrow capacity 与 borrow fee helper 已独立在 `long_short_borrow_locate.py`，`LongShortNextOpenExecutionPolicy` 通过 `LongShortBorrowLocateMixin` 继续暴露原 private helper surface；`long_short_simulator.py` 从约 3.0k 行降到约 2.23k 行。`replace_gate = ready`、`adapter_gate = ready`、`rollout_gate = not_ready` 保持不变。
