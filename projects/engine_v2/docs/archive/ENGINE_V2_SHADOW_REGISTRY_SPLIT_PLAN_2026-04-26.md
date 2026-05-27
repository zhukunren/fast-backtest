# Engine V2 shadow registry split plan

**文档状态**: completed
**创建日期**: 2026-04-26
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: debt-stop round 3 / no-behavior-change refactor

---

## 1. 背景

前两轮 debt-stop 已完成：

- `docs/ENGINE_V2_CLI_ADAPTER_SPLIT_PLAN_2026-04-26.md`：拆出 `gate_assessment.py`。
- `docs/ENGINE_V2_SHADOW_CONTRACT_SPLIT_PLAN_2026-04-26.md`：拆出 `shadow_contracts.py`。

当前继续执行用户确认的结构债清理，不恢复 V2 feature 孵化，也不打开 rollout。第三刀目标是把具体 shadow case factories 与 registry 从 CLI 中移出。

---

## 2. 目标

- 新增 `src/engine_v2/adapters/shadow_case_registry.py`，承接具体 `_case_*()` factories、`build_shadow_case_registry()`、`list_shadow_case_ids()` 与 shadow case construction helper。
- 保持 `src/engine_v2/adapters/cli.py` 作为 CLI / runner / artifact / V1 bridge surface，不再承载 100+ case factory。
- 保持 CLI、Python shadow adapter、selector、suite manifest 与 gate assessment 输出不变。
- 继续暂缓 production runtime surface、default entrypoint cutover 与主项目 consumer 接入。

---

## 3. 本轮范围

- 新增 `src/engine_v2/adapters/shadow_case_registry.py`。
- 修改 `src/engine_v2/adapters/cli.py`，从 registry 模块导入 case registry 与 shared shadow data builders。
- 修改 `src/engine_v2/adapters/shadow.py`，直接从 registry 模块读取 `build_shadow_case_registry()`。
- 移动 `_coerce_trade_date()` / `_coerce_int()` 到 `shadow_contracts.py`，供 registry 与 CLI 共用。
- 更新 README / docs index / archive / current status snapshot。

---

## 4. 非目标 / 不做项

- 不新增、删除或重命名 shadow case。
- 不改变 selector 输出顺序、manifest 字段、gate status 或 readiness item。
- 不修改 V1 bridge、artifact writer、runtime / ledger / execution 语义。
- 不打开 rollout、production runtime surface 或 default entrypoint。
- 不做全量 `tests` 长跑；继续使用 selector + gate contract focused 回归。

---

## 5. 涉及文件

- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/src/engine_v2/adapters/shadow.py`
- `projects/engine_v2/src/engine_v2/adapters/shadow_case_registry.py`
- `projects/engine_v2/src/engine_v2/adapters/shadow_contracts.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ARCHIVE_INDEX.md`
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REGISTRY_SPLIT_PLAN_2026-04-26.md`

---

## 6. 分步计划

1. 新建 `shadow_case_registry.py`，迁移 registry、case factories 与 case construction helper。
2. 调整 `cli.py` imports，继续 re-export 原有 public names，避免测试和 repo-local 调用漂移。
3. 调整 `shadow.py`，减少对 CLI 的 registry 依赖。
4. 更新 README / docs index / archive / status snapshot。
5. 执行 py_compile、selector-focused tests、gate contract test 与 runtime/core smoke。
6. 清理临时产物并提交本轮 V2 refactor。

---

## 7. 实施进度

- [x] 确认 V2 子项目当前干净；非 V2 根项目 / web 改动按用户确认继续忽略。
- [x] 新增 `shadow_case_registry.py` 并接入 `cli.py` / `shadow.py`。
- [x] 保持 CLI 兼容导出：`build_shadow_case_registry()` / `list_shadow_case_ids()` 仍可从 `cli.py` 导入。
- [x] 更新文档入口与状态快照。
- [x] 执行验证。

---

## 8. 验证记录

```powershell
python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/gate_assessment.py src/engine_v2/adapters/shadow_contracts.py src/engine_v2/adapters/shadow_case_registry.py src/engine_v2/adapters/shadow.py tests/test_cli_shadow.py
```

结果：通过。

```powershell
python -m pytest tests/test_cli_shadow.py::test_cli_selector_supports_cash_runtime_contract_group tests/test_cli_shadow.py::test_cli_selector_supports_runtime_contract_group tests/test_cli_shadow.py::test_cli_selector_supports_replace_gate_contract_group -q -p no:cacheprovider --basetemp tmp_pytest_shadow_registry_split_selectors_final
```

结果：通过，`3 passed, 6 warnings in 188.80s`。

```powershell
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp tmp_pytest_shadow_registry_split_gate_final
```

结果：通过，`1 passed, 2 warnings in 88.40s`。

```powershell
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp tmp_pytest_shadow_registry_split_runtime_final
python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp tmp_pytest_shadow_registry_split_core_final
```

结果：分别通过，`2 passed, 4 warnings in 0.58s`；`18 passed, 36 warnings in 0.48s`。

---

## 9. 风险与遗留项

- `shadow_case_registry.py` 现在承载大量 case factory，后续如果继续清理，可按 family 拆成 `shadow_cases_cash.py` / `shadow_cases_execution.py` / `shadow_cases_control.py` 等更小模块。
- `cli.py` 仍承担 runner、artifact writer、V1 bridge 与 suite manifest builder；下一轮可优先拆 runner / artifact surface。
- `rollout_gate` 继续保持 `not_ready`，production runtime surface 与 default entrypoint cutover 不在本轮打开。

---

## 10. 完成状态

本轮完成。`src/engine_v2/adapters/cli.py` 已从约 `10872` 行降到约 `2.7k` 行；新增 `shadow_case_registry.py` 约 `8.2k` 行，下一步可以继续按 family 拆 registry，或转向 runner / artifact surface 拆分。
