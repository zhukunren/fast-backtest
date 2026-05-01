# Engine V2 execution fill rejection split plan

**文档状态**: completed
**创建日期**: 2026-05-01
**完成日期**: 2026-05-01
**适用范围**: `projects/engine_v2/` 独立子项目
**主线类型**: debt-stop / no-behavior refactor

---

## 1. 背景

上一轮已完成 long-short maintenance closeout helper 拆分，`simulator.py` 与 `long_short_simulator.py` 已分别降到约 `1.4k` / `1.2k` 行。执行层剩余结构债主要集中在 zero / partial fill rejection surface：

- `src/engine_v2/execution/simulator.py` 仍保留 long-only `_zero_fill_rejection()` / `_partial_fill_rejection()`。
- `src/engine_v2/execution/long_short_simulator.py` 仍保留 long-short `_zero_fill_rejection()` / `_partial_fill_rejection()`。
- 两处 rejection builder 共享大部分 attempt metadata / next-bar metadata 组装逻辑，但仍各自内嵌在 simulator 主文件底部。

当前 V2 gate 仍保持：

- `replace_gate = ready`
- `adapter_gate = ready`
- `rollout_gate = not_ready`

本轮只做无行为拆分，不打开 rollout。

---

## 2. 目标

1. 将 zero / partial fill rejection builder 从 `simulator.py` 与 `long_short_simulator.py` 拆到独立 execution 模块。
2. 保持 `LongOnlyNextOpenExecutionPolicy` 与 `LongShortNextOpenExecutionPolicy` 的 rejection reason code、message、metadata 行为不变。
3. 保持 execution targeted tests、manifest gate 与 all-case shadow smoke 不变。
4. 让 execution simulator 主文件进一步收敛为 simulate loop / orchestration surface。

---

## 3. 本轮范围

- 新增 `src/engine_v2/execution/fill_rejections.py`。
- 迁移 zero / partial fill rejection shared helper 与 long-only / long-short mixin。
- 调整 `simulator.py`、`long_short_simulator.py` 继承 mixin 并移除本地重复 builder。
- 更新当前状态与 docs index。

---

## 4. 非目标 / 不做项

- 不改 fill quantity 计算、liquidity cap、cash / margin、borrow / locate、maintenance closeout 或 tradability guard 语义。
- 不改 rejection schema、manifest schema、shadow case 或 gate policy。
- 不改 production runtime、default cutover、Web / AI / main-project consumer。
- 不打开 rollout。

---

## 5. 涉及文件

- `src/engine_v2/execution/fill_rejections.py`
- `src/engine_v2/execution/simulator.py`
- `src/engine_v2/execution/long_short_simulator.py`
- `docs/ENGINE_V2_EXECUTION_FILL_REJECTION_SPLIT_PLAN_2026-05-01.md`
- `README.md`
- `docs/README.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`

---

## 6. 分步计划

1. 建立 `fill_rejections.py`，迁移 shared helper 与 long-only / long-short rejection mixin。
2. 调整 `simulator.py` 与 `long_short_simulator.py` 接入 mixin，清理重复定义。
3. 跑 `py_compile`、`tests/test_execution_policy.py`、manifest gate 与 shadow CLI smoke。
4. 更新文档进度、验证记录和完成状态。
5. 提交保存本轮清债。

---

## 7. 实施进度

- [x] 计划文档落盘。
- [x] `fill_rejections.py` 拆分完成。
- [x] `simulator.py` / `long_short_simulator.py` 接入 mixin 完成。
- [x] 文档入口更新完成。
- [x] 验证完成。

---

## 8. 验证记录

已执行：

```powershell
New-Item -ItemType Directory -Force .tmp_pycache | Out-Null
$env:PYTHONPYCACHEPREFIX=(Resolve-Path '.tmp_pycache').Path
python -m py_compile src/engine_v2/execution/fill_rejections.py src/engine_v2/execution/simulator.py src/engine_v2/execution/long_short_simulator.py tests/test_execution_policy.py tests/test_cli_shadow.py
python -m pytest tests/test_execution_policy.py -q
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp=.tmp_pytest_manifest_fill_rejections_20260501
$env:PYTHONPATH=(Resolve-Path 'src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir .tmp_shadow_smoke_fill_rejections_20260501
```

结果：

- `py_compile` 通过；本轮通过 `.tmp_pycache` 避开 Windows 下既有 `__pycache__` 文件占用。
- `tests/test_execution_policy.py`: `66 passed, 133 warnings`。
- shadow CLI all-case smoke 通过：`117` cases，`expected_parity = 52`、`intentional_divergence = 65`、`unexpected_diff_total = 0`、`stage = adapter_gate_ready_rollout_gate_closed`、`replace_gate = ready`、`adapter_gate = ready`、`rollout_gate = not_ready`。
- `test_shadow_suite_manifest_summarizes_coverage_contract` 本轮未能以 `pytest` 形式收口：断言本身未报失败，但 `pytest` 在 session finish 清理 `--basetemp` 目录时持续命中 Windows 临时目录权限异常。作为替代验证，本轮已直接检查 smoke 产出的 `shadow_suite_manifest.json`，确认 suite summary 与 gate assessment 保持不变。

---

## 9. 风险与遗留项

- 新模块会调用 simulator 已有 `_build_order_attempt_metadata()`；需要避免循环依赖，并保持 attempt metadata 结构不变。
- long-short zero fill 与 partial fill 仍包含 short-specific reason code 分支；本轮只抽边界，不统一业务条件。
- `pytest` 的 basetemp 清理在当前 Windows 环境存在权限异常；后续若要恢复该条回归，优先排查临时目录权限与 cleanup hook，而不是误判为 execution 语义漂移。

---

## 10. 完成状态

已完成。shared zero / partial fill rejection builder 已独立在 `fill_rejections.py`，`LongOnlyNextOpenExecutionPolicy` 与 `LongShortNextOpenExecutionPolicy` 继续通过 mixin 暴露原 private helper surface；`simulator.py` 从约 `1.39k` 行降到约 `1.27k` 行，`long_short_simulator.py` 从约 `1.15k` 行降到约 `0.97k` 行。`replace_gate = ready`、`adapter_gate = ready`、`rollout_gate = not_ready` 保持不变。
