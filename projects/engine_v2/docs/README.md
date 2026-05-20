# Engine V2 Docs

本目录存放 V2 独立子项目的当前状态、推进规则、计划文档与历史审计记录。

## 当前入口

1. `ENGINE_V2_ADAPTER_STRUCTURE_CLEANUP_IMPLEMENTATION_2026-05-18.md` - **当前结构清理主线**：同步规则 runtime 命名，并拆出 production adapter 子包。
2. `ENGINE_V2_PRODUCTION_ROLLOUT_IMPLEMENTATION_2026-05-18.md` - **当前 rollout implementation 主线**：执行 production IO、calendar / corporate action、broker rule、observability、approval 与 default entrypoint cutover 的真实实现。
3. `ENGINE_V2_AI_RULE_DSL_DESIGN_2026-05-20.md` - **AI 组合/交易规则 DSL 设计**：冻结“AI 只读模板生成规则配置、V2 编译器负责校验和落地”的边界；区分当前已实现的 `topn_equal_weight + fixed_slots` 组合规则与 planned 的逐笔建仓、加仓、再平衡等 rule family。
4. `ENGINE_V2_FIXED_SLOT_SIZING_IMPLEMENTATION_2026-05-20.md` - **固定槽位 sizing 修复**：修正 V2 默认 TopN 等权从“当天入选数等分现金”到“按模板 `max_positions` 固定槽位切分组合权益，并受 live buying power 约束”，三窗口 portfolio sizing skip 已收敛为 0。
5. `ENGINE_V2_SEQUENTIAL_ENTRY_RULE_IMPLEMENTATION_2026-05-20.md` - **逐笔建仓规则实现**：把 `sequential_entry` 从 AI DSL planned family 提升为 production 可编译组合规则；第一版只实现逐笔建仓，不开放加仓和再平衡。
6. `validation/pydantic.md` - **规则 DSL 校验协议**：记录 `RuleProfileSpec` schema / semantic / production compiler 三层校验，以及 AI rule DSL 已进入 schema 但 planned family 不可进入 production runtime 的边界。
7. `ENGINE_V2_RULE_PROFILE_PRODUCTIZATION_IMPLEMENTATION_2026-05-18.md` - **规则生成产品化实现**：规则领域层、模板、校验、catalog、explain、编译器与单入口 runtime 接线已落地；已扩展 portfolio section，并完成 long-only `top_n + max_positions + fixed_slots + exit_releases_slot + equal_weight` 模板到 `PortfolioPolicy` 的编译闭环，production request builder 的 long-only portfolio policy 已从 compiled bundle 获取；AI draft / explain / diff 已覆盖 portfolio 规则；后续目标已登记 interleaved runtime，用于承接依赖真实 ledger state 的组合规则。
8. `ENGINE_V2_MAIN_PROJECT_CONSUMER_CUTOVER_PLAN_2026-05-18.md` - **当前主项目 consumer cutover 主线**：已进入实施态，root session selector 与 root V2 request mapper 已落地，AI / validation / Web execution runtime smoke 已通过，rollback-to-V1 gate 已通过，Web artifact/read-model smoke 已通过，default cutover approval evidence 已提交；根项目默认引擎已切到 V2，V1 保留为显式 rollback；真实数据验收已扩展到 3 窗口矩阵并全部完成，缺行情进入 V2 IO 诊断；`entry_intent_generation_gap` 已收敛，root-side V1 TopN / precheck selection adapter 已让三窗口 V1 TopN 与 V2 entry intents 的 date+symbol 全部对齐；semantic gap report 已升级到 `schema_version=8`，新增 `cashflow_transition_summary`、sizing cash state 与 `portfolio_sizing_gap`；portfolio sizing correctness 已补显式零现金、独立 margin headroom/debt metadata 与完整 `portfolio_sizing_skip_keys` 分类证据；当前剩余 primary 已归因到 V2 production portfolio sizing 与 V1 legacy trade-segment/vectorized 槽位资金口径差异，full parity 未冻结；`run_backtest_v2_interleaved()` 已成为 V2 canonical 默认 runner，production `PRODUCTION_RUNNER_MODE_DEFAULT`、root `[run] v2_runner_mode` 与 `RUN_V2_RUNNER_MODE` 默认语义均已切到 `interleaved`，`batch` 保留为显式 rollback / diagnostic mode；root V2 已补 `portfolio_daily_state_df` / `portfolio_daily_state.csv` 与 semantic gap `daily_state_summary`，可直接观测每日持仓、settled / pending / buying power 与期末现金状态；production-level ledger-state sizing acceptance 已证明 interleaved 可把前一日真实 execution/accounting state 注入下一日 sizing；interleaved 已补保守 prefix evaluation cache，并在 prefix refresh 时只裁剪 prefix orders / rejections / positions 涉及的 symbols；default-candidate gate 已补跨月末、窗口末 NEXT_OPEN、窗口后成交、卖出回款结算与上一日真实账本 sizing 的确定性回归，accounting ledger 已按实际成交/拒单/结算需求扩展日期但不扩张策略窗口；runner-mode product decision contract 已进入 metadata / request-builder evidence / observability audit；interleaved default switch approval evidence 已更新为 `approved_applied` / `approved` / `default_switch_applied=true`；2.34 已完成 root / AI / validation / Web 默认 interleaved smoke、batch rollback smoke 与 `202508` 默认 interleaved V2-only 真实 probe；2.35 已完成默认 interleaved 三窗口 V2-only post-cutover monitoring，V2 runs 均 completed 且无 V2 blockers，但三窗口 root pipeline elapsed 约 `22.95min`，下一步转入性能 profiling。
9. `ENGINE_V2_INCUBATION_PROGRESS_2026-05-05.md` - **V2孵化进度报告**：当前阶段（rollout_gate_ready）、Gate状态、时间线、下一步行动。
10. `ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md` - **V2架构总览**：Policy-based DDD架构说明、分层设计、与V1对比、为何不采用插件化。
11. `ENGINE_V2_TECH_DEBT_ANALYSIS_2026-05-05.md` - **技术债与结构债分析**：已完成清理、剩余债务、优先级矩阵、建议路线图。
12. `ENGINE_V2_CURRENT_STATUS_2026-04-25.md` - 当前 V2 gate、允许 / 禁止 surface、技术债判断。
13. `ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` - V2 后续主线必须遵守的推进规则，包含优先采用干净方案、避免以最小修改累积技术债和结构债。
14. `ARCHIVE_INDEX.md` - 历史计划 / 审计文档索引。

## 近期已完成主线

1. 2026-05-20 architecture boundary cleanup - 根 `README.md` 已收敛到当前 rollout-ready 事实源；共享异常已下沉到 `engine_v2.core.errors`，`engine_v2.api.errors` 保留兼容导出；production request builder 改为调用公开 runtime builder。
2. 2026-05-20 AI rule DSL design - 新增 AI 组合/交易规则 DSL 设计文档，明确当前 production 已实现组合规则只有 `topn_equal_weight + fixed_slots`，逐笔建仓、加仓、再平衡等 rule family 进入 DSL/productization 路线。
3. 2026-05-20 sequential entry rule implementation - 新增逐笔建仓规则实现文档，明确第一版 `sequential_entry` 的逐笔 sizing、production 约束和验收边界。
4. 2026-05-20 fixed slot sizing implementation - V2 默认 `topn_equal_weight` 改为按 `max_positions` 固定槽位从组合权益切分目标预算，并继续受 live buying power 约束；真实三窗口 V2 portfolio sizing skip 从 1/1/4 收敛为 0，剩余差异下沉到 `ledger_or_net_value_gap`。
5. 2026-05-21 side-specific execution timing - V2 execution / portfolio / rule compiler 已支持模板表达 `buy_timing=next_open + sell_timing=signal_close`；A 股默认模板已显式写出该语义，剩余真实 parity 主线转为 V1 `round_robin` fixed-slot identity / slot ledger。
5. `ENGINE_V2_TEST_ORDERBOOK_CASE_SPLIT_PLAN_2026-05-05.md` - orderbook / liquidity / limit-marketability case 断言已拆到 `tests/test_cli_shadow_orderbook_cases.py`。
6. `ENGINE_V2_TEST_CASH_CASE_SPLIT_PLAN_2026-05-04.md` - cash / proceeds / settlement case 断言已拆到 `tests/test_cli_shadow_cash_cases.py`。
7. `ENGINE_V2_TEST_CONTROL_CASE_SPLIT_PLAN_2026-05-04.md` - GTC control-order case 断言已拆到 `tests/test_cli_shadow_control_cases.py`。
8. `ENGINE_V2_TEST_SELECTOR_CONTRACT_SPLIT_PLAN_2026-05-04.md` - CLI selector contract 断言已拆到 `tests/test_cli_shadow_selectors.py`。
9. `ENGINE_V2_TEST_MANIFEST_CONTRACT_SPLIT_PLAN_2026-05-04.md` - full-suite manifest contract 断言已拆到 `tests/test_cli_shadow_manifest_contract.py`。
10. `ENGINE_V2_EXECUTION_CONTROL_EVENT_METADATA_SPLIT_PLAN_2026-05-03.md` - control event metadata builders 已拆到 `execution/order_control.py`。
11. `ENGINE_V2_EXECUTION_TERMINAL_REJECTION_ORCHESTRATION_SPLIT_PLAN_2026-05-03.md` - terminal rejection orchestration 已拆到 `execution/terminal_rejections.py`。
12. `ENGINE_V2_EXECUTION_RUN_END_ORCHESTRATION_SPLIT_PLAN_2026-05-01.md` - run-end cash / closeout roll orchestration 已拆到 `execution/run_end_orchestration.py`。
13. `ENGINE_V2_EXECUTION_ATTEMPT_ORCHESTRATION_SPLIT_PLAN_2026-05-01.md` - shared simulate-loop entry prep、attempt lineage prelude 与 pending-control finalize 已拆到 `execution/attempt_orchestration.py`。
14. `ENGINE_V2_EXECUTION_LONG_SHORT_MAINTENANCE_CLOSEOUT_SPLIT_PLAN_2026-04-28.md` - long-short maintenance closeout helpers 已拆到 `execution/long_short_maintenance_closeout.py`。
15. `ENGINE_V2_EXECUTION_LONG_SHORT_BORROW_LOCATE_SPLIT_PLAN_2026-04-28.md` - long-short borrow / locate helpers 已拆到 `execution/long_short_borrow_locate.py`。
16. `ENGINE_V2_EXECUTION_CASH_MARGIN_CLOSEOUT_SPLIT_PLAN_2026-04-28.md` - cash / margin closeout helpers 已拆到 `execution/cash_margin_closeout.py`。
17. `ENGINE_V2_EXECUTION_ORDERBOOK_LIQUIDITY_SPLIT_PLAN_2026-04-28.md` - orderbook / liquidity helpers 已拆到 `execution/orderbook_liquidity.py`。
18. `ENGINE_V2_EXECUTION_CONTROL_ORDER_SPLIT_PLAN_2026-04-28.md` - pending-GTC control-order helpers 已拆到 `execution/order_control.py`。
19. 更早的 completed plan / contract / audit docs 统一收纳到 `ARCHIVE_INDEX.md`。

## 当前 Gate 快照

- `stage = rollout_gate_ready`
- `replace_gate = ready`
- `adapter_gate = ready`
- `adapter_gate_policy = ready_with_ledger_cash_caveat`
- `rollout_gate = ready`
- `global_expected_parity_contract = not_frozen`
- `root_real_data_acceptance = three_window_matrix_completed_with_v1_v2_semantic_gap`
- `v2_runner_default = interleaved_default_approved_applied`
- `post_cutover_monitoring = completed_with_performance_risk`

V2 当前既可作为 repo-local diagnostics 与 V2 内部 adapter-facing contract 使用，也已具备 standalone production-style runtime callable chain。当前 gate assessment / manifest 语义已切换到 rollout ready：production IO、calendar / corporate action、broker rule profile、rollout observability、explicit approval 与 default entrypoint cutover 已在 `projects/engine_v2/` 内形成实现主链；`interleaved` runner 已成为 canonical 默认 runner，root / AI / validation / Web 默认 smoke、batch rollback smoke、`202508` 单窗口默认 probe 与 documented 三窗口默认 V2-only post-cutover matrix 均已完成；root V2 mapper 已扩展 market-data calendar / price read end 以覆盖 `NEXT_OPEN` 后置执行与卖出回款结算；default-candidate gate 已证明 engine accounting ledger 会覆盖窗口后 fills 和 settlement release date，同时保持 `RunSpec.end_date` 作为策略窗口；runner-mode decision contract 已使默认/回滚语义可机器审计；interleaved default switch approval evidence 已接入 rollout manifest 且状态为 approved/applied；当前新增风险是 root default interleaved 多窗口 matrix 性能偏高，三窗口 elapsed 约 `22.95min`，下一步应做 profiling 而不是回退交易语义；历史 descriptor 仍保留用于审计与回溯。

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
python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/gates/assessment.py src/engine_v2/adapters/gates/production_evidence.py src/engine_v2/adapters/shadow_contracts.py src/engine_v2/adapters/shadow_case_registry.py src/engine_v2/adapters/shadow_cases/__init__.py src/engine_v2/adapters/shadow_cases/builders.py src/engine_v2/adapters/shadow_cases/basic.py src/engine_v2/adapters/shadow_cases/control.py src/engine_v2/adapters/shadow_cases/cash.py src/engine_v2/adapters/shadow_cases/microstructure.py src/engine_v2/adapters/shadow_cases/trade_function.py src/engine_v2/adapters/shadow_runner.py src/engine_v2/adapters/shadow_v1_bridge.py src/engine_v2/adapters/shadow_diff.py src/engine_v2/adapters/shadow_utils.py src/engine_v2/adapters/shadow.py src/engine_v2/adapters/runtime.py src/engine_v2/adapters/runtime_surfaces.py src/engine_v2/adapters/production_contracts.py src/engine_v2/execution/terminal_rejections.py src/engine_v2/execution/attempt_decisions.py src/engine_v2/execution/fill_state_transitions.py src/engine_v2/execution/run_end_orchestration.py src/engine_v2/execution/attempt_orchestration.py src/engine_v2/execution/fill_rejections.py src/engine_v2/execution/long_short_maintenance_closeout.py src/engine_v2/execution/long_short_borrow_locate.py src/engine_v2/execution/cash_margin_closeout.py src/engine_v2/execution/orderbook_liquidity.py src/engine_v2/execution/order_control.py src/engine_v2/execution/simulator.py src/engine_v2/execution/long_short_simulator.py tests/test_cli_shadow.py tests/test_cli_shadow_cash_cases.py tests/test_cli_shadow_orderbook_cases.py tests/test_cli_shadow_control_cases.py tests/test_cli_shadow_manifest_contract.py tests/test_cli_shadow_selectors.py tests/test_runtime_adapter.py tests/test_execution_policy.py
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
