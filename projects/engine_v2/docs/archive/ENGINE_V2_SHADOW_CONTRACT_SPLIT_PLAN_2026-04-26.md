# Engine V2 shadow contract split plan

**文档状态**: completed
**创建日期**: 2026-04-26
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: debt-stop round 2 / no-behavior-change refactor

---

## 1. 背景

上一轮 `docs/ENGINE_V2_CLI_ADAPTER_SPLIT_PLAN_2026-04-26.md` 已完成第一刀：把 `gate_assessment` 从 `src/engine_v2/adapters/cli.py` 拆到 `src/engine_v2/adapters/gate_assessment.py`，并继续冻结 `rollout_gate = not_ready`。

当前 `src/engine_v2/adapters/cli.py` 仍约 12006 行，仍混合 shadow case 数据合同、selector / contract-family 规则、case registry、V1 bridge、runner 与 artifact writer。本轮继续执行用户确认的结构债清理，而不是恢复 V2 feature 孵化。

---

## 2. 目标

本轮目标是第二刀低风险拆分：

- 把 shadow case 的数据合同、selector 常量、contract-family manifest helper 从 CLI 模块拆到独立模块。
- 保持 `build_shadow_case_registry()` 和所有具体 case factory 暂时留在 `cli.py`，避免一次性迁移 100+ case construction functions。
- 保持 CLI、Python shadow adapter、suite manifest 与 gate assessment 输出不变。
- 继续暂缓 production runtime surface、default entrypoint cutover 与主项目 consumer 接入。

---

## 3. 本轮范围

- 新增 `src/engine_v2/adapters/shadow_contracts.py`。
- 从 `src/engine_v2/adapters/cli.py` 迁移：
  - `DIFF_CATEGORIES` / `COVERAGE_AXES` / `SHADOW_CASE_SELECTORS`
  - baseline parity floor 与 runtime / exact-order contract-family lookup tables
  - `ShadowEvidenceExpectation` / `ShadowExpectation` / `ShadowCase` / `ShadowRunArtifacts` / `ShadowSuiteArtifacts`
  - case contract manifest builders 与 `_resolve_shadow_case_selector()`
- 更新文档入口与状态快照，记录 debt-stop round 2。

---

## 4. 非目标 / 不做项

- 不迁移具体 `_case_*()` factory 与 `build_shadow_case_registry()`；下一轮再拆 registry 文件。
- 不新增、删除或重命名 shadow case。
- 不改变 selector 输出顺序、manifest 字段、gate status 或 readiness item。
- 不修改 V1 bridge、runner、artifact writer、runtime / ledger / execution 语义。
- 不打开 rollout、production runtime surface 或 default entrypoint。

---

## 5. 涉及文件

- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/src/engine_v2/adapters/shadow_contracts.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ARCHIVE_INDEX.md`
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTRACT_SPLIT_PLAN_2026-04-26.md`

---

## 6. 分步计划

1. 新建 `shadow_contracts.py`，迁移数据合同、selector 常量和 contract-family helper。
2. 调整 `cli.py` imports，继续 re-export 原有 public names，避免测试和外部 repo-local 调用漂移。
3. 更新 README / docs index / archive / status snapshot，说明 round 2 已执行且 rollout 继续关闭。
4. 执行 py_compile、selector-focused tests、gate contract test 与 runtime/core smoke。
5. 清理临时产物并提交本轮 V2 refactor。

---

## 7. 实施进度

- [x] 确认 V2 子项目当前干净；非 V2 根项目 / web 改动按用户确认继续忽略。
- [x] 选定第二刀：shadow data contract + selector / contract-family helper 拆分；具体 case factories 暂留 CLI。
- [x] 新增 `shadow_contracts.py` 并接入 `cli.py`。
- [x] 更新文档入口与状态快照。
- [x] 执行验证。

---

## 8. 验证方式

```powershell
python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/gate_assessment.py src/engine_v2/adapters/shadow_contracts.py tests/test_cli_shadow.py
python -m pytest tests/test_cli_shadow.py::test_cli_selector_supports_cash_runtime_contract_group tests/test_cli_shadow.py::test_cli_selector_supports_runtime_contract_group tests/test_cli_shadow.py::test_cli_selector_supports_replace_gate_contract_group -q -p no:cacheprovider --basetemp tmp_pytest_shadow_contract_split_selectors
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp tmp_pytest_shadow_contract_split_gate
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp tmp_pytest_shadow_contract_split_runtime
python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp tmp_pytest_shadow_contract_split_core
```

---

## 9. 风险与遗留项

- 具体 case factory 和 registry 仍在 `cli.py`，本轮只是为下一轮 registry split 铺路。
- 为降低风险，`shadow_contracts.py` 会先保留部分原 helper 名称，不在本轮做 API rename。
- full `tests` 之前运行时间过长，本轮继续使用 selector + gate contract focused 回归。

---

## 10. 完成状态

本轮 debt-stop round 2 已完成：

- 新增 `src/engine_v2/adapters/shadow_contracts.py`，承接 shadow case 数据合同、selector 常量、contract-family lookup tables 与 selector resolution helper。
- `src/engine_v2/adapters/cli.py` 继续 re-export 既有 public names，测试和 repo-local 调用不需要改入口。
- `src/engine_v2/adapters/shadow.py` 改为直接读取 `shadow_contracts.py` 中的 selector / artifact contract 类型，减少对 CLI 的 contract helper 依赖。
- `src/engine_v2/adapters/cli.py` 从约 12006 行降到约 10872 行；新增 `shadow_contracts.py` 约 1196 行。
- rollout 继续暂缓：本轮未接 production runtime surface，未打开 default entrypoint，未修改主项目 consumer。
- 文档入口已更新：`README.md`、`docs/README.md`、`docs/ARCHIVE_INDEX.md`、`docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`。

验证记录：

- `python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/gate_assessment.py src/engine_v2/adapters/shadow_contracts.py src/engine_v2/adapters/shadow.py tests/test_cli_shadow.py` -> 通过。
- `python -m pytest tests/test_cli_shadow.py::test_cli_selector_supports_cash_runtime_contract_group tests/test_cli_shadow.py::test_cli_selector_supports_runtime_contract_group tests/test_cli_shadow.py::test_cli_selector_supports_replace_gate_contract_group -q -p no:cacheprovider --basetemp tmp_pytest_shadow_contract_split_selectors3` -> 通过，`3 passed, 6 warnings in 379.41s`。
- `python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp tmp_pytest_shadow_contract_split_gate` -> 通过，`1 passed, 2 warnings in 137.17s`。
- `python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp tmp_pytest_shadow_contract_split_runtime2` -> 通过，`2 passed, 4 warnings in 0.61s`。
- `python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp tmp_pytest_shadow_contract_split_core2` -> 通过，`18 passed, 36 warnings in 0.63s`。

下一步建议：继续 debt-stop round 3，拆具体 `_case_*()` factories 与 `build_shadow_case_registry()` 到 registry 模块；仍不打开 rollout。
