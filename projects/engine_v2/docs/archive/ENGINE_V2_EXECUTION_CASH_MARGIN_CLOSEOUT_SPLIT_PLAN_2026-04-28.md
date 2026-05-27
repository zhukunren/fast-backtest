# Engine V2 execution cash margin closeout split plan

**文档状态**: completed
**创建日期**: 2026-04-28
**完成日期**: 2026-04-28
**适用范围**: `projects/engine_v2/` 独立子项目
**主线类型**: debt-stop / no-behavior refactor

---

## 1. 背景

上一轮已完成 orderbook / liquidity helper 拆分，`simulator.py` 从约 3.13k 行降到约 2.68k 行。执行层仍有结构债：

- `src/engine_v2/execution/simulator.py` 仍混合主 simulate loop、cash settlement、margin maintenance、forced closeout 与 rejection metadata。
- `src/engine_v2/execution/long_short_simulator.py` 继续继承 long-only cash / margin helper，并覆盖 long-short borrow / locate 与 short closeout 分支。
- cash / margin closeout helper 与 orderbook / liquidity helper 已有天然边界，适合继续无行为拆分。

当前 V2 gate 仍保持：

- `replace_gate = ready`
- `adapter_gate = ready`
- `rollout_gate = not_ready`

本轮只做无行为拆分，不打开 rollout。

---

## 2. 目标

1. 将 long-only cash settlement、margin maintenance check、forced maintenance closeout 与 closeout rejection helper 从 `simulator.py` 拆到独立模块。
2. 保持 `LongOnlyNextOpenExecutionPolicy` 与 `LongShortNextOpenExecutionPolicy` 外部行为不变。
3. 保持 all-case shadow smoke 与 gate manifest 不变。
4. 为后续拆 long-short borrow / locate 边界留出清晰入口。

---

## 3. 本轮范围

- 新增 `src/engine_v2/execution/cash_margin_closeout.py`。
- 迁移 `_ForcedLiquidationCandidate`。
- 迁移 long-only cash / margin helper methods：
  - `_forced_liquidation_candidates`
  - `_required_closeout_execution_quantity`
  - `_apply_fill_to_state`
  - `_apply_forced_maintenance_liquidations_for_date`
  - `_minimum_liquidation_quantity`
  - `_max_maintenance_quantity`
  - `_required_maintenance_closeout_quantity`
  - `_passes_maintenance_check_for_quantity`
  - `_preview_state_after_fill`
  - `_maintenance_margin_state`
  - `_position_market_value`
  - `_margin_reference_price`
  - `_lookup_bar_on_date`
  - `_resolve_settlement_lag`
  - `_resolve_max_margin_loan`
  - `_resolve_margin_interest_daily_rate`
  - `_resolve_intraday_credit_limit`
  - `_resolve_margin_buffer_ratio`
  - `_resolve_long_maintenance_margin_ratio`
  - `_resolve_short_maintenance_margin_ratio`
  - `_resolve_house_maintenance_margin_buffer_ratio`
  - `_maintenance_closeout_trigger_kind`
  - `_closeout_target_shortfall`
  - `_build_forced_closeout_rejection`
  - `_roll_cash_state_to_execution_date`
- 将 shared date helpers `_resolve_cash_settlement_date` 与 `_trade_dates_after` 迁入新模块，并由 `simulator.py` 兼容 re-export。
- 调整 `simulator.py` 继承 mixin 并保留 existing helper surface。
- 更新当前状态与 docs index。

---

## 4. 非目标 / 不做项

- 不改 cash settlement、intraday credit、margin loan、maintenance margin、forced closeout 数值语义。
- 不改 orderbook price path、liquidity cap、FOK/IOC/limit marketability 行为。
- 不改 short borrow / locate 与 long-short closeout 逻辑。
- 不改 shadow case、manifest schema、gate policy。
- 不打开 production runtime、default cutover、Web / AI / main-project consumer。

---

## 5. 涉及文件

- `src/engine_v2/execution/simulator.py`
- `src/engine_v2/execution/cash_margin_closeout.py`
- `docs/ENGINE_V2_EXECUTION_CASH_MARGIN_CLOSEOUT_SPLIT_PLAN_2026-04-28.md`
- `README.md`
- `docs/README.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`

---

## 6. 分步计划

1. 建立 `cash_margin_closeout.py`，迁移 long-only cash / margin dataclass、date helpers 与 mixin。
2. 调整 `simulator.py` 继承 mixin，并兼容 re-export long-short 仍引用的 helper names。
3. 跑 py_compile、targeted execution tests、manifest gate 与 shadow CLI smoke。
4. 更新文档进度、验证记录和完成状态。
5. 提交保存本轮清债。

---

## 7. 实施进度

- [x] 计划文档落盘。
- [x] `cash_margin_closeout.py` 拆分完成。
- [x] `simulator.py` 接入 mixin 完成。
- [x] 文档入口更新完成。
- [x] 验证完成。

---

## 8. 验证记录

已执行：

```powershell
python -m py_compile src/engine_v2/execution/cash_margin_closeout.py src/engine_v2/execution/orderbook_liquidity.py src/engine_v2/execution/order_control.py src/engine_v2/execution/simulator.py src/engine_v2/execution/long_short_simulator.py tests/test_execution_policy.py tests/test_cli_shadow.py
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

- Mixin 仍调用 orderbook / liquidity mixin 的 `_price_execution_from_depth()` 与 `_liquidity_key()`；本轮只移动边界，不重写 execution semantics。
- `long_short_simulator.py` 继续覆盖 long-short borrow / locate 与 short closeout 分支，必须跑 all-case shadow smoke。
- borrow / locate 仍是后续大文件结构债。

---

## 10. 完成状态

已完成。long-only cash / margin closeout helper 已独立在 `cash_margin_closeout.py`，`LongOnlyNextOpenExecutionPolicy` 通过 `LongOnlyCashMarginCloseoutMixin` 继续暴露原 private helper surface；`simulator.py` 从约 2.68k 行降到约 1.44k 行。`replace_gate = ready`、`adapter_gate = ready`、`rollout_gate = not_ready` 保持不变。
