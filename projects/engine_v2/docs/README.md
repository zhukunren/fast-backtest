# Engine V2 Docs

本目录存放 V2 独立子项目的当前状态、推进规则、计划文档与历史审计记录。

仓库层面的瘦身边界见 `docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md`。本目录是 V2 唯一文档索引；根 README 不再平铺 V2 历史计划。新增 V2 文档必须先判断是当前事实、完成记录还是历史审计，避免继续扩大活跃入口面。

## 当前入口

1. `ENGINE_V2_ADAPTER_STRUCTURE_CLEANUP_IMPLEMENTATION_2026-05-18.md` - **当前结构清理主线**：同步规则 runtime 命名，并拆出 production adapter 子包。
2. `ENGINE_V2_PRODUCTION_ROLLOUT_IMPLEMENTATION_2026-05-18.md` - **当前 rollout implementation 主线**：执行 production IO、calendar / corporate action、broker rule、observability、approval 与 default entrypoint cutover 的真实实现。
3. `ENGINE_V2_LLM_RULE_GENERATION_IMPROVEMENT_2026-05-31.md` - **LLM 规则生成完善记录**：将 `score_weighted_topn`、`pyramid_add`、`rebalance_to_target`、`risk_overlay_reduce`、持仓天数退出、止盈止损退出、移动止损和卖出后同标的冷却期接入 production compiler，并固定 AI 只输出 JSON overrides 的机器可读 capability registry / authoring contract；组合验收可用 `tools/v2_native_rule_combo_matrix.py` 一键跑 tracked rule templates，signal+rule 联合验收可用 `tools/v2_strategy_rule_validation_pipeline.py`，批量 LLM 生成验收可用 `tools/v2_llm_generation_acceptance.py`。
4. `ENGINE_V2_AI_RULE_DSL_DESIGN_2026-05-20.md` - **AI 组合/交易规则 DSL 设计**：冻结“AI 只读模板生成规则配置、V2 编译器负责校验和落地”的边界；当前 production 已实现 `topn_equal_weight`、`score_weighted_topn`、`sequential_entry`、`grid_rebalance`、`pyramid_add`、`rebalance_to_target`、`risk_overlay_reduce` 七类 long-only portfolio family。
5. `ENGINE_V2_FIXED_SLOT_SIZING_IMPLEMENTATION_2026-05-20.md` - **固定槽位 sizing 与成交时点修复**：修正 V2 默认 TopN 等权从“当天入选数等分现金”到“按模板 `max_positions` 固定槽位切分组合权益，并受 live buying power 约束”；production 模板已支持 `buy_timing=next_open + sell_timing=signal_close`，三窗口 TopN overlap 全部对齐，剩余差异下沉到 `ledger_or_net_value_gap`。
6. `ENGINE_V2_SEQUENTIAL_ENTRY_RULE_IMPLEMENTATION_2026-05-20.md` - **逐笔建仓规则实现**：把 `sequential_entry` 从早期 draft-only family 提升为 production 可编译组合规则；第一版只实现逐笔建仓，不开放加仓和再平衡。
7. `ENGINE_V2_GRID_REBALANCE_RULE_IMPLEMENTATION_2026-05-21.md` - **网格再平衡规则实现**：把 `grid_rebalance` 提升为 production 可编译 portfolio family，支持基础建仓、阈值加仓、阈值减仓、`max_add_count` 计数透传和固定槽位部分减仓容量保护。
8. `validation/pydantic.md` - **规则 DSL 校验协议**：记录 `RuleProfileSpec` schema / semantic / production compiler 三层校验，以及 implemented family 与 draft-only family 的 runtime 边界。
9. `ENGINE_V2_RULE_PROFILE_PRODUCTIZATION_IMPLEMENTATION_2026-05-18.md` - **规则生成产品化实现**：规则领域层、模板、校验、catalog、explain、编译器与单入口 runtime 接线已落地；已扩展 portfolio section，并完成 long-only `topn_equal_weight`、`score_weighted_topn`、`sequential_entry`、`grid_rebalance`、`pyramid_add`、`rebalance_to_target`、`risk_overlay_reduce` 模板到 `PortfolioPolicy` 的编译闭环，production request builder 的 long-only portfolio policy 已从 compiled bundle 获取；AI draft / explain / diff 已覆盖 portfolio 规则；interleaved runtime 负责承接依赖真实 ledger state 的组合规则。
10. `ENGINE_V2_NATIVE_PANEL_STRATEGY_IMPLEMENTATION_2026-05-31.md` - **当前 V2 原生策略主线**：把 legacy strategy adapter 降级为 fallback，新增 LLM 模板友好的 panel signals -> intents 原生路径，并继续让交易规则通过 RuleProfileSpec 编译；`tools/v2_signal_acceptance_matrix.py` 和 `tools/v2_native_rule_combo_matrix.py` 是当前 signal/rule 回归入口。
11. `ENGINE_V2_PANEL_PRICE_FASTPATH_IMPLEMENTATION_2026-05-30.md` - **已完成 V2 行情性能主线**：让 root native runner 复用 V1 panel / Parquet 行情读取层，减少逐股 MySQL 读取耗时，同时保持 V2 engine 语义不变。
12. `ENGINE_V2_MAIN_PROJECT_CONSUMER_CUTOVER_PLAN_2026-05-18.md` - **当前主项目 consumer cutover 主线**：根项目默认引擎仍为 `run.engine=v2`，V1 通过 `RUN_ENGINE=v1` / `[run] engine=v1` 显式 rollback；当前 live V2 入口已从历史 root V2 request mapper 解耦，`app/session_engine_selector.py` 直接调度 `app/engine_v2_session_runner.py`，由该 runner 独立解析 universe、加载/规范化 price frames、构造原生 `EngineRequest` 并返回 `EngineV2SessionResult` + 原生 `RunResult`；V1 仍返回 `PortfolioRunResult`。历史 mapper、parity 和性能记录继续作为审计资料保留，不再代表当前主执行边界。
13. `ENGINE_V2_INCUBATION_PROGRESS_2026-05-05.md` - **V2孵化进度报告**：当前阶段（rollout_gate_ready）、Gate状态、时间线、下一步行动。
14. `ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md` - **V2架构总览**：Policy-based DDD架构说明、分层设计、与V1对比、为何不采用插件化。
15. `ENGINE_V2_TECH_DEBT_ANALYSIS_2026-05-05.md` - **技术债与结构债分析**：已完成清理、剩余债务、优先级矩阵、建议路线图。
16. `ENGINE_V2_CURRENT_STATUS_2026-04-25.md` - 当前 V2 gate、允许 / 禁止 surface、技术债判断。
17. `ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` - V2 后续主线必须遵守的推进规则，包含优先采用干净方案、避免以最小修改累积技术债和结构债。
18. `ARCHIVE_INDEX.md` - 历史计划 / 审计文档索引。

## 近期已完成主线

近期完成记录只保留摘要，详细历史计划与审计材料统一收纳到 `archive/`，并通过 `ARCHIVE_INDEX.md` 查询。

- 2026-05-20 至 2026-05-21：rule DSL、sequential entry、fixed slot sizing、side-specific timing、root V2 runner 解耦与 grid rebalance 规则落地。
- 2026-05-26：`fees_taxes.min_commission` 进入 AI rule DSL schema、authoring contract、compiler、broker manifest、portfolio sizing 现金预估与 execution fee model。
- 更早的 shadow cases、execution split、test split、production IO/rollout contract 与 debt-stop 记录均已归档到 `archive/`。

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
