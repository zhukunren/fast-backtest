# Engine V2 execution run-end orchestration split plan

**文档状态**: completed
**创建日期**: 2026-05-01
**适用范围**: `projects/engine_v2/` 独立子项目
**主线类型**: debt-stop / no-behavior refactor

---

## 1. 背景

上一轮已完成 shared attempt orchestration 拆分，`simulator.py` 与 `long_short_simulator.py` 仍在主循环尾部保留重复的 run-end 收尾逻辑：

- long-only 在最后一个 active execution date 之后继续 roll cash，并对剩余 run dates 触发 forced maintenance closeout。
- long-short 同样 roll cash / borrow fee，并在剩余 run dates 依次触发 locate recall closeout 与 forced maintenance closeout。
- 这段逻辑属于 orchestration glue，不承载新的 fill / pricing / borrow / margin 语义。

本轮继续按清债优先处理，只移动 run-end 收尾流程，不改变 gate、manifest、shadow case 或 rollout 状态。

---

## 2. 目标

1. 将 long-only / long-short run-end cash roll 与 forced closeout orchestration 拆到独立模块。
2. 保持 `LongOnlyNextOpenExecutionPolicy` 与 `LongShortNextOpenExecutionPolicy` 行为不变。
3. 让两个 simulator 主文件继续收敛到 instrument-specific state transition 与 fill semantics。
4. 保持 adapter gate / rollout gate 语义不变，继续禁止 production/default/Web/AI/main-project surface。

---

## 3. 本轮范围

- 新增 `src/engine_v2/execution/run_end_orchestration.py`。
- 新增 helper：
  - `finalize_long_only_run_end()`
  - `finalize_long_short_run_end()`
- 调整 `simulator.py` 与 `long_short_simulator.py` 调用新 helper。
- 更新当前状态与 docs index。

---

## 4. 非目标 / 不做项

- 不改 residual quantity、partial fill、GTC expiry、orderbook pricing 或 rejection semantics。
- 不改 cash / margin / borrow / locate / maintenance closeout helper 内部计算。
- 不改 manifest schema、shadow case、gate policy。
- 不打开 rollout，也不接主项目入口。

---

## 5. 涉及文件

- `src/engine_v2/execution/run_end_orchestration.py`
- `src/engine_v2/execution/simulator.py`
- `src/engine_v2/execution/long_short_simulator.py`
- `docs/ENGINE_V2_EXECUTION_RUN_END_ORCHESTRATION_SPLIT_PLAN_2026-05-01.md`
- `README.md`
- `docs/README.md`
- `docs/ARCHIVE_INDEX.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`

---

## 6. 分步计划

1. 建立 `run_end_orchestration.py`，迁移 long-only / long-short run-end 收尾函数。
2. 调整两个 simulator 主文件，移除重复尾部 block。
3. 跑 compile、execution policy、runtime adapter 与 shadow gate / run-end targeted 回归。
4. 更新当前状态、README 与 docs index。

---

## 7. 实施进度

- [x] 计划文档落盘。
- [x] `run_end_orchestration.py` 拆分完成。
- [x] `simulator.py` / `long_short_simulator.py` 接入 helper 完成。
- [x] focused regression 完成。
- [x] 文档入口更新完成。

---

## 8. 验证记录

已完成：

```powershell
New-Item -ItemType Directory -Force .tmp_pyc | Out-Null
$env:PYTHONPYCACHEPREFIX=(Resolve-Path '.tmp_pyc').Path
python -m py_compile src/engine_v2/execution/run_end_orchestration.py src/engine_v2/execution/simulator.py src/engine_v2/execution/long_short_simulator.py tests/test_execution_policy.py tests/test_runtime_adapter.py tests/test_cli_shadow.py
python -m pytest tests/test_execution_policy.py -q -p no:cacheprovider --basetemp .tmp_pytest_run_end_execution
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_run_end_runtime
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract tests/test_cli_shadow.py::test_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence_freezes_adapter_generated_terminal_cash_split tests/test_cli_shadow.py::test_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence_freezes_exact_order_terminal_cash_split tests/test_cli_shadow.py::test_pending_proceeds_carry_at_run_end_divergence_freezes_cash_runtime_without_equity_drift -q -p no:cacheprovider --basetemp .tmp_pytest_run_end_shadow_elevated
```

结果：

- `py_compile` 通过；默认 `__pycache__` 对新增模块写入被 Windows 拒绝，已用 repo-local `.tmp_pyc` 作为 `PYTHONPYCACHEPREFIX` 完成同一组编译检查。
- `tests/test_execution_policy.py` 通过，`66 passed`。
- `tests/test_runtime_adapter.py` 通过，`18 passed`。
- shadow manifest / run-end targeted 回归通过，`4 passed`。
- 仅第一次 shadow targeted 在 sandbox pytest temp cleanup 阶段遇到 `WinError 5`；已升级到沙箱外并用更长 timeout 重跑通过。

---

## 9. 风险与遗留项

- 新 helper 仍调用 policy 内部 `_roll_cash_state_to_execution_date()` 与 forced closeout helper；这是有意的内部 orchestration split，不新增 public API。
- `simulator.py` / `long_short_simulator.py` 后续主要剩余 residual state transition / fill state mutation surface，可以继续评估是否拆成更小的 state transition helper。
- 若后续 shadow smoke 漂移，优先回查本模块的 run-date iteration 与 state threading，不能顺手改 execution semantics。

---

## 10. 完成状态

已完成，等待提交。
