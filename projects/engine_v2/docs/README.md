# Engine V2 Docs

本目录存放 V2 独立子项目的当前状态、推进规则、计划文档与历史审计记录。

## 当前入口

1. `ENGINE_V2_ADAPTER_STRUCTURE_CLEANUP_IMPLEMENTATION_2026-05-18.md` - **当前结构清理主线**：同步规则 runtime 命名，并拆出 production adapter 子包。
2. `ENGINE_V2_PRODUCTION_ROLLOUT_IMPLEMENTATION_2026-05-18.md` - **当前 rollout implementation 主线**：执行 production IO、calendar / corporate action、broker rule、observability、approval 与 default entrypoint cutover 的真实实现。
3. `ENGINE_V2_AI_RULE_DSL_DESIGN_2026-05-20.md` - **AI 组合/交易规则 DSL 设计**：冻结“AI 只读模板生成规则配置、V2 编译器负责校验和落地”的边界；当前 production 已实现 `topn_equal_weight`、`sequential_entry`、`grid_rebalance` 三类 long-only portfolio family，其余加仓/再平衡/risk overlay family 仍是 planned。
4. `ENGINE_V2_FIXED_SLOT_SIZING_IMPLEMENTATION_2026-05-20.md` - **固定槽位 sizing 与成交时点修复**：修正 V2 默认 TopN 等权从“当天入选数等分现金”到“按模板 `max_positions` 固定槽位切分组合权益，并受 live buying power 约束”；production 模板已支持 `buy_timing=next_open + sell_timing=signal_close`，三窗口 TopN overlap 全部对齐，剩余差异下沉到 `ledger_or_net_value_gap`。
5. `ENGINE_V2_SEQUENTIAL_ENTRY_RULE_IMPLEMENTATION_2026-05-20.md` - **逐笔建仓规则实现**：把 `sequential_entry` 从 AI DSL planned family 提升为 production 可编译组合规则；第一版只实现逐笔建仓，不开放加仓和再平衡。
6. `ENGINE_V2_GRID_REBALANCE_RULE_IMPLEMENTATION_2026-05-21.md` - **网格再平衡规则实现**：把 `grid_rebalance` 提升为 production 可编译 portfolio family，支持基础建仓、阈值加仓、阈值减仓、`max_add_count` 计数透传和固定槽位部分减仓容量保护。
7. `validation/pydantic.md` - **规则 DSL 校验协议**：记录 `RuleProfileSpec` schema / semantic / production compiler 三层校验，以及 AI rule DSL 已进入 schema 但 planned family 不可进入 production runtime 的边界。
8. `ENGINE_V2_RULE_PROFILE_PRODUCTIZATION_IMPLEMENTATION_2026-05-18.md` - **规则生成产品化实现**：规则领域层、模板、校验、catalog、explain、编译器与单入口 runtime 接线已落地；已扩展 portfolio section，并完成 long-only `topn_equal_weight`、`sequential_entry`、`grid_rebalance` 模板到 `PortfolioPolicy` 的编译闭环，production request builder 的 long-only portfolio policy 已从 compiled bundle 获取；AI draft / explain / diff 已覆盖 portfolio 规则；后续目标已登记 interleaved runtime，用于承接依赖真实 ledger state 的组合规则。
9. `ENGINE_V2_MAIN_PROJECT_CONSUMER_CUTOVER_PLAN_2026-05-18.md` - **当前主项目 consumer cutover 主线**：根项目默认引擎仍为 `run.engine=v2`，V1 通过 `RUN_ENGINE=v1` / `[run] engine=v1` 显式 rollback；当前 live V2 入口已从历史 root V2 request mapper 解耦，`app/session_engine_selector.py` 直接调度 `app/engine_v2_session_runner.py`，由该 runner 独立解析 universe、加载/规范化 price frames、构造原生 `EngineRequest` 并返回 `EngineV2SessionResult` + 原生 `RunResult`；V1 仍返回 `PortfolioRunResult`。历史 mapper、parity 和性能记录继续作为审计资料保留，不再代表当前主执行边界。
10. `ENGINE_V2_INCUBATION_PROGRESS_2026-05-05.md` - **V2孵化进度报告**：当前阶段（rollout_gate_ready）、Gate状态、时间线、下一步行动。
11. `ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md` - **V2架构总览**：Policy-based DDD架构说明、分层设计、与V1对比、为何不采用插件化。
12. `ENGINE_V2_TECH_DEBT_ANALYSIS_2026-05-05.md` - **技术债与结构债分析**：已完成清理、剩余债务、优先级矩阵、建议路线图。
13. `ENGINE_V2_CURRENT_STATUS_2026-04-25.md` - 当前 V2 gate、允许 / 禁止 surface、技术债判断。
14. `ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` - V2 后续主线必须遵守的推进规则，包含优先采用干净方案、避免以最小修改累积技术债和结构债。
15. `ARCHIVE_INDEX.md` - 历史计划 / 审计文档索引。

## 近期已完成主线

1. 2026-05-20 architecture boundary cleanup - 根 `README.md` 已收敛到当前 rollout-ready 事实源；共享异常已下沉到 `engine_v2.core.errors`，`engine_v2.api.errors` 保留兼容导出；production request builder 改为调用公开 runtime builder。
2. 2026-05-20 AI rule DSL design - 新增 AI 组合/交易规则 DSL 设计文档，明确 AI 只输出受模板约束的规则 DSL，V2 编译器负责校验和落地。
3. 2026-05-20 sequential entry rule implementation - 新增逐笔建仓规则实现文档，明确第一版 `sequential_entry` 的逐笔 sizing、production 约束和验收边界。
4. 2026-05-20 fixed slot sizing implementation - V2 默认 `topn_equal_weight` 改为按 `max_positions` 固定槽位从组合权益切分目标预算，并继续受 live buying power 约束；真实三窗口 V2 portfolio sizing skip 从 1/1/4 收敛为 0，剩余差异下沉到 `ledger_or_net_value_gap`。
5. 2026-05-21 side-specific execution timing - V2 execution / portfolio / rule compiler 已支持模板表达 `buy_timing=next_open + sell_timing=signal_close`；A 股默认模板已显式写出该语义；三窗口真实复验 TopN overlap 为 5/5、3/3、6/6，V2 无拒单，final net value delta 为 -0.001074164、0.000681853、0.000053390，剩余真实 parity 主线转为 V1 `round_robin` fixed-slot identity / slot ledger。
6. 2026-05-21 V1/V2 root decoupling - live root V2 path now uses `app/engine_v2_session_runner.py` instead of the historical compatibility mapper. V2 has its own universe resolution, signal-intent path, native result object, and Web JSON exporter; V1 remains isolated behind `run_portfolio_backtest_result()` and `PortfolioRunResult`.
7. 2026-05-21 historical root mapper signal-frame split - 该记录属于已删除 root mapper 的审计历史；当前 live V2 路径不再使用 root mapper、V1 `run_signal_pipeline()` 或 V1 selection/precheck 适配层。
8. 2026-05-21 V2-native root session runner - 当前 live V2 路径由 `app/engine_v2_session_runner.py` 承载 native request/result；`tests/test_engine_v2_session_runner.py` 覆盖 V2 native result 与 native strategy 输入。
9. 2026-05-21 compatibility-layer removal - 旧 `app/v2_request_mapper.py`、`tests/test_v2_request_mapper.py`、`tools/v2_mapper_stage_benchmark.py` 与 `V2_REUSE_V1_SIGNAL_FRAMES` 复用钩子已删除。
10. 2026-05-21 grid rebalance rule implementation - 新增 `cn_a_share_grid_v1` 模板与 `GridRebalancePortfolioPolicy`，`RuleProfileSpec` / AI authoring contract / compiler / catalog 均已支持 `grid_rebalance`；portfolio、execution、accounting 层已覆盖 grid add count metadata 透传与固定槽位部分减仓容量保护。
11. `ENGINE_V2_TEST_ORDERBOOK_CASE_SPLIT_PLAN_2026-05-05.md` - orderbook / liquidity / limit-marketability case 断言已拆到 `tests/test_cli_shadow_orderbook_cases.py`。
12. `ENGINE_V2_TEST_CASH_CASE_SPLIT_PLAN_2026-05-04.md` - cash / proceeds / settlement case 断言已拆到 `tests/test_cli_shadow_cash_cases.py`。
13. `ENGINE_V2_TEST_CONTROL_CASE_SPLIT_PLAN_2026-05-04.md` - GTC control-order case 断言已拆到 `tests/test_cli_shadow_control_cases.py`。
14. `ENGINE_V2_TEST_SELECTOR_CONTRACT_SPLIT_PLAN_2026-05-04.md` - CLI selector contract 断言已拆到 `tests/test_cli_shadow_selectors.py`。
15. `ENGINE_V2_TEST_MANIFEST_CONTRACT_SPLIT_PLAN_2026-05-04.md` - full-suite manifest contract 断言已拆到 `tests/test_cli_shadow_manifest_contract.py`。
16. `ENGINE_V2_EXECUTION_CONTROL_EVENT_METADATA_SPLIT_PLAN_2026-05-03.md` - control event metadata builders 已拆到 `execution/order_control.py`。
17. `ENGINE_V2_EXECUTION_TERMINAL_REJECTION_ORCHESTRATION_SPLIT_PLAN_2026-05-03.md` - terminal rejection orchestration 已拆到 `execution/terminal_rejections.py`。
18. `ENGINE_V2_EXECUTION_RUN_END_ORCHESTRATION_SPLIT_PLAN_2026-05-01.md` - run-end cash / closeout roll orchestration 已拆到 `execution/run_end_orchestration.py`。
19. `ENGINE_V2_EXECUTION_ATTEMPT_ORCHESTRATION_SPLIT_PLAN_2026-05-01.md` - shared simulate-loop entry prep、attempt lineage prelude 与 pending-control finalize 已拆到 `execution/attempt_orchestration.py`。
20. `ENGINE_V2_EXECUTION_LONG_SHORT_MAINTENANCE_CLOSEOUT_SPLIT_PLAN_2026-04-28.md` - long-short maintenance closeout helpers 已拆到 `execution/long_short_maintenance_closeout.py`。
21. `ENGINE_V2_EXECUTION_LONG_SHORT_BORROW_LOCATE_SPLIT_PLAN_2026-04-28.md` - long-short borrow / locate helpers 已拆到 `execution/long_short_borrow_locate.py`。
22. `ENGINE_V2_EXECUTION_CASH_MARGIN_CLOSEOUT_SPLIT_PLAN_2026-04-28.md` - cash / margin closeout helpers 已拆到 `execution/cash_margin_closeout.py`。
23. `ENGINE_V2_EXECUTION_ORDERBOOK_LIQUIDITY_SPLIT_PLAN_2026-04-28.md` - orderbook / liquidity helpers 已拆到 `execution/orderbook_liquidity.py`。
24. `ENGINE_V2_EXECUTION_CONTROL_ORDER_SPLIT_PLAN_2026-04-28.md` - pending-GTC control-order helpers 已拆到 `execution/order_control.py`。
25. 更早的 completed plan / contract / audit docs 统一收纳到 `ARCHIVE_INDEX.md`。

## 当前 Gate 快照

- `stage = rollout_gate_ready`
- `replace_gate = ready`
- `adapter_gate = ready`
- `adapter_gate_policy = ready_with_ledger_cash_caveat`
- `rollout_gate = ready`
- `global_expected_parity_contract = not_frozen`
- `root_real_data_acceptance = three_window_matrix_completed_with_v1_v2_semantic_gap`
- `v2_runner_default = interleaved_default_approved_applied`
- `post_cutover_monitoring = completed_with_performance_optimization_in_progress`

V2 当前既可作为 repo-local diagnostics 与 V2 内部 adapter-facing contract 使用，也已具备 standalone production-style runtime callable chain。根项目 live V2 入口现在由 `app/engine_v2_session_runner.py` 直接构造原生 Engine V2 request/result，不再经过 root mapper 或 V1 `PortfolioRunResult` 投影；`interleaved` runner 仍是 canonical 默认 runner，`batch` 保留为显式 diagnostics / rollback runner mode。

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
