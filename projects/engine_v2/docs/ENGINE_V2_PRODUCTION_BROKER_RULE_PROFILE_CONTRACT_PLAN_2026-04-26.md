# Engine V2 production broker rule profile contract plan

**文档状态**: completed
**创建日期**: 2026-04-26
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: limited incubation / production broker rule profile contract descriptor / rollout remains closed

---

## 1. 背景

上一轮 `ENGINE_V2_PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_CONTRACT_PLAN_2026-04-26.md` 已冻结 production calendar / corporate action adapter descriptor：

- `ProductionCalendarCorporateActionAdapterContract` / `describe_production_calendar_corporate_action_adapter_contract()` 已可读。
- calendar / corporate action adapter 仍是 descriptor-only，`adapter_entrypoint = not_implemented`，`callable_entrypoint = not_open`。
- `ProductionRuntimeImplementationBoundaryContract` 已引用 `production_calendar_corporate_action_adapter_contract`。
- `rollout_gate = not_ready`，default entrypoint cutover 仍关闭。

继续孵化 V2 时，下一刀应冻结 production runtime 中影响交易结果和风险边界的 broker rule profile contract，明确费税、保证金、融券、lot / tick、涨跌停、订单类型 / TIF 与账户约束等规则输入和归一化输出。该轮只冻结 descriptor，不实现真实 broker profile provider，也不接主项目。

---

## 2. 目标

- 新增 `ProductionBrokerRuleProfileContract` 与 `describe_production_broker_rule_profile_contract()`。
- 明确 broker rule profile 的 input channels、normalized rule surfaces、determinism requirements、open implementation items 与 blocked callers。
- 将 production implementation boundary descriptor 引用 `production_broker_rule_profile_contract`。
- 在 gate assessment 中新增 `production_broker_rule_profile_contract_frozen` readiness item。
- 保持 `production_runtime_surfaces_closed = blocked`、`rollout_gate = not_ready` 与 default entrypoint cutover blocked。

---

## 3. 本轮范围

- 修改 `src/engine_v2/adapters/runtime.py`。
- 修改 `src/engine_v2/adapters/__init__.py`。
- 修改 `src/engine_v2/adapters/gate_assessment.py`。
- 修改 `tests/test_runtime_adapter.py` 与必要的 gate manifest 断言。
- 更新 `README.md`、`docs/README.md`、`docs/ARCHIVE_INDEX.md` 与当前状态快照。

---

## 4. 非目标 / 不做项

- 不实现 broker rule profile provider。
- 不接真实券商规则、费率、税率、保证金、融券或订单约束数据源。
- 不改变 accounting、execution、long-short simulator 或 order validation 语义。
- 不接主项目 production runtime chain。
- 不打开 default engine entrypoint。
- 不新增 Web / AI / CLI 主项目 consumer。
- 不修改 `run_backtest_v2()` 或 `run_runtime_adapter()` 行为。
- 不新增 shadow case。

---

## 5. 涉及文件

- `projects/engine_v2/src/engine_v2/adapters/runtime.py`
- `projects/engine_v2/src/engine_v2/adapters/__init__.py`
- `projects/engine_v2/src/engine_v2/adapters/gate_assessment.py`
- `projects/engine_v2/tests/test_runtime_adapter.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ARCHIVE_INDEX.md`
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_PRODUCTION_BROKER_RULE_PROFILE_CONTRACT_PLAN_2026-04-26.md`

---

## 6. 分步计划

1. 新增 production broker rule profile 常量与 dataclass descriptor。
2. 更新 production implementation boundary descriptor，引用 broker rule profile contract。
3. 将新 descriptor 导出到 adapters public API。
4. 更新 gate assessment readiness items 与 evidence。
5. 补充 runtime descriptor tests 与 gate manifest 断言。
6. 同步 README / docs 入口与当前状态快照。
7. 执行 focused 验证并提交。

---

## 7. 实施进度

- [x] 确认 V2 子项目当前无未提交 tracked 改动；非 V2 根项目 / engine_v3 / web 改动继续忽略。
- [x] 用户同意继续孵化 V2。
- [x] 新增 production broker rule profile descriptor。
- [x] 更新 production implementation boundary 与 gate assessment evidence。
- [x] 更新测试与文档入口。
- [x] 执行验证。

---

## 8. 验证记录

执行记录：

```powershell
python -m py_compile src/engine_v2/adapters/runtime.py src/engine_v2/adapters/__init__.py src/engine_v2/adapters/gate_assessment.py tests/test_runtime_adapter.py tests/test_cli_shadow.py
```

结果：通过。

```powershell
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_broker_rule_profile_contract_runtime
```

结果：通过，`10 passed, 20 warnings in 0.67s`。

```powershell
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_production_broker_rule_profile_contract_gate
```

结果：通过，`1 passed, 2 warnings in 127.27s`。本轮沿用 `.tmp_pytest_site/sitecustomize.py` 避免 Windows pytest basetemp ACL 问题。

```powershell
python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_broker_rule_profile_contract_core
```

结果：通过，`18 passed, 36 warnings in 0.55s`。

---

## 9. 风险与遗留项

- broker rule profile contract 不是 provider 实现；`provider_entrypoint = not_implemented`，`callable_entrypoint = not_open`。
- 本轮不验证真实券商规则或费率数据，只冻结未来 provider / normalization / determinism 责任边界。
- rollout observability 与 production implementation plan 仍需后续拆分。

---

## 10. 完成状态

本轮 limited incubation 已完成：

- 新增 `ProductionBrokerRuleProfileContract` 与 `describe_production_broker_rule_profile_contract()`，冻结 production broker rule profile 的 machine-readable descriptor。
- descriptor 明确 input channels、normalized rule surfaces、determinism requirements、open items 与 blocked callers。
- `ProductionRuntimeImplementationBoundaryContract` 现引用 `production_broker_rule_profile_contract`，并将其记录为 frozen child contract。
- gate assessment 新增 `production_broker_rule_profile_contract_frozen` readiness item。
- `production_runtime_surfaces_closed` 继续保持 `blocked`，`rollout_gate.status` 继续为 `not_ready`。
- 本轮未实现 broker rule profile provider，未接真实券商规则数据，未接主项目 runtime chain，未打开 default entrypoint。

下一步建议：继续孵化时先拆 rollout observability、production IO implementation plan、calendar / corporate action implementation plan 或 broker rule profile implementation plan；仍不要打开 default entrypoint cutover。
