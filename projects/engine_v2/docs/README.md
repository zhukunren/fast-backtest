# Engine V2 Docs

本目录存放 V2 独立子项目的当前状态、推进规则、计划文档与历史审计记录。

## 当前入口

1. `ENGINE_V2_PRODUCTION_ROLLOUT_IMPLEMENTATION_2026-05-18.md` - **当前 rollout implementation 主线**：执行 production IO、calendar / corporate action、broker rule、observability、approval 与 default entrypoint cutover 的真实实现。
2. `ENGINE_V2_MAIN_PROJECT_CONSUMER_CUTOVER_PLAN_2026-05-18.md` - **下一条主线计划**：主项目外层 consumer 集成、owner、rollback 与真实 cutover 的实施边界。
3. `ENGINE_V2_INCUBATION_PROGRESS_2026-05-05.md` - **V2孵化进度报告**：当前阶段（rollout_gate_ready）、Gate状态、时间线、下一步行动。
4. `ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md` - **V2架构总览**：Policy-based DDD架构说明、分层设计、与V1对比、为何不采用插件化。
5. `ENGINE_V2_TECH_DEBT_ANALYSIS_2026-05-05.md` - **技术债与结构债分析**：已完成清理、剩余债务、优先级矩阵、建议路线图。
6. `ENGINE_V2_CURRENT_STATUS_2026-04-25.md` - 当前 V2 gate、允许 / 禁止 surface、技术债判断。
7. `ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` - V2 后续主线必须遵守的推进规则，包含优先采用干净方案、避免以最小修改累积技术债和结构债。
8. `ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_CONTRACT_PLAN_2026-05-09.md` - **最近一轮已完成有限孵化主线**：production IO grant evidence artifact manifest submission evidence submission descriptor 已冻结，现仅保留审计价值。
7. `ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_CONTRACT_PLAN_2026-05-08.md` - 上一轮已完成有限孵化主线：production IO grant evidence artifact manifest submission evidence descriptor 已冻结，但 submission evidence / manifest / evidence 未提交、approval / execution / rollout 仍关闭。
8. `ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_CONTRACT_PLAN_2026-05-08.md` - 上一轮已完成有限孵化主线：production IO grant evidence submission artifact manifest descriptor 已冻结，但 manifest / evidence 未提交、approval / execution / rollout 仍关闭。
9. `ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_CONTRACT_PLAN_2026-05-08.md` - 上一轮已完成有限孵化主线：production IO approval grant evidence descriptor 已冻结，但 evidence 未提交、approval / execution / rollout 仍关闭。
10. `ENGINE_V2_PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT_PLAN_2026-05-07.md` - 上一轮已完成有限孵化主线：execution approval grant discussion descriptor 已冻结，grant sequencing 已明确，但 approval / execution / rollout 仍关闭。
11. `ENGINE_V2_TEST_ORDERBOOK_CASE_SPLIT_PLAN_2026-05-05.md` - 最新已完成清债主线：orderbook / liquidity / limit-marketability case 断言已拆到 `tests/test_cli_shadow_orderbook_cases.py`。
12. `ENGINE_V2_TEST_CASH_CASE_SPLIT_PLAN_2026-05-04.md` - 上一轮已完成清债主线：cash / proceeds / settlement case 断言已拆到 `tests/test_cli_shadow_cash_cases.py`。
13. `ENGINE_V2_TEST_CONTROL_CASE_SPLIT_PLAN_2026-05-04.md` - 上一轮已完成清债主线：GTC control-order case 断言已拆到 `tests/test_cli_shadow_control_cases.py`。
14. `ENGINE_V2_TEST_SELECTOR_CONTRACT_SPLIT_PLAN_2026-05-04.md` - 上一轮已完成清债主线：CLI selector contract 断言已拆到 `tests/test_cli_shadow_selectors.py`。
15. `ENGINE_V2_TEST_MANIFEST_CONTRACT_SPLIT_PLAN_2026-05-04.md` - 上一轮已完成清债主线：full-suite manifest contract 断言已拆到 `tests/test_cli_shadow_manifest_contract.py`。
16. `ENGINE_V2_EXECUTION_CONTROL_EVENT_METADATA_SPLIT_PLAN_2026-05-03.md` - 上一轮已完成清债主线：priority metadata、control terminal rejection 与 replace / cancel ack event builders 已拆到 `execution/order_control.py`。
17. `ENGINE_V2_EXECUTION_TERMINAL_REJECTION_ORCHESTRATION_SPLIT_PLAN_2026-05-03.md` - 再上一轮已完成清债主线：terminal rejection orchestration 已拆到 `execution/terminal_rejections.py`。
18. `ENGINE_V2_PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT_PLAN_2026-05-03.md` - 上一轮已完成有限孵化主线：rollout observability implementation execution approval descriptor 已冻结，但 approval / execution / entrypoint 仍关闭。
19. `ENGINE_V2_PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT_PLAN_2026-05-02.md` - 更早一轮已完成有限孵化主线：broker rule profile implementation execution approval descriptor 已冻结，但 approval / execution / entrypoint 仍关闭。
20. `ENGINE_V2_DOCS_ACTIVE_ARCHIVE_STATUS_PLAN_2026-05-01.md` - 已完成 docs 收口主线：stale `active` / `draft` 状态已降级，当前入口与历史索引角色重新收紧。
21. `ENGINE_V2_EXECUTION_ATTEMPT_DECISION_SPLIT_PLAN_2026-05-01.md` - 上一轮已完成清债主线：无行为变更拆分 attempt quantity / before-state metadata decision；`execution/attempt_decisions.py` 承接 long-only / long-short 成交前 cap snapshot。
22. `ARCHIVE_INDEX.md` - 历史计划 / 审计文档索引。

## 近期已完成主线

1. `ENGINE_V2_TEST_ORDERBOOK_CASE_SPLIT_PLAN_2026-05-05.md` - orderbook / liquidity / limit-marketability case 断言已拆到 `tests/test_cli_shadow_orderbook_cases.py`。
2. `ENGINE_V2_TEST_CASH_CASE_SPLIT_PLAN_2026-05-04.md` - cash / proceeds / settlement case 断言已拆到 `tests/test_cli_shadow_cash_cases.py`。
3. `ENGINE_V2_TEST_CONTROL_CASE_SPLIT_PLAN_2026-05-04.md` - GTC control-order case 断言已拆到 `tests/test_cli_shadow_control_cases.py`。
4. `ENGINE_V2_TEST_SELECTOR_CONTRACT_SPLIT_PLAN_2026-05-04.md` - CLI selector contract 断言已拆到 `tests/test_cli_shadow_selectors.py`。
5. `ENGINE_V2_TEST_MANIFEST_CONTRACT_SPLIT_PLAN_2026-05-04.md` - full-suite manifest contract 断言已拆到 `tests/test_cli_shadow_manifest_contract.py`。
6. `ENGINE_V2_EXECUTION_CONTROL_EVENT_METADATA_SPLIT_PLAN_2026-05-03.md` - control event metadata builders 已拆到 `execution/order_control.py`。
7. `ENGINE_V2_EXECUTION_TERMINAL_REJECTION_ORCHESTRATION_SPLIT_PLAN_2026-05-03.md` - terminal rejection orchestration 已拆到 `execution/terminal_rejections.py`。
8. `ENGINE_V2_EXECUTION_RUN_END_ORCHESTRATION_SPLIT_PLAN_2026-05-01.md` - run-end cash / closeout roll orchestration 已拆到 `execution/run_end_orchestration.py`。
9. `ENGINE_V2_EXECUTION_ATTEMPT_ORCHESTRATION_SPLIT_PLAN_2026-05-01.md` - shared simulate-loop entry prep、attempt lineage prelude 与 pending-control finalize 已拆到 `execution/attempt_orchestration.py`。
10. `ENGINE_V2_EXECUTION_LONG_SHORT_MAINTENANCE_CLOSEOUT_SPLIT_PLAN_2026-04-28.md` - long-short maintenance closeout helpers 已拆到 `execution/long_short_maintenance_closeout.py`。
11. `ENGINE_V2_EXECUTION_LONG_SHORT_BORROW_LOCATE_SPLIT_PLAN_2026-04-28.md` - long-short borrow / locate helpers 已拆到 `execution/long_short_borrow_locate.py`。
12. `ENGINE_V2_EXECUTION_CASH_MARGIN_CLOSEOUT_SPLIT_PLAN_2026-04-28.md` - cash / margin closeout helpers 已拆到 `execution/cash_margin_closeout.py`。
13. `ENGINE_V2_EXECUTION_ORDERBOOK_LIQUIDITY_SPLIT_PLAN_2026-04-28.md` - orderbook / liquidity helpers 已拆到 `execution/orderbook_liquidity.py`。
14. `ENGINE_V2_EXECUTION_CONTROL_ORDER_SPLIT_PLAN_2026-04-28.md` - pending-GTC control-order helpers 已拆到 `execution/order_control.py`。
15. 更早的 completed plan / contract / audit docs 统一收纳到 `ARCHIVE_INDEX.md`。

## 当前 Gate 快照

- `stage = rollout_gate_ready`
- `replace_gate = ready`
- `adapter_gate = ready`
- `adapter_gate_policy = ready_with_ledger_cash_caveat`
- `rollout_gate = ready`
- `global_expected_parity_contract = not_frozen`

V2 当前既可作为 repo-local diagnostics 与 V2 内部 adapter-facing contract 使用，也已具备 standalone production-style runtime callable chain。当前 gate assessment / manifest 语义已切换到 rollout ready：production IO、calendar / corporate action、broker rule profile、rollout observability、explicit approval 与 default entrypoint cutover 已在 `projects/engine_v2/` 内形成实现主链；历史 descriptor 仍保留用于审计与回溯。

## 历史文档清理规则

- 旧的 `ENGINE_V2_*_PLAN_*.md` 文件保留为审计链路，不再作为当前事实入口。
- 只有 `ENGINE_V2_CURRENT_STATUS_2026-04-25.md`、`ARCHIVE_INDEX.md` 与 `ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` 允许保留 `active*` 状态；其他 docs 应为 completed 或 historical 状态。
- 当前事实优先读 `ENGINE_V2_CURRENT_STATUS_2026-04-25.md`、manifest contract 与测试断言。
- 如需物理移动或删除历史文档，必须先更新交叉引用和 `ARCHIVE_INDEX.md`，再跑文档 / shadow 回归。

## 快速验证

从 `projects/engine_v2/` 执行：

```powershell
New-Item -ItemType Directory -Force .tmp_pyc | Out-Null
$env:PYTHONPYCACHEPREFIX=(Resolve-Path '.tmp_pyc').Path
python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/gate_assessment.py src/engine_v2/adapters/gate_production_evidence.py src/engine_v2/adapters/shadow_contracts.py src/engine_v2/adapters/shadow_case_registry.py src/engine_v2/adapters/shadow_cases/__init__.py src/engine_v2/adapters/shadow_cases/builders.py src/engine_v2/adapters/shadow_cases/basic.py src/engine_v2/adapters/shadow_cases/control.py src/engine_v2/adapters/shadow_cases/cash.py src/engine_v2/adapters/shadow_cases/microstructure.py src/engine_v2/adapters/shadow_cases/trade_function.py src/engine_v2/adapters/shadow_runner.py src/engine_v2/adapters/shadow_v1_bridge.py src/engine_v2/adapters/shadow_diff.py src/engine_v2/adapters/shadow_utils.py src/engine_v2/adapters/shadow.py src/engine_v2/adapters/runtime.py src/engine_v2/adapters/runtime_surfaces.py src/engine_v2/adapters/production_contracts.py src/engine_v2/execution/terminal_rejections.py src/engine_v2/execution/attempt_decisions.py src/engine_v2/execution/fill_state_transitions.py src/engine_v2/execution/run_end_orchestration.py src/engine_v2/execution/attempt_orchestration.py src/engine_v2/execution/fill_rejections.py src/engine_v2/execution/long_short_maintenance_closeout.py src/engine_v2/execution/long_short_borrow_locate.py src/engine_v2/execution/cash_margin_closeout.py src/engine_v2/execution/orderbook_liquidity.py src/engine_v2/execution/order_control.py src/engine_v2/execution/simulator.py src/engine_v2/execution/long_short_simulator.py tests/test_cli_shadow.py tests/test_cli_shadow_cash_cases.py tests/test_cli_shadow_orderbook_cases.py tests/test_cli_shadow_control_cases.py tests/test_cli_shadow_manifest_contract.py tests/test_cli_shadow_selectors.py tests/test_runtime_adapter.py tests/test_execution_policy.py
Get-ChildItem docs -Filter *.md | ForEach-Object { $first = Get-Content $_.FullName -TotalCount 5; $status = ($first | Select-String "\\*\\*文档状态\\*\\*:").Line; if ($status -match '^\\*\\*文档状态\\*\\*:\\s*(active|Draft|active draft|active planning note)') { Write-Output ($_.Name + '|' + $status) } }
python -m pytest tests/test_cli_shadow_manifest_contract.py -q
python -m pytest tests/test_cli_shadow_selectors.py -q
python -m pytest tests/test_cli_shadow_control_cases.py -q
python -m pytest tests/test_cli_shadow_cash_cases.py -q
python -m pytest tests/test_cli_shadow_orderbook_cases.py -q
python -m pytest tests -q
$env:PYTHONPATH=(Resolve-Path 'src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir .tmp_shadow_smoke
```
