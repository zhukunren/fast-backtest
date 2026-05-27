# Engine V2 execution terminal rejection orchestration split plan

**文档状态**: completed
**创建日期**: 2026-05-03
**适用范围**: `projects/engine_v2/` 独立子项目
**主线类型**: debt-stop / no-behavior refactor

---

## 1. 背景

当前 `simulator.py` 与 `long_short_simulator.py` 已拆出 attempt decision、fill state transition 与 run-end orchestration。两个主循环剩余重复控制流集中在：

- missing next-bar terminal rejection。
- limit marketability / tradability guard preflight。
- FOK insufficient fill terminal rejection。
- zero-fill 与 GTC wait / expire 分支。
- post-fill residual partial rejection 与 GTC terminal expiry。

这些分支决定 attempt 是否继续等待、终止或追加 rejection，但不应改变 cap、fill、cash、borrow、locate、maintenance 或 lineage 语义。

---

## 2. 目标

1. 新增 shared terminal rejection orchestration helper，承接 long-only / long-short 共有的 attempt 终止编排。
2. 保持所有 reason code、message、metadata key、GTC wait 条件、FOK max_fillable_quantity 与 remaining_quantity 写入不变。
3. 让 `simulator.py` 与 `long_short_simulator.py` 主循环继续收敛到 instrument-specific state transition glue。
4. 保持 adapter gate / rollout gate 语义不变，继续禁止 production/default/Web/AI/main-project surface。

---

## 3. 本轮范围

- 新增 `src/engine_v2/execution/terminal_rejections.py`。
- 调整 `src/engine_v2/execution/simulator.py` 与 `src/engine_v2/execution/long_short_simulator.py` 调用 shared helper。
- 更新当前状态与 docs index。
- 执行 focused regression。

---

## 4. 非目标 / 不做项

- 不改 limit marketability 公式。
- 不改 tradability guard reason 优先级。
- 不改 zero / partial fill rejection builder 内部语义。
- 不改 FOK / GTC / IOC / DAY 行为。
- 不新增 shadow case、manifest schema 或 public API。
- 不打开 rollout，也不接主项目入口。

---

## 5. 涉及文件

- `src/engine_v2/execution/terminal_rejections.py`
- `src/engine_v2/execution/simulator.py`
- `src/engine_v2/execution/long_short_simulator.py`
- `docs/ENGINE_V2_EXECUTION_TERMINAL_REJECTION_ORCHESTRATION_SPLIT_PLAN_2026-05-03.md`
- `README.md`
- `docs/README.md`
- `docs/ARCHIVE_INDEX.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`

---

## 6. 分步计划

1. 建立 `terminal_rejections.py`，迁移 shared next-bar context / preflight / terminal rejection orchestration。
2. 调整 long-only simulator 调用 helper，保留 pricing 与 fill transition 本地 glue。
3. 调整 long-short simulator 调用 helper，保留 borrow / locate / short state transition 本地 glue。
4. 跑 compile、execution policy、runtime adapter 与 targeted shadow 回归。
5. 更新当前状态、README 与 docs index。

---

## 7. 实施进度

- [x] 计划文档落盘。
- [x] `terminal_rejections.py` 拆分完成。
- [x] `simulator.py` / `long_short_simulator.py` 接入 helper 完成。
- [x] focused regression 完成。
- [x] 文档入口更新完成。

---

## 8. 验证记录

已完成：

```powershell
python -B -m py_compile src/engine_v2/execution/terminal_rejections.py src/engine_v2/execution/simulator.py src/engine_v2/execution/long_short_simulator.py
python -B -m pytest tests/test_execution_policy.py -q -p no:cacheprovider --basetemp .tmp_pytest_terminal_rejections_execution
python -B -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_terminal_rejections_runtime
python -B -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract tests/test_cli_shadow.py::test_fok_insufficient_depth_divergence_freezes_runtime_rejection_without_curve_drift tests/test_cli_shadow.py::test_shared_bar_liquidity_queue_case_freezes_queue_partial_fill_parity tests/test_cli_shadow.py::test_multi_order_cash_chain_partial_fill_case_freezes_partial_fill_parity_and_rejection -q -p no:cacheprovider --basetemp .tmp_pytest_terminal_rejections_shadow
```

结果：

- `py_compile` 通过。
- `tests/test_execution_policy.py` 通过，`66 passed`。
- `tests/test_runtime_adapter.py` 通过，`19 passed`。
- targeted shadow 回归通过，`4 passed`。

---

## 9. 风险与遗留项

- 该模块只迁移 orchestration，不迁移 cap 计算；如后续回归漂移，优先检查 helper 是否保持 GTC wait 条件与 metadata merge 顺序。
- 两个 simulator 主循环仍保留 pricing、fill metadata 与 state transition glue；后续是否继续拆分需另开计划。

---

## 10. 完成状态

已完成。

- 新增 `src/engine_v2/execution/terminal_rejections.py`。
- `simulator.py` / `long_short_simulator.py` 已改为共享 missing next-bar、limit / tradability preflight、FOK / zero-fill terminal rejection 与 post-fill residual rejection orchestration。
- reason code、message、metadata key、GTC wait / expire 条件、FOK max_fillable_quantity 与 gate 语义保持不变。
- 下一步建议：继续清债时优先评估 simulator pricing / fill metadata glue 是否还有足够收益；否则可暂停清债，转向 descriptor-only rollout observability execution approval 准备。
