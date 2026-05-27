# Engine V2 execution fill-state transition split plan

**文档状态**: completed
**创建日期**: 2026-05-01
**适用范围**: `projects/engine_v2/` 独立子项目
**主线类型**: debt-stop / no-behavior refactor

---

## 1. 背景

上一轮已完成 run-end orchestration 拆分，`simulator.py` 与 `long_short_simulator.py` 主循环仍保留成功成交后的重复状态推进：

- lineage filled / remaining quantity 记账。
- `_apply_fill_to_state()` 调用后的 cash、pending proceeds、position、margin、borrow / locate 状态回填。
- liquidity / borrow capacity 消耗。
- fill metadata 的 after-state 字段写入与最终 `Fill` 构造。

这些逻辑属于 post-fill state transition，不改变是否成交、成交多少、为何拒单或 gate/manifest 语义，适合继续做无行为拆分。

---

## 2. 目标

1. 将 long-only / long-short 成功成交后的 state transition 拆到独立模块。
2. 保持 fill quantity、FOK/GTC/partial rejection、orderbook pricing、cash/margin/borrow semantics 不变。
3. 让两个 simulator 主循环进一步聚焦 attempt 决策与 instrument-specific fill semantics。
4. 继续保持 rollout gate 关闭。

---

## 3. 本轮范围

- 新增 `src/engine_v2/execution/fill_state_transitions.py`。
- 新增 helper：
  - `apply_long_only_fill_transition()`
  - `apply_long_short_fill_transition()`
- 调整 `simulator.py` 与 `long_short_simulator.py` 调用新 helper。
- 更新当前状态与 docs index。

---

## 4. 非目标 / 不做项

- 不改 fill quantity caps、lot normalization、price path、liquidity depth 或 borrow/locate cap 计算。
- 不改 zero-fill、partial-fill、FOK、GTC expiry 或 control-order rejection semantics。
- 不改 public API、manifest schema、shadow case 或 gate policy。
- 不打开 production/default/Web/AI/main-project surface。

---

## 5. 涉及文件

- `src/engine_v2/execution/fill_state_transitions.py`
- `src/engine_v2/execution/simulator.py`
- `src/engine_v2/execution/long_short_simulator.py`
- `docs/ENGINE_V2_EXECUTION_FILL_STATE_TRANSITION_SPLIT_PLAN_2026-05-01.md`
- `README.md`
- `docs/README.md`
- `docs/ARCHIVE_INDEX.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`

---

## 6. 分步计划

1. 建立 `fill_state_transitions.py`，迁移 long-only / long-short successful-fill state transition。
2. 调整两个 simulator 主文件，保留 rejection / residual decision branch。
3. 跑 compile、execution policy、runtime adapter 与 shadow gate / run-end targeted 回归。
4. 更新当前状态、README 与 docs index。

---

## 7. 实施进度

- [x] 计划文档落盘。
- [x] `fill_state_transitions.py` 拆分完成。
- [x] `simulator.py` / `long_short_simulator.py` 接入 helper 完成。
- [x] focused regression 完成。
- [x] 文档入口更新完成。

---

## 8. 验证记录

已完成：

```powershell
$env:PYTHONPYCACHEPREFIX=(Resolve-Path '.tmp_pyc').Path
python -m py_compile src/engine_v2/execution/fill_state_transitions.py src/engine_v2/execution/simulator.py src/engine_v2/execution/long_short_simulator.py
python -m pytest tests/test_execution_policy.py -q -p no:cacheprovider --basetemp .tmp_pytest_fill_state_execution
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_fill_state_runtime
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract tests/test_cli_shadow.py::test_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence_freezes_adapter_generated_terminal_cash_split tests/test_cli_shadow.py::test_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence_freezes_exact_order_terminal_cash_split tests/test_cli_shadow.py::test_pending_proceeds_carry_at_run_end_divergence_freezes_cash_runtime_without_equity_drift -q -p no:cacheprovider --basetemp D:\tmp\engine_v2_fill_state_shadow
```

结果：

- `py_compile` 通过。
- `tests/test_execution_policy.py` 通过，`66 passed`。
- `tests/test_runtime_adapter.py` 通过，`18 passed`。
- shadow manifest / run-end targeted 回归通过，`4 passed`。
- shadow targeted 在 sandbox 内创建 pytest 临时目录时遇到 `WinError 5`；已升级到沙箱外重跑通过。

---

## 9. 风险与遗留项

- 新 helper 仍调用 policy 内部 `_apply_fill_to_state()`、liquidity / borrow helpers 与 metadata builders；这是有意的内部拆分，不新增 public API。
- 两个 simulator 主循环仍保留 attempt-level decision flow、quantity cap 计算与 residual rejection 分支；后续若继续清债，应优先评估这些决策面是否已有足够稳定的测试覆盖。
- 若后续 shadow smoke 漂移，优先回查本模块的 lineage/accounting threading，不能顺手改 execution semantics。

---

## 10. 完成状态

已完成，等待提交。
