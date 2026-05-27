# Engine V2 shadow bridge / diff split plan

**文档状态**: completed
**创建日期**: 2026-04-26
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: debt-stop round 5 / no-behavior-change refactor

---

## 1. 背景

上一轮 `ENGINE_V2_SHADOW_RUNNER_ARTIFACT_SPLIT_PLAN_2026-04-26.md` 已完成 debt-stop round 4：`src/engine_v2/adapters/cli.py` 清薄为 argparse / stdout / exit-code surface，runner / artifact / manifest / diff surface 已迁入 `src/engine_v2/adapters/shadow_runner.py`。

当前 `adapter_gate = ready`、`rollout_gate = not_ready`。V2 仍只允许作为 repo-local diagnostics 与 V2 内部 adapter-facing contract 使用，不打开 production runtime surface、default entrypoint cutover 或主项目 consumer。

`shadow_runner.py` 现在约 2.4k 行，仍混合 V1 bridge、V2 result projection、diff builder、artifact 写入与 suite manifest orchestration。本轮继续做一刀有边界的结构债清理，不新增 case / gate / runtime semantics。

---

## 2. 目标

- 新增 `src/engine_v2/adapters/shadow_v1_bridge.py`，承接 repo-local V1 single-symbol / broker / fixed-order bridge 逻辑。
- 新增 `src/engine_v2/adapters/shadow_diff.py`，承接 shadow diff、section compare 与 intentional-divergence evidence check。
- 新增 `src/engine_v2/adapters/shadow_utils.py`，承接 JSON / dataframe serialization、numeric coercion、path resolution 与 shared helper。
- 让 `shadow_runner.py` 聚焦 orchestration、artifact 写入、case / suite manifest 与 V2 result projection。
- 保持既有 CLI public import 兼容：`_build_shadow_diff()`、`run_shadow_suite()`、`run_shadow_case()` 仍可从 `engine_v2.adapters.cli` 导入。

---

## 3. 本轮范围

- 新增 `src/engine_v2/adapters/shadow_v1_bridge.py`。
- 新增 `src/engine_v2/adapters/shadow_diff.py`。
- 新增 `src/engine_v2/adapters/shadow_utils.py`。
- 修改 `src/engine_v2/adapters/shadow_runner.py`。
- 更新 `README.md`、`docs/README.md`、`docs/ARCHIVE_INDEX.md` 与当前状态快照。

---

## 4. 非目标 / 不做项

- 不新增、删除或重命名 shadow case。
- 不改变 selector 输出顺序、manifest 字段、gate status、readiness item、artifact 文件名、diff category 或 exit code 语义。
- 不修改 runtime / ledger / execution 语义。
- 不打开 rollout、production runtime surface、default entrypoint 或主项目 consumer。
- 不在本轮按 case family 拆 `shadow_case_registry.py`。
- 不做全量 `tests` 长跑；继续使用 py_compile、selector / gate contract、runtime/core focused 回归。

---

## 5. 涉及文件

- `projects/engine_v2/src/engine_v2/adapters/shadow_runner.py`
- `projects/engine_v2/src/engine_v2/adapters/shadow_v1_bridge.py`
- `projects/engine_v2/src/engine_v2/adapters/shadow_diff.py`
- `projects/engine_v2/src/engine_v2/adapters/shadow_utils.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ARCHIVE_INDEX.md`
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_BRIDGE_DIFF_SPLIT_PLAN_2026-04-26.md`

---

## 6. 分步计划

1. 新建 `shadow_utils.py`，迁移 shared serialization / numeric / path helper。
2. 新建 `shadow_v1_bridge.py`，迁移 `_run_v1_case()` 及其 V1 bridge helper。
3. 新建 `shadow_diff.py`，迁移 `_build_shadow_diff()` 及 diff helper。
4. 精简 `shadow_runner.py` imports 与职责，保留 orchestration、manifest、V2 projection。
5. 更新 README / docs index / archive / status snapshot。
6. 执行 py_compile、selector-focused tests、gate contract test 与 runtime/core smoke。
7. 回写验证结果与完成状态。

---

## 7. 实施进度

- [x] 确认 V2 子项目当前干净；非 V2 根项目 / web 改动继续忽略。
- [x] 采纳“再清一刀关键债，然后恢复有限孵化”的下一步判断。
- [x] 新增 `shadow_utils.py`、`shadow_v1_bridge.py`、`shadow_diff.py` 并接入 `shadow_runner.py`。
- [x] 保持 CLI 兼容导出：`_build_shadow_diff()` 仍可从 `cli.py` 经 `shadow_runner.py` 导入。
- [x] 更新文档入口与状态快照。
- [x] 执行验证。

---

## 8. 验证记录

执行记录：

```powershell
python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/shadow_runner.py src/engine_v2/adapters/shadow_v1_bridge.py src/engine_v2/adapters/shadow_diff.py src/engine_v2/adapters/shadow_utils.py src/engine_v2/adapters/shadow.py tests/test_cli_shadow.py
```

结果：通过。

```powershell
$env:PYTHONPATH=(Resolve-Path '.tmp_pytest_site').Path
python -m pytest tests/test_cli_shadow.py::test_cli_selector_supports_v1_and_v2_modes tests/test_cli_shadow.py::test_shadow_adapter_runs_single_case_without_cli_argparse tests/test_cli_shadow.py::test_cli_selector_supports_cash_runtime_contract_group tests/test_cli_shadow.py::test_cli_selector_supports_runtime_contract_group tests/test_cli_shadow.py::test_cli_selector_supports_replace_gate_contract_group -q -p no:cacheprovider --basetemp .tmp_pytest_shadow_bridge_diff_split_selectors
```

结果：通过，`5 passed, 10 warnings in 350.31s`。

```powershell
$env:PYTHONPATH=(Resolve-Path '.tmp_pytest_site').Path
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_shadow_bridge_diff_split_gate
```

结果：通过，`1 passed, 2 warnings in 136.01s`。

```powershell
$env:PYTHONPATH=(Resolve-Path '.tmp_pytest_site').Path
python -m pytest tests/test_runtime_adapter.py tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp .tmp_pytest_shadow_bridge_diff_split_core
```

结果：通过，`20 passed, 40 warnings in 0.62s`。

说明：本机 Windows sandbox 下，pytest 默认 `tmp_path` 会通过 `os.mkdir(..., mode=0o700)` 创建当前用户不可读目录；本轮测试临时加入 `.tmp_pytest_site/sitecustomize.py`，仅用于把 pytest 临时目录创建 mode 改为可访问，不改变被测代码。

---

## 9. 风险与遗留项

- 本轮不改变 bridge 语义，只迁移模块边界；如果出现 diff，应视为 refactor 回归。
- `shadow_case_registry.py` 仍是最大文件，后续可按 family 拆成更小模块。
- `execution/simulator.py` 与 `execution/long_short_simulator.py` 仍是后续 runtime 结构债，不在本轮触碰。
- `rollout_gate` 继续保持 `not_ready`。

---

## 10. 完成状态

本轮 debt-stop round 5 已完成：

- 新增 `src/engine_v2/adapters/shadow_v1_bridge.py`，承接 repo-local V1 single-symbol / broker / fixed-order bridge 逻辑。
- 新增 `src/engine_v2/adapters/shadow_diff.py`，承接 `_build_shadow_diff()`、section compare 与 intentional-divergence evidence check。
- 新增 `src/engine_v2/adapters/shadow_utils.py`，承接 JSON / dataframe serialization、numeric coercion、path resolution 与 shared helper。
- `src/engine_v2/adapters/shadow_runner.py` 已收缩为 orchestration、artifact 写入、case / suite manifest 与 V2 result projection；从约 `2.4k` 行降到约 `0.7k` 行。
- CLI 兼容导出保持不变，rollout 继续暂缓：本轮未接 production runtime surface，未打开 default entrypoint，未修改主项目 consumer。

下一步建议：可以恢复有限 V2 孵化，先写内部 runtime-surface contract 计划；如果继续清债，则优先按 family 拆 `shadow_case_registry.py`。
