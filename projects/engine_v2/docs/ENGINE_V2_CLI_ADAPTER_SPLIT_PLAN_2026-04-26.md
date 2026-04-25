# Engine V2 CLI adapter split plan

**文档状态**: completed
**创建日期**: 2026-04-26
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: debt-stop / no-behavior-change refactor

---

## 1. 背景

`docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md` 已经明确：V2 当前 `adapter_gate = ready`，但 `rollout_gate = not_ready`。用户选择继续执行两项建议：

1. 开一轮无行为变更的 `src/engine_v2/adapters/cli.py` 拆分主线。
2. 暂缓 production runtime surface / default entrypoint cutover，先处理结构债。

当前 `src/engine_v2/adapters/cli.py` 已超过 12k 行，混合 case registry、V1 bridge、runner、artifact、manifest 与 gate assessment。继续在该文件上新增 gate / runtime 功能会放大回归风险。

---

## 2. 目标

本轮只做第一刀低风险拆分：

- 把 shadow suite 的 gate assessment 构造逻辑从 `adapters/cli.py` 移到独立模块。
- 保持 `shadow_suite_manifest.json` 的 `gate_assessment` 输出完全兼容。
- 明确继续冻结 rollout：不接 production runtime、不打开默认入口、不修改主项目 consumer。

---

## 3. 本轮范围

- 新增 `src/engine_v2/adapters/gate_assessment.py`。
- 修改 `src/engine_v2/adapters/cli.py`，改为调用新模块。
- 更新 `docs/README.md`、`README.md` 与当前状态快照，记录 debt-stop round 1。
- 更新本计划文档进度与验证记录。

---

## 4. 非目标 / 不做项

- 不新增 shadow case。
- 不改变 `gate_assessment` 字段、status、blocking reasons、readiness_items 或 evidence 语义。
- 不移动 case registry、V1 bridge 或 runner；这些留给后续拆分。
- 不打开 production runtime surface、default entrypoint cutover、web / AI / main-project consumer。
- 不跑超长全量 suite 作为唯一验证；以 py_compile、gate contract 单测与局部 adapter/runtime 单测作为本轮回归。

---

## 5. 涉及文件

- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/src/engine_v2/adapters/gate_assessment.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_CLI_ADAPTER_SPLIT_PLAN_2026-04-26.md`

---

## 6. 分步计划

1. 新建 gate assessment 模块，迁移 `_build_gate_blocker` / `_build_gate_entry` / `_build_gate_check_item` / `_build_shadow_gate_assessment`。
2. 调整 `cli.py` 中 `_build_shadow_suite_manifest()` 调用，显式传入 full-suite case ids、selector、engine modes 与默认输出根目录，避免新模块反向依赖 CLI。
3. 更新文档入口，写明 rollout 继续 deferred。
4. 执行验证并回写结果。
5. 提交本轮 V2 refactor。

---

## 7. 实施进度

- [x] 确认 V2 子项目当前干净；非 V2 根项目 / web 改动按用户确认忽略。
- [x] 选定首刀：gate assessment 拆分，因其相对自包含且被 `test_shadow_suite_manifest_summarizes_coverage_contract` 覆盖。
- [x] 新增 `adapters/gate_assessment.py` 并接入 `cli.py`。
- [x] 更新文档入口与状态快照。
- [x] 执行验证。

---

## 8. 验证方式

```powershell
python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/gate_assessment.py tests/test_cli_shadow.py
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp tmp_pytest_cli_split_gate
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp tmp_pytest_cli_split_runtime
python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp tmp_pytest_cli_split_core
```

---

## 9. 风险与遗留项

- 本轮不拆 case registry 与 V1 bridge，`cli.py` 仍然很大；下一轮应优先拆 `ShadowCase` 定义 / registry / selector contract。
- `gate_assessment.py` 初期仍保留大量 manifest 文案，后续如需要再把 static contract data 提到数据表。
- 全量 `tests` 在上一轮维护中曾 20 分钟超时；本轮继续使用 contract-focused 验证。

---

## 10. 完成状态

本轮 debt-stop round 1 已完成：

- 新增 `src/engine_v2/adapters/gate_assessment.py`，承接 shadow suite manifest 的 gate assessment 构造逻辑。
- `src/engine_v2/adapters/cli.py` 改为显式传入 full-suite case ids、selector、engine modes 与默认输出目录；新模块不反向依赖 CLI registry。
- `src/engine_v2/adapters/cli.py` 从约 12615 行降到约 12006 行，先移出 643 行 gate-assessment surface。
- rollout 继续暂缓：本轮未接 production runtime surface，未打开 default entrypoint，未修改主项目 consumer。
- 文档入口已更新：`README.md`、`docs/README.md`、`docs/ARCHIVE_INDEX.md`、`docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`。

验证记录：

- `python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/gate_assessment.py tests/test_cli_shadow.py` -> 通过。
- `python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp tmp_pytest_cli_split_gate` -> 通过，`1 passed, 2 warnings in 378.10s`。
- `python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp tmp_pytest_cli_split_runtime` -> 通过，`2 passed, 4 warnings in 0.81s`。
- `python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp tmp_pytest_cli_split_core` -> 通过，`18 passed, 36 warnings in 0.83s`。

下一步建议：继续 debt-stop round 2，拆 `ShadowCase` / registry / selector contract；仍不打开 rollout。
