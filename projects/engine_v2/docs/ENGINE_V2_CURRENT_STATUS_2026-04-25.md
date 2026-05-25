# Engine V2 current status snapshot

**文档状态**: active snapshot
**快照日期**: 2026-05-21
**适用范围**: `projects/engine_v2/` 独立子项目
**当前维护基线**: root default V2 + default interleaved performance profiling aligned on 2026-05-21

---

## 1. 一句话结论

V2 当前已经同时具备三层能力：

- `replace_gate = ready`：可作为 repo-local replacement diagnostics
- `adapter_gate = ready`：可作为 V2 内部 adapter-facing contract
- `rollout_gate = ready`：在 `projects/engine_v2/` 内已经具备 standalone production-style callable chain

这意味着当前 V2 不再只是 descriptor-only rollout 预备态，而是已经在子项目内落地了 production IO、calendar / corporate action、broker rule profile、rollout observability、explicit approval 与 default entrypoint cutover 的实现主链。Root 默认引擎已是 V2，V2 canonical runner 默认已从 `batch` 切到 `interleaved`；`batch` 与 V1 均只保留为显式 rollback / diagnostic 路径。

---

## 2. Gate 快照

| 层级 | 当前状态 | 说明 |
| --- | --- | --- |
| `stage` | `rollout_gate_ready` | replace、adapter、rollout 三层 gate 已在子项目内打通。 |
| `replace_gate` | `ready` | fixed shadow suite 继续作为 machine-readable replace-gate diagnostics boundary。 |
| `adapter_gate` | `ready` | V2 内部 shadow adapter 与 non-fixed runtime adapter contract 继续稳定。 |
| `adapter_gate_policy` | `ready_with_ledger_cash_caveat` | adapter 消费方可读取 ledger cash，但不能把 suite-wide `ledger.cash` 当成全局 expected-parity。 |
| `rollout_gate` | `ready` | standalone production-style runtime surface、default entrypoint surface、web / ai surface 已具备显式 approval / cutover 守卫下的 callable chain。 |
| `v2_runner_default` | `interleaved_default_approved_applied` | root `[run] v2_runner_mode`、production runtime default、request-builder evidence 与 rollout observability 均已切到 `interleaved`。 |
| `post_cutover_monitoring` | `completed_with_performance_optimization_started` | 默认三窗口 V2-only matrix 已 completed；2.36 已完成单窗口 profiling 与首轮显著优化，三窗口复验仍待跑。 |
| `global_expected_parity_contract` | `not_frozen` | suite-wide global parity contract 仍未冻结，这不阻塞 standalone rollout callable chain。 |

当前 fixed shadow suite 仍是 `117` 个 repo-local case：`52` 个 expected-parity slice 与 `65` 个 intentional-divergence slice。`replace_gate_contract` 覆盖 `117` 条，`runtime_contract` 覆盖其中 `111` 条 broader runtime cases，另外 `6` 条保留为 baseline parity floor。

---

## 3. 当前允许和禁止的 surface

允许继续使用的 surface：

- Repo-local CLI shadow：`python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir <temp-dir>`。
- V2 内部 Python shadow adapter：`ShadowAdapterRequest` / `ShadowAdapterResult` / `run_shadow_adapter`。
- V2 内部 non-fixed runtime adapter：`RuntimeAdapterRequest` / `RuntimeAdapterResult` / `run_runtime_adapter`。
- Standalone production-style runtime chain：
  - `ProductionIOSourceConfig` / `ProductionIOBundle` / `load_production_io_bundle()`
  - `RuleProfileSpec` / `compile_rule_profile()` / `CompiledRuleRuntimeBundle`
  - `ProductionRuntimeApproval`
  - `ProductionRuntimeRequest` / `ProductionRuntimeResult`
  - `run_production_runtime()`
  - `run_backtest_v2_interleaved()` as canonical default runner
  - `run_default_engine_entrypoint()`
  - `run_web_runtime()`
  - `run_ai_runtime()`
  - `describe_production_rollout_implementation()`
- Root 默认入口：`run.engine=v2` + `run.v2_runner_mode=interleaved`。
- 显式 rollback / diagnostic：`RUN_ENGINE=v1` / `[run] engine=v1`，以及 `RUN_V2_RUNNER_MODE=batch` / `[run] v2_runner_mode=batch`。

仍然保留约束的 surface：

- V1 全量替换语义仍未冻结；在 real-data semantic gaps 继续归因前，不删除 V1 rollback。
- `batch` runner 不再是默认稳定路径，但必须保留为 V2 runner rollback / diagnostic mode。
- suite-wide `ledger.cash` 仍不能被提升为 global expected-parity contract。
- 历史 approval / evidence descriptor 继续保留为审计链路，不应误读为当前唯一事实来源。

---

## 4. 当前主线实现状态

截至 2026-05-20，已落地的 rollout implementation 包括：

### 4.1 Production IO / market data

- `src/engine_v2/data/providers.py`
  - production market data snapshot builder
- `src/engine_v2/data/calendar.py`
  - calendar / session / tradability / corporate action normalization
- `src/engine_v2/adapters/mysql.py`
  - production-style IO bundle loader

### 4.2 Broker rule profile

- `src/engine_v2/rules/models.py`
  - `BrokerRuleProfile`
  - `CompiledRuleRuntimeBundle`
- `src/engine_v2/rules/compiler.py`
  - `build_broker_rule_profile()`
  - `compile_rule_profile()`

### 4.3 Production runtime

- `src/engine_v2/adapters/production_request_builder.py`
  - 输入齐全时可构建 `EngineRequest` draft
- `src/engine_v2/adapters/production/request_builder.py`
  - production request builder 的 canonical implementation
- `src/engine_v2/adapters/production/runtime.py`
  - `ProductionRuntimeApproval`
  - `ProductionRuntimeRequest`
  - `ProductionRuntimeResult`
  - `run_production_runtime()`

### 4.4 Rollout observability

- `src/engine_v2/adapters/production/runtime.py`
  - `RolloutObservabilityRecord`
  - `build_rollout_observability()`

### 4.5 Default / Web / AI entrypoints

- `src/engine_v2/adapters/production/app.py`
  - `run_default_engine_entrypoint()`
- `src/engine_v2/adapters/production/web.py`
  - `run_web_runtime()`
- `src/engine_v2/adapters/production/ai.py`
  - `run_ai_runtime()`

### 4.6 Gate / manifest 语义

- `src/engine_v2/adapters/gates/assessment.py`
  - rollout gate 顶层状态已切到 `ready`
- `src/engine_v2/adapters/gates/production_evidence.py`
  - `production_runtime_surfaces_closed` readiness item 已改为 `ready`
  - evidence 中新增 `rollout_implementation`

### 4.7 Runner default / rollback 语义

- root `[run] v2_runner_mode` 默认已切到 `interleaved`
- `PRODUCTION_RUNNER_MODE_DEFAULT = interleaved`
- `InterleavedDefaultSwitchApprovalEvidence` 为 `approved_applied` / `approved` / `default_switch_applied=true`
- `describe_runner_mode_decision()` 把 `interleaved` 标记为 `rollout_stage=default`，把 `batch` 标记为 `explicit_rollback_diagnostic`

---

## 5. 测试与验证状态

当前已验证通过的关键测试包括：

- `tests/test_cli_shadow_manifest_contract.py`
- `tests/test_gate_production_evidence.py`
- `tests/test_runtime_adapter.py`
- `tests/test_production_request_builder.py`
- `tests/test_production_runtime.py`

已执行的代表性命令：

```powershell
python -m pytest tests/test_cli_shadow_manifest_contract.py tests/test_gate_production_evidence.py tests/test_runtime_adapter.py tests/test_production_request_builder.py tests/test_production_runtime.py -q -p no:cacheprovider --basetemp .tmp_pytest_final_rollout_state
```

当前结果：`50 passed`

### 5.1 主项目真实数据验收

2026-05-19 已完成一轮 root default V2 真实数据窗口验收：

- 窗口：`START_TIME=20250501`、`END_TIME=20250531`
- 策略：`strategies\generated\codex_chase_dd_control_breakout.py`
- V2 入口：`run.engine=v2 -> app.session_engine_selector -> app.v2_request_mapper -> Engine V2 production runtime`
- V2 结果：`status=completed`、`rows=19`、`final_net_value=1.03334047`、`max_drawdown=0.00000000`、`order_count=2`、`fill_count=2`、`rejection_count=2`
- IO 诊断：`price_requested=1942`、`price_loaded=1940`、`price_skipped=2`
- root 诊断：`diagnostic_trade_count=2.0`、`diagnostic_fill_count=2.0`
- V1 对照：`status=completed`、`rows=19`、`final_net_value=1.03203828`、`max_drawdown=0.04281732`、`signal_stock_count=7`

结论：

- V2 真实数据链路已能完成回测，缺行情代码不会再阻断整次运行。
- V2 与 V1 结果仍存在语义差异；当前可判断为 production runtime 订单/成交语义与 legacy slot/vectorized trade-segment 语义的差异，而不是入口或 IO 失败。
- 因此当前状态是“可继续扩大真实数据验收”，不是“已冻结全量 V1 parity”。

### 5.2 主项目真实数据矩阵验收

2026-05-19 已把单窗口验收扩展为可复现矩阵：

- 固定入口：`tools/v2_real_acceptance_matrix.py`
- 报告：`output/tools/v2_real_acceptance/matrix.json`
- 策略：`strategies\generated\codex_chase_dd_control_breakout.py`
- 窗口：`20250301-20250331`、`20250401-20250430`、`20250501-20250531`

矩阵汇总：

- `case_count=3`
- `completed_pairs=3`
- `v2_blockers=0`
- `engine_failures=0`
- `semantic_gaps=3`
- `within_tolerance=0`

代表性差异：

- `20250301-20250331`：V2 `final_net_value=1.019073810027`，V1 `1.068072300267`，`classification=completed_with_semantic_gap`。
- `20250401-20250430`：V2 `final_net_value=1.000000000000`，V1 `1.016839802015`，`classification=completed_with_semantic_gap`。
- `20250501-20250531`：V2 `final_net_value=1.033340473500`，V1 `1.032038278291`，`classification=completed_with_semantic_gap`。

当前判断：

- V2 默认入口已经具备真实数据可运行性，不再被单个缺行情代码阻断。
- V2 仍不能宣称对 V1 结果 full parity；3 个窗口全部显示 production runtime 订单/成交语义与 V1 legacy trade-segment 语义存在差异。
- 接下来应继续孵化/验收 V2，而不是回到清债停滞；孵化重点是把语义差异分类为 intentional upgrade、需要收敛的 parity gap、或仅诊断口径差异。

### 5.3 主项目 Semantic Gap Triage

2026-05-19 已完成第一轮可审计语义差异归因：

- 固定入口：`tools/v2_semantic_gap_report.py`
- 报告：`output/tools/v2_semantic_gap/gap_report.json`
- 新增 V2 观测面：`RunResult.intents`、analytics `intent_count` / `intent_head` / `intent_side_counts`、rollout observability intent audit、root stage diagnostics intent 投影。

报告汇总：

- `case_count=3`
- `primary_counts={"entry_intent_generation_gap": 1, "execution_or_rejection_gap": 2}`
- `category_counts`：`io_skip_context=3`、`ledger_or_net_value_gap=3`、`diagnostic_metric_gap=3`、`signal_or_topn_gap=3`

关键归因：

- `20250401-20250430`：V2 `intent_count=25209`，但 `long=0`、`exit_long=25209`，因此主因不是 IO，也不是 portfolio order 丢失，而是 `entry_intent_generation_gap`。
- `20250301-20250331`：V2 `long=3`、orders/fills/rejections 均为 `6`，主因是 `execution_or_rejection_gap`。
- `20250501-20250531`：V2 `long=1`、orders/fills/rejections 均为 `2`，主因是 `execution_or_rejection_gap`。

当前判断：

- V2 默认入口可继续作为孵化运行路径，但尚不适合宣布 full replacement。
- 下一步应优先核对 legacy signal adapter 对 V1 TopN / direction 语义的映射，再判断执行拒单是否属于 intentional production upgrade。

### 5.4 Entry Intent Gap Convergence

2026-05-19 已完成 `entry_intent_generation_gap` 收敛：

- `LegacySignalAdapter` 不再直接信任 legacy `direction` 全量输出；当策略输出 `buy_signal_raw` / `sell_signal_raw` 时，优先通过 V2 本地 raw-signal state machine 生成 entry / exit intents。
- root V2 mapper 已把 `exec_shift_t1` 显式传入 adapter。
- terminal entry 过滤改为使用 V2 trading calendar 的窗口内最后交易日，避免自然月末非交易日导致 next-open 执行落到 calendar 外。

复验结果：

- `20250401-20250430`：V2 `intent_count=12`、`long=7`、`exit_long=5`，primary 已从 `entry_intent_generation_gap` 转为 `execution_or_rejection_gap`。
- `20250501-20250531`：V2 重新 `completed`，`intent_count=12`、`long=6`、`exit_long=6`，primary 为 `execution_or_rejection_gap`。
- 完整三窗口复验：`case_count=3`、`primary_counts={"execution_or_rejection_gap": 3}`；`entry_intent_generation_gap` 不再出现。
- 最新窗口指标：`202503` V2/V1 final=`1.017416613197 / 1.068072300267`、V2 intents/entry=`10 / 5`、orders/fills/rejections=`8 / 8 / 9`；`202504` V2/V1 final=`0.912262813638 / 1.016839802015`、V2 intents/entry=`12 / 7`、orders/fills/rejections=`11 / 11 / 10`；`202505` V2/V1 final=`1.027971879252 / 1.032038278291`、V2 intents/entry=`12 / 6`、orders/fills/rejections=`4 / 4 / 8`。

当前判断：

- V2 legacy entry intent 生成不再是主 blocker。
- 下一步应进入 V1 TopN / precheck selection 对齐，以及 execution / rejection 语义归因。

### 5.5 Root TopN / Precheck Selection Diagnostics

2026-05-19 已把 root consumer 路径的 selection gap 从 execution / rejection 大类中拆出：

- `PortfolioStageResult` 新增 `portfolio_intents_df` 一等 artifact；root V2 mapper 会导出组合层消费的完整 intent frame，而不再只暴露截断 diagnostics head。
- `tools/v2_semantic_gap_report.py` 新增 `selection_overlap`，按 `trade_date + stock_code` 对比 V1 TopN、V2 long intents 与 V2 buy orders 的 overlap / extra / missing。
- 单窗口复验 `20250401-20250430` 的 primary 已进一步细分为 `topn_selection_alignment_gap`。
- 该窗口 V1 TopN 为 `3` 条，V2 long intents 为 `7` 条，intent overlap 为 `3` 条；V2 多出的 entry keys 为 `2025-04-10 301156.SZ`、`2025-04-11 301078.SZ`、`2025-04-14 300700.SZ`、`2025-04-16 301518.SZ`。
- 该窗口 V2 buy orders 为 `6` 条，order overlap 为 `2` 条；V2 多出同上 4 条早期 buy orders，并缺少 V1 TopN 中的 `2025-04-29 300765.SZ` buy order。

当前判断：

- V2 raw legacy signal adapter 已能生成覆盖 V1 TopN 的入场意图，但 root consumer 的 TopN / precheck selection 边界尚未对齐。
- 这不是 V2 core portfolio policy 应承担的职责；干净边界应在 root-side V2 selection adapter / frame provider 中复用 V1 selection 语义，再把选中 entry keys 与对应持仓退出语义交给 V2 production runtime。
- 在该 adapter 落地前，不能把当前差异简单归类为 execution / rejection 语义差异，也不能宣称 V1 parity 冻结。

### 5.6 Root Selection / Order Proposal Convergence

2026-05-19 已完成 root-side selection adapter 与 order proposal 职责收敛：

- root V2 mapper 新增 root-side selection adapter：先生成 V1-compatible processed signal frames，再调用 root `run_signal_pipeline(return_data=True)` 复用 V1 buy-only pool、precheck、timing、`sort_spec`、candidate factor 与 TopN selection。
- V2 strategy 输入改为 processed-frame provider + selection wrapper：只保留 root TopN selected entry keys，并保留已选持仓后的 exit intent；V2 core 不复制、不硬编码 root TopN / precheck 规则。
- V2 `TopNEqualWeightPortfolioPolicy` 已移除跨日预扣现金导致的 order proposal 丢失；portfolio 阶段只负责 proposal 与单日预算分配，真实 buying power、partial fill、rejection 与 cash release 归 execution/accounting。
- 单窗口 `20250401-20250430` 复验：V1 TopN=`3`，V2 entry intents=`3`，V2 buy orders=`3`；intent extra/missing 与 order extra/missing 均为空。
- 同窗口 primary 已从 `topn_selection_alignment_gap` 经 `order_generation_gap` 收敛回 `execution_or_rejection_gap`；剩余 V2 orders/fills/rejections=`4 / 4 / 4`，仍有 ledger / net-value delta。

当前判断：

- root TopN / precheck selection date+symbol 口径在 202504 样本上已对齐。
- 当前下一主阻塞是 V2 execution / rejection 语义与 V1 trade-segment/vectorized 口径归因，以及 ledger / net-value 差异收敛。
- 完整三窗口语义报告已确认该结论推广到 `202503`、`202504`、`202505`：`primary_counts={"execution_or_rejection_gap": 3}`，`topn_selection_alignment_gap` 与 `order_generation_gap` 不再出现；三窗口 V1 TopN、V2 entry intents、V2 buy orders 的 date+symbol extra/missing 均为空。

### 5.7 Execution / Rejection Attribution

2026-05-19 已把当前 `execution_or_rejection_gap` 进一步拆到拒单原因层：

- root `PortfolioStageResult` 已新增 `portfolio_rejections_df` 一等 artifact，`PortfolioRunResult.portfolio_rejections_df_or_none()` 成为稳定访问器。
- V2 root projection 现在导出稳定拒单 frame schema，并在 stage diagnostics 中补充 `rejection_reason_counts`。
- `tools/v2_semantic_gap_report.py` 已升级到 `schema_version=3`，新增 `rejections_summary.by_reason`、`by_stage_reason`、`by_date_side_reason` 与拒单样本行。
- 完整三窗口报告已刷新：`output/tools/v2_semantic_gap/gap_report.json`。

三窗口归因结果：

- `20250301-20250331`：V2 orders/fills/rejections=`10 / 10 / 10`；rejection reasons=`partial_fill_position_limit=5`、`partial_fill_volume_cap=5`，均为 `execution` stage。
- `20250401-20250430`：V2 orders/fills/rejections=`4 / 4 / 4`；rejection reasons=`partial_fill_position_limit=1`、`partial_fill_volume_cap=3`，均为 `execution` stage。
- `20250501-20250531`：V2 orders/fills/rejections=`12 / 12 / 12`；rejection reasons=`partial_fill_position_limit=6`、`partial_fill_volume_cap=6`，均为 `execution` stage。

当前判断：

- selection / order proposal 已不是当前差异来源；拒单全部来自 V2 production execution guard。
- 当前下一步应对比 V2 部分成交与剩余拒单语义、V1 legacy trade-segment/vectorized 成交口径、以及 ledger / net-value 传播路径。
- 在完成该归因前，V2 可以继续作为默认孵化路径运行，但仍不应宣布 full V1 parity 冻结。

### 5.8 Execution Fill Semantics Attribution

2026-05-19 已进一步确认 execution gap 的真实形态：

- `tools/v2_semantic_gap_report.py` 已升级到 `schema_version=4`，新增 `order_execution_attribution`。
- V1 `trade_segments_summary` 已补 `by_entry_date`、`by_exit_date`、`by_entry_exit_date`，并在样本中保留 `买入日`、`卖出日`、`盈亏`。
- root V2 `portfolio_orders_df.status` 已把有成交且有剩余拒单的订单标为 `partial_filled_rejected`，Web exporter 展示为 `部分成交/剩余拒绝`。
- 完整三窗口报告已刷新：`output/tools/v2_semantic_gap/gap_report.json`。

三窗口逐单结果：

- `20250301-20250331`：V2 orders=`10`，全部为 `partial_fill_with_rejected_remainder`。
- `20250401-20250430`：V2 orders=`4`，全部为 `partial_fill_with_rejected_remainder`。
- `20250501-20250531`：V2 orders=`12`，全部为 `partial_fill_with_rejected_remainder`。
- 三窗口 `fully_filled_orders=0`、`zero_fill_rejected_orders=0`、`open_unfilled_or_skipped_orders=0`。

当前判断：

- V2 当前不是“拒单导致无成交”，而是每张订单都有实际 fill，同时剩余数量被 execution guard 拒绝。
- 当前差异高度集中在 V2 production liquidity / position guard 与 V1 legacy trade-segment/vectorized 口径之间。
- 下一步应检查 `max_volume_fraction` / liquidity cap 默认值与 V1 兼容 profile，而不是继续改 entry、selection 或 order proposal。

### 5.9 Liquidity Cap / Rule Profile Attribution

2026-05-20 已把 V2 execution gap 继续归因到 rule profile 配置层。

执行结果：

- V2 rule profile 已新增显式 `execution.volume_limit_enabled` 字段，并编译到 broker profile 与 execution policy。
- root V2 mapper 现在尊重根配置 `[trade_constraints] enable_volume_limit=0`，将 V2 `rule_volume_limit_enabled` 置为 `False`。
- `max_participation_rate=0.05` 仍保留为 `rule_max_volume_fraction`，但在 `volume_limit_enabled=False` 时不参与 bar liquidity capacity 截断。
- `tools/v2_semantic_gap_report.py` 已升级到 `schema_version=5`，新增 `rule_profile_summary`。

三窗口复验结果：

- 报告：`output/tools/v2_semantic_gap/gap_report.json`。
- `case_count=3`、`primary_counts={"execution_or_rejection_gap": 3}`。
- 三窗口均显示 `rule_volume_limit_enabled=False`、`rule_max_volume_fraction=0.05`。
- `partial_fill_volume_cap` 已从三窗口真实数据拒单原因中消失；剩余拒单集中到 `insufficient_cash`、`partial_fill_cash_limit`、`no_position` 与 position-limit 类约束。

当前判断：

- 已确认上一轮 volume-cap gap 是 root 配置开关映射问题，不是 entry / selection / order proposal 问题。
- V2 仍未达到 V1 full parity；下一步应归因 cash / position guard、sell settlement 与 ledger / net-value 传播口径。

### 5.10 Cash / Position Guard Attribution

2026-05-20 当前新增目标：把剩余 execution gap 继续拆到 cash / position guard 与 ledger 传播层。

本阶段约束：

- 不再继续修改 liquidity cap；`partial_fill_volume_cap` 已从当前真实数据拒单原因中消失。
- 先在 gap report 中输出现金 / 持仓约束证据，再决定是否需要 V1-compatible profile。
- 不关闭 V2 production cash / position guard 来追求表面净值接近。
- 当前重点拒单原因是 `insufficient_cash`、`partial_fill_cash_limit`、`no_position` 与 position-limit 类剩余约束。

执行结果：

- V2 rejection metadata、root `portfolio_rejections_df` 与 semantic gap report 已补齐 cash / position guard 证据。
- `tools/v2_semantic_gap_report.py` 已升级到 `schema_version=6`，新增 `cash_position_guard_summary`。
- 最新完整三窗口报告：`output/tools/v2_semantic_gap/gap_report.json`。

三窗口归因结果：

- `20250301-20250331`：`cash:partial_fill_cash_limit=1`、`position:partial_fill_position_limit=1`。
- `20250401-20250430`：`cash:partial_fill_cash_limit=1`、`cash:insufficient_cash=1`。
- `20250501-20250531`：`cash:insufficient_cash=3`、`cash:partial_fill_cash_limit=1`、`position:no_position=3`、`position:partial_fill_position_limit=1`。

当前判断：

- 剩余 execution gap 已明确收敛为 V2 production cash ledger / position guard 与 V1 legacy trade-segment/vectorized 口径差异。
- 下一步应检查 V2 buying power、pending proceeds、settlement lag 与 V1 槽位资金口径，而不是关闭 position guard 或继续修改 selection。

### 5.11 Buying Power / Settlement / Ledger Attribution

2026-05-20 已把 cash / position guard 继续拆到 buying power、pending proceeds、sell settlement lag 与 ledger / net-value 传播路径。

本阶段约束：

- 不关闭 V2 cash guard、position guard 或 settlement lag。
- 优先投影 V2 fill / rejection / ledger 已有 metadata，形成稳定报告字段。
- 不把 V1 trade-segment 当成 V2 cash ledger 的同构对象。
- 如需要兼容，应形成显式 V1-compatible cash profile，而不是在 execution/accounting helper 中隐式分叉。

执行结果：

- root `portfolio_fills_df` 已暴露 cash / pending proceeds / buying power / position before-after 字段。
- `tools/v2_semantic_gap_report.py` 已升级到 `schema_version=7`，新增 `cashflow_transition_summary`。
- 最新完整三窗口报告：`output/tools/v2_semantic_gap/gap_report.json`。

三窗口归因结果：

- 汇总：`case_count=3`、`primary_counts={"execution_or_rejection_gap": 3}`、`category_counts={"diagnostic_metric_gap": 1, "execution_or_rejection_gap": 3, "io_skip_context": 3, "ledger_or_net_value_gap": 3}`。
- `20250301-20250331`：cashflow rows=`10`；剩余 guard families 为 `cash:partial_fill_cash_limit=1`、`position:partial_fill_position_limit=1`。
- `20250401-20250430`：cashflow rows=`3`；`688056.SH` 卖出后 `settled_cash=1089.36`、`pending_proceeds=972680.26`、`buying_power=973769.62`，随后 `688179.SH` 仅成交 `72300 / 74200`，买后 `buying_power=556.53`，解释后续 `300765.SZ` 的 `insufficient_cash`。
- `20250501-20250531`：cashflow rows=`6`；剩余 guard families 为 `cash:insufficient_cash=3`、`cash:partial_fill_cash_limit=1`、`position:no_position=3`、`position:partial_fill_position_limit=1`。

当前判断：

- V2 剩余 gap 已收敛到 production cash ledger / settlement / buying-power / position-guard 语义，而不是 entry、selection、order proposal 或 liquidity cap。
- 下一步应选择显式 V1-compatible cash profile，或调整 root portfolio sizing 到 V2 真实 buying power / lot 语义；不应关闭 guard 或在 helper 中隐式兼容。

### 5.12 Production Buying-Power-Aware Portfolio Sizing

2026-05-20 已按“取消隐式兼容、采用最干净方案”完成 root portfolio sizing 语义前移。

执行结果：

- `TopNEqualWeightPortfolioPolicy` 现在维护可审计 sizing cash state，按估算 execution date 滚动 `settled_cash` / `pending_proceeds`，买入消耗 buying power，卖出释放 pending proceeds。
- root `portfolio_orders_df` 已暴露 `sizing_cash_date`、`sizing_settled_cash_before/after`、`sizing_pending_proceeds_before/after`、`sizing_buying_power_before/after`。
- `tools/v2_semantic_gap_report.py` 已升级到 `schema_version=8`，新增 `portfolio_sizing_gap` 分类，用于区分“已选 entry 因 production sizing 资金不足跳过”和普通 order generation bug。
- 本阶段未新增 V1-compatible cash profile，也未关闭 cash / position / settlement guard。

三窗口归因结果：

- 汇总：`case_count=3`、`primary_counts={"portfolio_sizing_gap": 3}`、`category_counts={"diagnostic_metric_gap": 2, "execution_or_rejection_gap": 3, "io_skip_context": 3, "ledger_or_net_value_gap": 3, "portfolio_sizing_gap": 3}`。
- `20250301-20250331`：`688386.SH` 在 portfolio 阶段因 `insufficient_cash` 跳过。
- `20250401-20250430`：`688179.SH` 已按 buying power 缩到 `72300` 并完整成交；`300765.SZ` 在 portfolio 阶段因 `insufficient_cash` 跳过。
- `20250501-20250531`：多笔 entry 在 portfolio 阶段因 `insufficient_cash` 跳过，不再依赖 execution zero-fill cash rejection 暴露常规 sizing 失败。

当前判断：

- V2 的 execution cash guard 不再是主要问题；剩余主差异已明确为 V2 production sizing 与 V1 legacy slot/vectorized trade-segment 资金口径差异。
- 下一步如继续追求 V1 数值接近，应单独设计显式 legacy slot-sizing policy；如目标是 V2 production cutover，应接受该差异并限定 parity 口径。

### 5.13 Portfolio Sizing Correctness Bugfix

2026-05-20 代码审查后完成独立 correctness 修复：

- `PortfolioContext.cash` 已从默认 `0.0` 改为 `float | None`，避免显式零现金被误判为“未提供现金”并回退到 `initial_cash`。
- portfolio sizing state 已把 `margin_headroom` / `margin_debt` 与 `settled_cash` 分离，orders metadata 不再把融资额度伪装为 settled cash。
- root orders projection 与 semantic gap orders summary 已输出 `sizing_margin_headroom_before/after`、`sizing_margin_debt_before/after`。
- `portfolio_sizing_gap` 分类已改为读取完整 `portfolio_sizing_skip_keys`，不再依赖 `rejections_summary.head` 样本，因此 `max_records` 不会改变 primary gap 分类。

边界：

- 本次修复没有改变 V2 主路径仍是“全期 intents/orders 先生成，再 execution/accounting”的结构事实。
- 长期最干净方案仍是独立 interleaved runner：按交易日执行 intents -> sizing -> execution -> accounting ledger -> 下一交易日 sizing。

### 5.14 Interleaved Default Cutover and Post-cutover Monitoring

2026-05-20 已完成 V2 runner 默认切换与后观测：

- `config/config.ini` 与 root config parser fallback 默认均为 `v2_runner_mode=interleaved`。
- production runtime、request-builder evidence、runner-mode decision contract 与 rollout observability 均以 `interleaved` 作为默认 runner。
- `RUN_V2_RUNNER_MODE=batch` / `[run] v2_runner_mode=batch` 保留为显式 rollback / diagnostic mode。
- root / AI / validation / Web 默认 V2 smoke 均进入 `interleaved`；batch rollback smoke 仍可进入 `batch`。

代表性验证：

- Targeted suite：`103 passed`。
- `20250801-20250831` 默认 interleaved V2-only probe：V2 `status=completed`，`final_net_value=1.108261996947`，`orders/fills/rejections/skips=32/32/0/2`，elapsed=`99.583s`。
- 默认三窗口 V2-only matrix：报告 `output/tools/v2_default_interleaved_post_cutover_matrix/matrix.json`，`case_count=3`、V2 completed runs=`3`、`engine_failures=0`、`v2_blockers=0`、`incomplete_matrix=3`。
- 三窗口 runner evidence 均为 `runner_mode_default=interleaved`、`root_v2_runner_mode=interleaved`、`production_runner_mode=interleaved`。

三窗口默认 interleaved 结果：

| window | status | elapsed | final net value | max drawdown | orders / fills / rejections / skips | prefix refresh / reuse |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `20250301-20250331` | `completed` | `453.761s` | `1.075252253113` | `0.003240823640` | `10 / 10 / 0 / 6` | `11 / 10` |
| `20250401-20250430` | `completed` | `425.158s` | `1.011438247997` | `0.014067063851` | `4 / 4 / 0 / 2` | `5 / 16` |
| `20250501-20250531` | `completed` | `498.298s` | `1.035625208371` | `0.031822941357` | `12 / 12 / 0 / 2` | `11 / 8` |

当前判断：

- 默认 `interleaved` 功能路径已通过 post-cutover 观测；当前无功能失败触发 batch rollback。
- 多窗口 root pipeline 性能风险明确：三窗口总 elapsed=`1377.218s` / `22.95min`，下一步优先做性能剖析与缓存/数据加载优化。
- full V1 parity 仍未冻结；`incomplete_matrix` 仅来自 V2-only 工具缺少 V1 对照，不代表 V2 run 失败。

### 5.15 Default Interleaved Performance Profiling and First Optimization

2026-05-21 已完成 2.36 单窗口性能剖析与首轮语义不变优化：

- profiling artifact：`output/tools/v2_default_interleaved_profile_202504_read_window_fix/matrix.json`。
- 优化点：root signal frame 构建改为 `[joblib].n_jobs` 控制的 threading 并行；V2 price read window 改为 start-only warmup，future end 只扩展 `NEXT_OPEN` / settlement 必需交易日。
- `20250401-20250430` 同一 profiling harness 下，elapsed 从 `138.486s` 降至 `93.633s`，root total 从 `138.149s` 降至 `93.348s`。
- 交易语义未漂移：final net value=`1.017521655384`，max drawdown=`0.014381992925`，orders/fills/rejections=`4/4/0` 均保持不变。
- IO diagnostics 有预期变化：`v2_price_frame_read_end_date` 从 `20260518` 收敛到 `20250506`，`v2_price_frame_skipped_count` 从 `2` 增到 `500`，原因是缩短 read window 后窗口内无行情股票被显式 skip，不代表交易语义变化。
- 剩余性能热点：`v2_load_price_frames_sec≈47.7s`、`v2_build_root_signal_frames_sec≈38.7s`；下一轮最高 ROI 是 price frame 批量读取 / 跨窗口缓存。

### 5.16 Three-window Performance Follow-up

2026-05-21 已完成 2.37 三窗口复验与 price-frame 优化评估：

- 三窗口 read-window fix 复验 artifact：`output/tools/v2_default_interleaved_three_window_read_window_fix/matrix.json`，三窗口 V2 runs 均 completed，总 elapsed=`305.004s`。
- 最终采用项：新增 `StrategySpec.price_columns`；当前默认生成策略声明 OHLCV，V2 root mapper 据此把 price-frame `daily_fields` 裁剪为 `["volume"]`。
- 不采用项：root mapper 覆盖区间缓存与逐 symbol `COUNT(*)` availability probe 均已真实评估但不接入默认路径，原因是不能稳定降低总耗时且会增加结构复杂度。
- 最终实现 artifact：`output/tools/v2_default_interleaved_three_window_price_columns_final/matrix.json`；三窗口交易语义与 read-window fix 基线一致，final/drawdown/orders/fills/rejections 不变。
- 性能结论：字段契约是干净结构改进，但不是稳定显著性能优化；最终三窗口 elapsed=`314.545s`，瓶颈仍是 `v2_load_price_frames_sec≈40-41s` 与 `v2_build_root_signal_frames_sec≈47-55s`。
- 下一步优先级调整：停止在低 ROI price-frame 缓存上加复杂度，转向 root signal-frame construction / 策略指标计算优化。

### 5.17 Root Selection Signal-frame Split

2026-05-21 已完成 2.38 代码实现、单元验证与真实三窗口复验：

- 干净结构：root mapper 已显式拆分 `runtime_signal_frames` 与 `selection_signal_frames`；runtime frames 供 `LegacySignalAdapter` 生成 production intents，selection frames 只供 TopN/precheck。
- 性能意图：selection frames 只保留买入事件行和 selection 必需列，避免把完整日级空方向行与无关指标列送入 `run_signal_pipeline()` 的 concat/sort/groupby。
- 语义保护：`run_signal_pipeline(price_frames=...)` 已改为传入 OHLCV price frames，不再用 signal frames 兼作行情源；窗口内无买入事件时显式返回空 selection result。
- 验证：`tests/test_v2_request_mapper.py` -> `32 passed`；`tests/test_v2_request_mapper.py tests/test_signal_payload_extra_columns.py tests/test_read_ohlcv_fallback.py` -> `56 passed`；相关 `py_compile` 通过。
- 真实三窗口 artifact：`output/tools/v2_default_interleaved_three_window_signal_split/matrix.json`，三窗口 V2 runs 均 completed。
- 对照结论：`202503` / `202504` 与 2.37 final artifact 的 final/drawdown/orders/fills/rejections 一致；`202505` 多出 `2025-05-30 301093.SZ` long，orders/fills 从 `12/12` 变为 `13/13`，final net value 从 `1.032091668353` 变为 `1.035305882575`。
- 归因：差异来自旧路径把 signal frames 兼作 precheck price frames，导致窗口末 `NEXT_OPEN` 买入缺窗口后 next bar 被误过滤；2.38 改用 OHLCV price frames 后正确放行。该项应登记为语义修正，不是纯性能优化漂移。

### 5.18 Root Signal Build Profiling

2026-05-21 已启动 2.39 V2-native root signal build profiling：

- 目标：继续优化 `v2_build_root_signal_frames_sec`，但先把 root signal-frame construction 拆成可审计阶段耗时，再决定是否优化策略指标、state machine 或 frame materialization。
- 干净边界：不恢复 V1 batch signal-frame reuse；不改变 `trade_function` 输出合同、state machine、TopN/precheck、production intent、execution 或 accounting 语义。
- 已实现 diagnostics：processed / skipped symbol count、input / processed / selection rows、`trade_func`、state machine、postprocess、selection materialization 的总耗时与均值，以及 observed stage 总耗时。
- 验证：`tests/test_v2_request_mapper.py` -> `32 passed`；`tests/test_v2_request_mapper.py tests/test_signal_payload_extra_columns.py tests/test_read_ohlcv_fallback.py` -> `56 passed`；`projects/engine_v2` 内 `tests/test_portfolio_policy.py tests/test_rule_profile_compiler.py tests/test_production_runtime.py` -> `52 passed`。
- 当前判断：2.39 第一阶段是观测能力，不是最终性能优化；下一步应基于真实三窗口 diagnostics 判断 `trade_func`、state machine 与 materialization 的主要耗时占比，再选择可显著优化的 V2 原生方案。

---

## 6. 当前技术债判断

当前最大的结构变化已经完成，重点不再是“descriptor-only rollout 是否冻结”，而是：

1. 继续做 default interleaved root pipeline 性能优化，优先 root signal-frame construction / 策略指标计算
2. 继续维持 batch / V1 rollback 路径，但不把它们当作默认开发主线
3. 继续维持 gate / docs / tests 三者的一致性，避免再次发生“代码已前进，状态文档仍滞后”

因此，当前更应避免的债务是：

- 再次回到只补 descriptor 不补实现
- 为了小 diff 把新能力继续塞回旧 stub /旧边界
- 让 rollout callable chain 与 manifest / docs 状态再次漂移
- 为了追求短期耗时，把 interleaved 的 daily ledger state semantics 回退成 batch 语义

---

## 7. 下一步建议

建议优先顺序：

1. 优化 root signal-frame construction / 策略指标计算，目标压低 `v2_build_root_signal_frames_sec`
2. 后续如继续 price-frame 优化，应先做 data adapter 批量 availability / L2 coverage，而不是 root mapper 跨窗口状态缓存
3. 继续补 default / Web / AI surface 的 observability snapshot 稳定性测试
4. 保持当前事实入口以本快照、`README.md`、`docs/README.md`、测试断言为准

---

## 8. 参考文档

- `README.md`
- `docs/README.md`
- `docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md`
- `docs/ENGINE_V2_PRODUCTION_ROLLOUT_IMPLEMENTATION_2026-05-18.md`
- `docs/ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md`
- `docs/ENGINE_V2_TECH_DEBT_ANALYSIS_2026-05-05.md`
