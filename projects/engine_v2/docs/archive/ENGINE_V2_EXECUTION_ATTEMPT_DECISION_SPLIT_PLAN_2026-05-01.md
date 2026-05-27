# Engine V2 execution attempt decision split plan

**文档状态**: completed
**创建日期**: 2026-05-01
**适用范围**: `projects/engine_v2/` 独立子项目
**主线类型**: debt-stop / no-behavior refactor

---

## 1. 背景

上一轮已完成 successful-fill state transition 拆分，`simulator.py` 与 `long_short_simulator.py` 主循环剩余的重复债主要集中在 attempt-level quantity / rejection decision surface：

- 成交前资金、pending proceeds、intraday credit、margin headroom 与 maintenance snapshot。
- liquidity / cash / position / borrow / locate / maintenance 上限计算。
- fill quantity 归一化、FOK / zero-fill / partial-fill rejection 所需 metadata threading。
- 成交前 fill metadata 与 short borrow rate tier metadata 构造。

这些逻辑决定“最多能成交多少”和“失败证据如何表达”，但本轮只做搬迁和薄封装，不改变任何 cap 公式、rejection reason、metadata key、manifest 或 gate 语义。

---

## 2. 目标

1. 将 long-only / long-short attempt-level quantity cap 与 before-state metadata 构造拆到独立模块。
2. 保持 FOK、GTC expiry、zero-fill、partial-fill、borrow / locate / maintenance cap 行为不变。
3. 让两个 simulator 主循环继续收敛到 attempt orchestration 与 control-flow glue。
4. 保持 adapter gate / rollout gate 语义不变，继续禁止 production/default/Web/AI/main-project surface。

---

## 3. 本轮范围

- 新增 `src/engine_v2/execution/attempt_decisions.py`。
- 新增 helper：
  - `decide_long_only_attempt_quantity()`
  - `decide_long_short_attempt_quantity()`
  - `build_long_only_fill_metadata()`
  - `build_long_short_borrow_rate_metadata()`
  - `build_long_short_fill_metadata()`
- 调整 `simulator.py` 与 `long_short_simulator.py` 调用新 helper。
- 将 long-short maintenance closeout 对 `_ForcedLiquidationCandidate` 的依赖改为直接来自 `cash_margin_closeout.py`，避免继续通过 `simulator.py` 间接 re-export。
- 更新当前状态与 docs index。

---

## 4. 非目标 / 不做项

- 不改 cap 优先级、lot normalization、price path、liquidity depth 或 borrow / locate 计算。
- 不改 rejection reason、message、metadata schema 或 fill metadata key。
- 不改 public API、shadow case、manifest schema、gate policy。
- 不打开 rollout，也不接主项目入口。

---

## 5. 涉及文件

- `src/engine_v2/execution/attempt_decisions.py`
- `src/engine_v2/execution/simulator.py`
- `src/engine_v2/execution/long_short_simulator.py`
- `src/engine_v2/execution/long_short_maintenance_closeout.py`
- `docs/ENGINE_V2_EXECUTION_ATTEMPT_DECISION_SPLIT_PLAN_2026-05-01.md`
- `README.md`
- `docs/README.md`
- `docs/ARCHIVE_INDEX.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`

---

## 6. 分步计划

1. 建立 `attempt_decisions.py`，迁移 long-only / long-short quantity cap 与 before-state metadata 构造。
2. 调整两个 simulator 主文件，保留 FOK / GTC / zero / partial control-flow 分支。
3. 修正 long-short maintenance closeout 对 shared forced-liquidation candidate 的直接依赖。
4. 跑 compile、execution policy、runtime adapter 与 shadow targeted 回归。
5. 更新当前状态、README 与 docs index。

---

## 7. 实施进度

- [x] 计划文档落盘。
- [x] `attempt_decisions.py` 拆分完成。
- [x] `simulator.py` / `long_short_simulator.py` 接入 helper 完成。
- [x] `_ForcedLiquidationCandidate` 依赖去 simulator re-export 完成。
- [x] focused regression 完成。
- [x] 文档入口更新完成。

---

## 8. 验证记录

已完成：

```powershell
$env:PYTHONPYCACHEPREFIX=(Join-Path (Resolve-Path '.').Path '.tmp_pyc_attempt_decisions')
python -c "import py_compile; files=['src/engine_v2/execution/attempt_decisions.py','src/engine_v2/execution/simulator.py','src/engine_v2/execution/long_short_simulator.py','src/engine_v2/execution/long_short_maintenance_closeout.py']; [py_compile.compile(path, cfile=f'{path}.compile-check.pyc', doraise=True) for path in files]"
python -m pytest tests/test_execution_policy.py -q -p no:cacheprovider --basetemp .tmp_pytest_attempt_decisions_execution
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_attempt_decisions_runtime
python -m pytest tests/test_execution_policy.py::test_long_short_next_open_execution_policy_allocates_borrow_pricing_tiers_across_existing_short tests/test_execution_policy.py::test_long_short_next_open_execution_policy_shares_borrow_capacity_across_same_bar_queue tests/test_execution_policy.py::test_long_short_next_open_execution_policy_caps_later_short_by_locate_headroom -q -p no:cacheprovider --basetemp .tmp_pytest_attempt_decisions_borrow
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract tests/test_cli_shadow.py::test_multi_order_cash_chain_partial_fill_case_freezes_partial_fill_parity_and_rejection tests/test_cli_shadow.py::test_shared_bar_liquidity_queue_case_freezes_queue_partial_fill_parity tests/test_cli_shadow.py::test_fok_insufficient_depth_divergence_freezes_runtime_rejection_without_curve_drift -q -p no:cacheprovider --basetemp D:\tmp\engine_v2_attempt_decisions_shadow
```

结果：

- `py_compile` 通过；由于默认 pycache / repo-local tmp pycache 在 Windows 沙箱内偶发权限失败，本轮使用显式 `cfile=*.compile-check.pyc` 后删除临时 pyc。
- `tests/test_execution_policy.py` 通过，`66 passed`。
- `tests/test_runtime_adapter.py` 通过，`19 passed`。
- long-short borrow / locate targeted 回归通过，`3 passed`。
- shadow manifest / partial / FOK targeted 回归通过，`4 passed`。
- shadow targeted 在 sandbox 内 `--basetemp .tmp_pytest_attempt_decisions_shadow` 于 session finish 遇到 `WinError 5`；已升级到沙箱外并使用 `D:\tmp\engine_v2_attempt_decisions_shadow` 重跑通过。

---

## 9. 风险与遗留项

- 新 helper 仍调用 policy 内部 liquidity、maintenance、borrow / locate helper；这是有意的内部拆分，不新增 public API。
- 两个 simulator 主循环仍保留 limit / tradability / FOK / GTC / residual control-flow 分支；后续若继续清债，应优先评估是否拆 terminal rejection orchestration，而不是改 execution semantics。
- 若后续 shadow smoke 漂移，优先回查本模块的 cap threading 与 fill metadata before-state，不能顺手改 rejection 优先级。

---

## 10. 完成状态

已完成，等待提交。
