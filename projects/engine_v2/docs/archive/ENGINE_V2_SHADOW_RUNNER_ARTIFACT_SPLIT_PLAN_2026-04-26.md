# Engine V2 shadow runner / artifact split plan

**文档状态**: completed
**创建日期**: 2026-04-26
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: debt-stop round 4 / no-behavior-change refactor

---

## 1. 背景

前 3 轮 debt-stop 已完成：

- `ENGINE_V2_CLI_ADAPTER_SPLIT_PLAN_2026-04-26.md`：拆出 `gate_assessment.py`。
- `ENGINE_V2_SHADOW_CONTRACT_SPLIT_PLAN_2026-04-26.md`：拆出 `shadow_contracts.py`。
- `ENGINE_V2_SHADOW_REGISTRY_SPLIT_PLAN_2026-04-26.md`：拆出 `shadow_case_registry.py`。

当前 `adapter_gate = ready`，但 `rollout_gate = not_ready`。V2 仍只允许作为 repo-local diagnostics 与 V2 内部 adapter-facing contract 使用，不打开 production runtime surface、default entrypoint cutover 或主项目 consumer。

`src/engine_v2/adapters/cli.py` 已从 12k+ 行降到约 2.7k 行，但仍承担 CLI、runner、artifact writer、suite manifest、V1 bridge、V2 bridge 与 diff builder 多重职责。本轮继续执行结构债清理，不新增 case / gate / runtime semantics。

---

## 2. 目标

- 新增 `src/engine_v2/adapters/shadow_runner.py`，承接 shadow run orchestration、artifact 写入、case / suite manifest、V1/V2 result 构造与 diff builder。
- 将 `src/engine_v2/adapters/cli.py` 收缩为 argparse / stdout / exit-code adapter surface。
- 保持既有 CLI public import 兼容：`run_shadow_suite()`、`run_shadow_case()`、`_build_shadow_diff()`、`_build_shadow_suite_manifest()` 等仍可从 `engine_v2.adapters.cli` 导入。
- 调整 Python shadow adapter 直接依赖 runner 模块，减少对 CLI 模块的 runtime 依赖。
- 继续暂缓 production runtime surface、default entrypoint cutover 与主项目 consumer 接入。

---

## 3. 本轮范围

- 新增 `src/engine_v2/adapters/shadow_runner.py`。
- 修改 `src/engine_v2/adapters/cli.py`。
- 修改 `src/engine_v2/adapters/shadow.py`。
- 更新 `README.md`、`docs/README.md`、`docs/ARCHIVE_INDEX.md` 与当前状态快照。

---

## 4. 非目标 / 不做项

- 不新增、删除或重命名 shadow case。
- 不改变 selector 输出顺序、manifest 字段、gate status、readiness item、artifact 文件名或 exit code 语义。
- 不修改 runtime / ledger / execution 语义。
- 不打开 rollout、production runtime surface、default entrypoint 或主项目 consumer。
- 不在本轮按 case family 拆 `shadow_case_registry.py`；这留给后续 debt-stop。
- 不做全量 `tests` 长跑；继续使用 py_compile、selector / gate contract、runtime/core focused 回归。

---

## 5. 涉及文件

- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/src/engine_v2/adapters/shadow.py`
- `projects/engine_v2/src/engine_v2/adapters/shadow_runner.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ARCHIVE_INDEX.md`
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_RUNNER_ARTIFACT_SPLIT_PLAN_2026-04-26.md`

---

## 6. 分步计划

1. 新建 `shadow_runner.py`，迁移 runner / artifact / manifest / V1-V2 result / diff helper。
2. 将 `cli.py` 改成薄 CLI surface，并从 runner / contracts / registry 重新导出既有 public names。
3. 调整 `shadow.py` 直接调用 `shadow_runner.run_shadow_suite()`。
4. 更新 README / docs index / archive / status snapshot。
5. 执行 py_compile、selector-focused tests、gate contract test 与 runtime/core smoke。
6. 回写验证结果与完成状态。

---

## 7. 实施进度

- [x] 确认 V2 子项目当前干净；非 V2 根项目 / web 改动继续忽略。
- [x] 采纳“继续清理技术债和结构债，不恢复 V2 feature / rollout 孵化”的下一步判断。
- [x] 新增 `shadow_runner.py` 并接入 `cli.py` / `shadow.py`。
- [x] 保持 CLI 兼容导出：`run_shadow_suite()` / `run_shadow_case()` / `_build_shadow_diff()` / `_build_shadow_suite_manifest()` 仍可从 `cli.py` 导入。
- [x] 更新文档入口与状态快照。
- [x] 执行验证。

---

## 8. 验证记录

执行记录：

```powershell
python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/gate_assessment.py src/engine_v2/adapters/shadow_contracts.py src/engine_v2/adapters/shadow_case_registry.py src/engine_v2/adapters/shadow_runner.py src/engine_v2/adapters/shadow.py tests/test_cli_shadow.py
```

结果：通过。

```powershell
$env:PYTHONPATH=(Resolve-Path '.tmp_pytest_site').Path
python -m pytest tests/test_cli_shadow.py::test_cli_selector_supports_v1_and_v2_modes -q -p no:cacheprovider --basetemp .tmp_pytest_shadow_runner_split_modes
```

结果：通过，`1 passed, 2 warnings in 8.33s`。

```powershell
$env:PYTHONPATH=(Resolve-Path '.tmp_pytest_site').Path
python -m pytest tests/test_cli_shadow.py::test_shadow_adapter_runs_single_case_without_cli_argparse tests/test_cli_shadow.py::test_cli_selector_supports_cash_runtime_contract_group tests/test_cli_shadow.py::test_cli_selector_supports_runtime_contract_group tests/test_cli_shadow.py::test_cli_selector_supports_replace_gate_contract_group -q -p no:cacheprovider --basetemp .tmp_pytest_shadow_runner_split_selectors
```

结果：通过，`4 passed, 8 warnings in 306.87s`。

```powershell
$env:PYTHONPATH=(Resolve-Path '.tmp_pytest_site').Path
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_shadow_runner_split_gate
```

结果：通过，`1 passed, 2 warnings in 134.94s`。

```powershell
$env:PYTHONPATH=(Resolve-Path '.tmp_pytest_site').Path
python -m pytest tests/test_runtime_adapter.py tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp .tmp_pytest_shadow_runner_split_core
```

结果：通过，`20 passed, 40 warnings in 0.60s`。

说明：本机 Windows sandbox 下，pytest 默认 `tmp_path` 会通过 `os.mkdir(..., mode=0o700)` 创建当前用户不可读目录；本轮测试临时加入 `.tmp_pytest_site/sitecustomize.py`，仅用于把 pytest 临时目录创建 mode 改为可访问，不改变被测代码。

---

## 9. 风险与遗留项

- 本轮迁移后，`shadow_runner.py` 可能会临时承载 V1 bridge 与 diff builder；这是为了先把 CLI adapter 清薄，下一轮可继续拆 `shadow_v1_bridge.py` 或 `shadow_diff.py`。
- `shadow_case_registry.py` 仍是最大文件，后续可按 family 拆成 `shadow_cases_cash.py` / `shadow_cases_execution.py` / `shadow_cases_control.py` / `shadow_cases_exact_order.py`。
- `execution/simulator.py` 与 `execution/long_short_simulator.py` 仍是后续 runtime 结构债，不在本轮触碰。
- `rollout_gate` 继续保持 `not_ready`。

---

## 10. 完成状态

本轮 debt-stop round 4 已完成：

- 新增 `src/engine_v2/adapters/shadow_runner.py`，承接 shadow run orchestration、artifact 写入、case / suite manifest、V1/V2 result 构造与 diff builder。
- `src/engine_v2/adapters/cli.py` 已清薄为 argparse / stdout / exit-code adapter surface，并保留旧 import 兼容。
- `src/engine_v2/adapters/shadow.py` 改为直接调用 `shadow_runner.run_shadow_suite()`，不再通过 CLI 模块访问 runner。
- `src/engine_v2/adapters/cli.py` 从约 `2.5k` 行降到约 `95` 行；新增 `shadow_runner.py` 约 `2.4k` 行。
- rollout 继续暂缓：本轮未接 production runtime surface，未打开 default entrypoint，未修改主项目 consumer。

下一步建议：继续 debt-stop round 5，优先拆 `shadow_runner.py` 内的 V1 bridge / diff builder；或按 family 拆 `shadow_case_registry.py`。
