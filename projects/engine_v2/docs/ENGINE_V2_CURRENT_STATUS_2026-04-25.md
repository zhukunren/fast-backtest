# Engine V2 current status snapshot

**文档状态**: active snapshot
**快照日期**: 2026-04-25
**适用范围**: `projects/engine_v2/` 独立子项目
**对应 gate 提交**: `a6ae2e2 feat(engine_v2): open adapter gate with ledger cash caveat`
**当前维护基线**: `322e1cb chore(engine_v2): clean status docs and temp artifacts`

---

## 1. 一句话结论

V2 当前已经可以作为 repo-local replacement diagnostics 与 V2 内部 adapter-facing contract 继续使用：`replace_gate = ready`、`adapter_gate = ready`。但它仍不能进入主项目生产链路或默认入口：`rollout_gate = not_ready`。

本快照建议：在 adapter gate 已打开后先做有边界的技术债与结构债收口，再恢复有限孵化。2026-04-26 已完成 debt-stop round 1-5：`ENGINE_V2_CLI_ADAPTER_SPLIT_PLAN_2026-04-26.md`、`ENGINE_V2_SHADOW_CONTRACT_SPLIT_PLAN_2026-04-26.md`、`ENGINE_V2_SHADOW_REGISTRY_SPLIT_PLAN_2026-04-26.md`、`ENGINE_V2_SHADOW_RUNNER_ARTIFACT_SPLIT_PLAN_2026-04-26.md` 与 `ENGINE_V2_SHADOW_BRIDGE_DIFF_SPLIT_PLAN_2026-04-26.md`，gate assessment、shadow contract / selector、shadow case registry、shadow runner / artifact surface、V1 bridge、diff builder 与 shared utils 已从 CLI / runner 继续抽出。随后 `ENGINE_V2_INTERNAL_RUNTIME_SURFACE_CONTRACT_PLAN_2026-04-26.md` 恢复了仅限 V2 内部的 runtime-surface contract 孵化，新增 `RuntimeSurfaceContract` / `describe_runtime_surface_contract()`，并继续阻止 production runtime surface 与 default entrypoint cutover。`ENGINE_V2_PRODUCTION_RUNTIME_SURFACE_CONTRACT_PLAN_2026-04-26.md` 冻结了 production runtime surface descriptor：`ProductionRuntimeSurfaceContract` / `describe_production_runtime_surface_contract()` 已可读，但 `callable_entrypoint = not_open`。`ENGINE_V2_PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_PLAN_2026-04-26.md` 继续冻结 production implementation boundary 与 consumer ownership descriptors：`implementation_entrypoint = not_implemented`。`ENGINE_V2_PRODUCTION_IO_ADAPTER_CONTRACT_PLAN_2026-04-26.md` 冻结 production IO adapter descriptor：`ProductionIOAdapterContract` / `describe_production_io_adapter_contract()` 已可读。`ENGINE_V2_PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_CONTRACT_PLAN_2026-04-26.md` 冻结 calendar / corporate action adapter descriptor：`ProductionCalendarCorporateActionAdapterContract` / `describe_production_calendar_corporate_action_adapter_contract()` 已可读。`ENGINE_V2_PRODUCTION_BROKER_RULE_PROFILE_CONTRACT_PLAN_2026-04-26.md` 冻结 broker rule profile descriptor：`ProductionBrokerRuleProfileContract` / `describe_production_broker_rule_profile_contract()` 已可读。`ENGINE_V2_PRODUCTION_ROLLOUT_OBSERVABILITY_CONTRACT_PLAN_2026-04-26.md` 冻结 rollout observability descriptor：`ProductionRolloutObservabilityContract` / `describe_production_rollout_observability_contract()` 已可读，但 production pipeline 仍 `not_implemented`。`ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-26.md` 冻结 production IO implementation plan descriptor：`ProductionIOImplementationPlanContract` / `describe_production_io_implementation_plan_contract()` 已可读，但 implementation execution 仍 `not_executed`。`ENGINE_V2_PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-26.md` 冻结 calendar / corporate action implementation plan descriptor：`ProductionCalendarCorporateActionImplementationPlanContract` / `describe_production_calendar_corporate_action_implementation_plan_contract()` 已可读，但 implementation execution 仍 `not_executed`。`ENGINE_V2_PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-26.md` 冻结 broker rule profile implementation plan descriptor：`ProductionBrokerRuleProfileImplementationPlanContract` / `describe_production_broker_rule_profile_implementation_plan_contract()` 已可读，但 implementation execution 仍 `not_executed`。`ENGINE_V2_PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-27.md` 冻结 rollout observability implementation plan descriptor：`ProductionRolloutObservabilityImplementationPlanContract` / `describe_production_rollout_observability_implementation_plan_contract()` 已可读，但 implementation execution 仍 `not_executed`。`ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT_PLAN_2026-04-27.md` 冻结 production IO implementation execution approval descriptor：`ProductionIOImplementationExecutionApprovalContract` / `describe_production_io_implementation_execution_approval_contract()` 已可读，但 `approval_status = not_approved`、`execution_status = not_started`、implementation execution 仍 `not_executed`。最新 `ENGINE_V2_PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT_PLAN_2026-04-27.md` 冻结 calendar / corporate action implementation execution approval descriptor：`ProductionCalendarCorporateActionImplementationExecutionApprovalContract` / `describe_production_calendar_corporate_action_implementation_execution_approval_contract()` 已可读，但 `approval_status = not_approved`、`execution_status = not_started`、implementation execution 仍 `not_executed`，rollout 仍关闭。

2026-04-27 已按清债优先完成 `ENGINE_V2_RUNTIME_PRODUCTION_DESCRIPTOR_SPLIT_PLAN_2026-04-27.md`：production descriptor constants / dataclasses / `describe_production_*()` 已迁入 `src/engine_v2/adapters/production_contracts.py`，shared runtime surface constants 已迁入 `src/engine_v2/adapters/runtime_surfaces.py`，`src/engine_v2/adapters/runtime.py` 保留 V2 内部 runtime adapter 入口并兼容 re-export；manifest/gate 语义不变，rollout 仍关闭。随后 `ENGINE_V2_GATE_PRODUCTION_EVIDENCE_SPLIT_PLAN_2026-04-27.md` 继续清债：production rollout evidence builder 已迁入 `src/engine_v2/adapters/gate_production_evidence.py`，`gate_assessment.py` 保留 replace / adapter / rollout gate 主流程，gate manifest 值不变。本轮 `ENGINE_V2_SHADOW_CASE_FAMILY_SPLIT_PLAN_2026-04-27.md` 继续无行为清债：concrete shadow case factories 与 shared builders 已迁入 `src/engine_v2/adapters/shadow_cases/` family modules，`shadow_case_registry.py` 保留 registry / compatibility entrypoint，case id、manifest 与 gate 语义不变。2026-04-28 继续完成 `ENGINE_V2_EXECUTION_CONTROL_ORDER_SPLIT_PLAN_2026-04-28.md`：pending-GTC cancel / replace / modify control-order helper 与 dataclass 已迁入 `src/engine_v2/execution/order_control.py`，`LongOnlyNextOpenExecutionPolicy` 通过 shared mixin 保留原 private helper surface，long-only / long-short 行为不变，rollout 仍关闭。随后完成 `ENGINE_V2_EXECUTION_ORDERBOOK_LIQUIDITY_SPLIT_PLAN_2026-04-28.md`：orderbook depth、side-specific price / volume column、liquidity pool 与 depth pricing helper 已迁入 `src/engine_v2/execution/orderbook_liquidity.py`，long-only / long-short 行为不变，rollout 仍关闭。继续完成 `ENGINE_V2_EXECUTION_CASH_MARGIN_CLOSEOUT_SPLIT_PLAN_2026-04-28.md`：long-only cash settlement、maintenance check、forced maintenance closeout 与 closeout rejection helper 已迁入 `src/engine_v2/execution/cash_margin_closeout.py`，long-only / long-short 行为不变，rollout 仍关闭。随后完成 `ENGINE_V2_EXECUTION_LONG_SHORT_BORROW_LOCATE_SPLIT_PLAN_2026-04-28.md`：long-short fill state、locate recall closeout、borrow capacity 与 short borrow fee helper 已迁入 `src/engine_v2/execution/long_short_borrow_locate.py`，long-short 行为不变，rollout 仍关闭。

---

## 2. Gate 快照

| 层级 | 当前状态 | 说明 |
| --- | --- | --- |
| `stage` | `adapter_gate_ready_rollout_gate_closed` | 当前阶段已经越过 adapter-facing gate，但 rollout 仍关闭。 |
| `replace_gate` | `ready` | fixed shadow suite 已形成 machine-readable replace-gate diagnostics boundary。 |
| `adapter_gate` | `ready` | V2 内部 shadow adapter 与 non-fixed runtime adapter contract 已冻结。 |
| `adapter_gate_policy` | `ready_with_ledger_cash_caveat` | adapter 消费方可以读取 ledger cash，但不能把 suite-wide `ledger.cash` 当成全局 expected-parity。 |
| `rollout_gate` | `not_ready` | production runtime surface、implementation boundary、consumer ownership、production IO adapter、production IO implementation plan、production IO implementation execution approval、calendar / corporate action adapter、calendar / corporate action implementation plan、calendar / corporate action implementation execution approval、broker rule profile、broker rule profile implementation plan、rollout observability 与 rollout observability implementation plan 已有 descriptor，但 callable / implemented entrypoint、IO 与 calendar approval / execution、broker / observability plan execution、真实 provider / monitoring binding、consumer invocation approval 与 default entrypoint cutover 仍 blocked。 |
| `global_expected_parity_contract` | `not_frozen` | suite-wide global parity contract 尚未冻结。 |

当前 fixed shadow suite 仍是 `117` 个 repo-local case：`52` 个 expected-parity slice 与 `65` 个 intentional-divergence slice。`replace_gate_contract` 覆盖 `117` 条，`runtime_contract` 覆盖其中 `111` 条 broader runtime cases，另外 `6` 条保留为 baseline parity floor。

---

## 3. 当前允许和禁止的 surface

允许继续使用的 surface：

- Repo-local CLI shadow：`python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir <temp-dir>`。
- V2 内部 Python shadow adapter：`ShadowAdapterRequest` / `ShadowAdapterResult` / `run_shadow_adapter`。
- V2 内部 non-fixed runtime adapter 与 descriptor：`RuntimeAdapterRequest` / `RuntimeAdapterResult` / `RuntimeSurfaceContract` / `ProductionRuntimeSurfaceContract` / `ProductionRuntimeImplementationBoundaryContract` / `ProductionRuntimeConsumerOwnershipContract` / `ProductionIOAdapterContract` / `ProductionIOImplementationPlanContract` / `ProductionIOImplementationExecutionApprovalContract` / `ProductionCalendarCorporateActionAdapterContract` / `ProductionCalendarCorporateActionImplementationPlanContract` / `ProductionCalendarCorporateActionImplementationExecutionApprovalContract` / `ProductionBrokerRuleProfileContract` / `ProductionBrokerRuleProfileImplementationPlanContract` / `ProductionRolloutObservabilityContract` / `ProductionRolloutObservabilityImplementationPlanContract` / `describe_runtime_surface_contract()` / `describe_production_runtime_surface_contract()` / `describe_production_runtime_implementation_boundary_contract()` / `describe_production_runtime_consumer_ownership_contract()` / `describe_production_io_adapter_contract()` / `describe_production_io_implementation_plan_contract()` / `describe_production_io_implementation_execution_approval_contract()` / `describe_production_calendar_corporate_action_adapter_contract()` / `describe_production_calendar_corporate_action_implementation_plan_contract()` / `describe_production_calendar_corporate_action_implementation_execution_approval_contract()` / `describe_production_broker_rule_profile_contract()` / `describe_production_broker_rule_profile_implementation_plan_contract()` / `describe_production_rollout_observability_contract()` / `describe_production_rollout_observability_implementation_plan_contract()` / `run_runtime_adapter`。
- Repo-local test / contract harness：`tests/test_cli_shadow.py`、`tests/test_runtime_adapter.py`、`tests/test_v1_v2_baselines.py`。

仍禁止打开的 surface：

- callable / implemented production runtime entrypoint 与主项目 production runtime chain。
- granted production IO implementation execution approval、executed production IO implementation plan、implemented production IO adapter 或直接绑定真实 production source。
- granted calendar / corporate action implementation execution approval、executed implementation plan、implemented adapter 或直接绑定真实 provider。
- executed broker rule profile implementation plan、implemented broker rule profile provider 或直接绑定真实 broker rule。
- executed rollout observability implementation plan、implemented rollout observability pipeline 或直接绑定真实 monitoring / rollback 系统。
- 默认 engine entrypoint / default cutover。
- 主项目 CLI、web、AI 或其它 production consumer 直接接入 V2。
- 把 suite-wide `ledger.cash` 提升为全局 expected-parity contract。

---

## 4. 当前已稳定的能力

- Standalone `engine-v2` package scaffold、核心 `RunSpec` / `EngineRequest` / `RunResult` 合同仍有效。
- Long-only / long-short accounting、settlement lag、pending proceeds、margin、short borrow、forced closeout 等最小内核能力已落地。
- Shadow CLI 与 Python adapter 可以输出 case-level `case_manifest.json`、`v1_result.json`、`v2_result.json`、`shadow_diff.json`，以及 suite-level `shadow_suite_manifest.json`。
- `shadow_suite_manifest.json` 已包含 machine-readable coverage counters、contract-family counters、readiness items 与 gate assessment。
- Diff-driven payload projection 已把 `execution_replay` 与 `broker_report` 对齐到队列、残量、orderbook、closeout 解释字段。

---

## 5. 技术债 / 结构债判断

已完成一轮短暂停顿与结构债收口；恢复孵化时仍需严格限制范围，原因如下：

1. `src/engine_v2/adapters/cli.py` 清理前约 `12615` 行，混合了 case registry、V1 bridge、shadow runner、artifact 写入、manifest 聚合与 gate assessment；debt-stop round 1-5 已把 gate assessment 抽到 `src/engine_v2/adapters/gate_assessment.py`，把 shadow contract / selector 抽到 `src/engine_v2/adapters/shadow_contracts.py`，把 case registry / factories 抽到 `src/engine_v2/adapters/shadow_case_registry.py`，把 runner / artifact / manifest surface 抽到 `src/engine_v2/adapters/shadow_runner.py`，并把 V1 bridge、diff builder 与 shared helper 抽到 `src/engine_v2/adapters/shadow_v1_bridge.py`、`src/engine_v2/adapters/shadow_diff.py`、`src/engine_v2/adapters/shadow_utils.py`；`cli.py` 已降到约 `95` 行，`shadow_runner.py` 已降到约 `0.7k` 行。当前有限孵化已冻结内部 runtime surface contract descriptor、production runtime surface descriptor、production implementation boundary descriptor、consumer ownership descriptor、production IO adapter descriptor、production IO implementation plan descriptor、calendar / corporate action adapter descriptor、calendar / corporate action implementation plan descriptor、broker rule profile descriptor、broker rule profile implementation plan descriptor、rollout observability descriptor、rollout observability implementation plan descriptor、production IO implementation execution approval descriptor 与 calendar / corporate action implementation execution approval descriptor，但 production callable entrypoint 继续 `not_open`、production IO 与 calendar / corporate action execution approval 继续 `not_approved`、production IO、calendar / corporate action、broker rule profile 与 rollout observability implementation plan 继续 `not_executed`、production providers / pipelines 继续 `not_implemented`，并对明确 production/default/Web/AI/main-project surface tag 增加 guardrail。2026-04-27 清债已把 production descriptor surface 抽到 `src/engine_v2/adapters/production_contracts.py`，把共享 runtime surface 常量抽到 `src/engine_v2/adapters/runtime_surfaces.py`，`src/engine_v2/adapters/runtime.py` 已从约 `1.46k` 行降到约 `0.34k` 行且保留兼容 re-export；随后把 production gate evidence 抽到 `src/engine_v2/adapters/gate_production_evidence.py`，`src/engine_v2/adapters/gate_assessment.py` 已从约 `1.11k` 行降到约 `0.64k` 行；继续把 `shadow_case_registry.py` 从约 `7.9k` 行降到约 `0.27k` 行，concrete factories 拆入 `shadow_cases/basic.py`、`shadow_cases/control.py`、`shadow_cases/cash.py`、`shadow_cases/microstructure.py`、`shadow_cases/trade_function.py` 与 `shadow_cases/builders.py`；2026-04-28 又把 pending-GTC control-order helper 从 `execution/simulator.py` 拆到 `execution/order_control.py`，`simulator.py` 从约 `3.55k` 行降到约 `3.00k` 行；随后把 orderbook / liquidity helper 拆到 `execution/orderbook_liquidity.py`，`simulator.py` 继续降到约 `2.68k` 行；继续把 long-only cash / margin closeout helper 拆到 `execution/cash_margin_closeout.py`，`simulator.py` 降到约 `1.44k` 行；随后把 long-short borrow / locate helper 拆到 `execution/long_short_borrow_locate.py`，`long_short_simulator.py` 从约 `3.0k` 行降到约 `2.23k` 行。
2. `src/engine_v2/execution/simulator.py` 已先后拆出 pending-GTC control-order helper、orderbook / liquidity helper 与 long-only cash / margin closeout helper，降到约 `1.44k` 行；`src/engine_v2/execution/long_short_simulator.py` 已拆出 borrow / locate helper，降到约 `2.23k` 行，long-short maintenance closeout 逻辑后续仍需要更小的 contract boundary。
3. `docs/*.md` 清理前约 `116` 份；本轮新增状态、计划和历史索引后当前约 `144` 份，且旧计划文档仍大量出现在入口索引中；如果不降级为历史审计，下一轮很容易误读“过时计划”为当前事实。
4. 本轮清理前 repo-local 临时产物约 `247.36 MB`，说明 shadow / manual 验证产物需要更明确的落盘和忽略策略。
5. 当前 gate 事实在代码、测试、README、长计划文档之间重复出现，应该以 manifest contract + 当前状态快照为主，减少叙事文档漂移。

结论：结构债短暂停顿已经完成关键一轮，且已按最新判断恢复清债优先。`shadow_case_registry.py` family、execution control-order helper、orderbook / liquidity helper、long-only cash / margin closeout helper 与 long-short borrow / locate helper 已完成无行为拆分；下一步应继续拆 long-short maintenance closeout 边界，或收口 docs active / archive 约定。如恢复孵化，只能围绕 broker rule profile / rollout observability execution approval descriptor 做准备，仍不得打开 rollout。

---

## 6. 建议的 debt-stop 顺序

1. **已在本轮处理**：当前状态快照、docs 入口压缩、历史索引、临时产物清理、`.gitignore` 补洞。
2. **已完成前五刀**：manifest gate assessment、shadow contract / selector、concrete case registry / factories、shadow runner / artifact surface、V1 bridge 与 diff builder 已迁移。
3. **已恢复有限孵化**：`RuntimeSurfaceContract` / `describe_runtime_surface_contract()` 已冻结 V2 内部 runtime adapter surface；`ProductionRuntimeSurfaceContract` / `describe_production_runtime_surface_contract()` 已冻结 production runtime surface descriptor；`ProductionRuntimeImplementationBoundaryContract` / `describe_production_runtime_implementation_boundary_contract()` 与 `ProductionRuntimeConsumerOwnershipContract` / `describe_production_runtime_consumer_ownership_contract()` 已冻结 production implementation boundary / consumer ownership descriptors；`ProductionIOAdapterContract` / `describe_production_io_adapter_contract()` 已冻结 production IO adapter descriptor；`ProductionIOImplementationPlanContract` / `describe_production_io_implementation_plan_contract()` 已冻结 production IO implementation plan descriptor，execution 仍 `not_executed`；`ProductionIOImplementationExecutionApprovalContract` / `describe_production_io_implementation_execution_approval_contract()` 已冻结 production IO implementation execution approval descriptor，approval 仍 `not_approved`、execution 仍 `not_started`；`ProductionCalendarCorporateActionAdapterContract` / `describe_production_calendar_corporate_action_adapter_contract()` 已冻结 calendar / corporate action adapter descriptor；`ProductionCalendarCorporateActionImplementationPlanContract` / `describe_production_calendar_corporate_action_implementation_plan_contract()` 已冻结 calendar / corporate action implementation plan descriptor，execution 仍 `not_executed`；`ProductionCalendarCorporateActionImplementationExecutionApprovalContract` / `describe_production_calendar_corporate_action_implementation_execution_approval_contract()` 已冻结 calendar / corporate action implementation execution approval descriptor，approval 仍 `not_approved`、execution 仍 `not_started`；`ProductionBrokerRuleProfileContract` / `describe_production_broker_rule_profile_contract()` 已冻结 broker rule profile descriptor；`ProductionBrokerRuleProfileImplementationPlanContract` / `describe_production_broker_rule_profile_implementation_plan_contract()` 已冻结 broker rule profile implementation plan descriptor，execution 仍 `not_executed`；`ProductionRolloutObservabilityContract` / `describe_production_rollout_observability_contract()` 已冻结 rollout observability descriptor；`ProductionRolloutObservabilityImplementationPlanContract` / `describe_production_rollout_observability_implementation_plan_contract()` 已冻结 rollout observability implementation plan descriptor，execution 仍 `not_executed`；callable entrypoint 仍 `not_open`，provider / adapter / pipeline entrypoints 仍 `not_implemented`，不改变 rollout gate。
4. **已恢复清债**：`ENGINE_V2_RUNTIME_PRODUCTION_DESCRIPTOR_SPLIT_PLAN_2026-04-27.md` 已把 production descriptor 拆出 `runtime.py`，新增 `production_contracts.py` 与 `runtime_surfaces.py`，并保持 `engine_v2.adapters.runtime` / `engine_v2.adapters` 兼容 re-export；`ENGINE_V2_GATE_PRODUCTION_EVIDENCE_SPLIT_PLAN_2026-04-27.md` 已把 production rollout evidence builder 拆出 `gate_assessment.py`，新增 `gate_production_evidence.py`。
5. **已完成本轮清债**：`ENGINE_V2_SHADOW_CASE_FAMILY_SPLIT_PLAN_2026-04-27.md` 已把 shadow case factories 按 family 拆入 `src/engine_v2/adapters/shadow_cases/`，`shadow_case_registry.py` 保留薄 registry / compatibility entrypoint，case id 与 gate manifest 不变。
6. **已完成本轮清债**：`ENGINE_V2_EXECUTION_CONTROL_ORDER_SPLIT_PLAN_2026-04-28.md` 已把 pending-GTC cancel / replace / modify control-order helper 拆入 `src/engine_v2/execution/order_control.py`，`LongOnlyNextOpenExecutionPolicy` / `LongShortNextOpenExecutionPolicy` 行为不变。
7. **已完成本轮清债**：`ENGINE_V2_EXECUTION_ORDERBOOK_LIQUIDITY_SPLIT_PLAN_2026-04-28.md` 已把 orderbook depth、side-specific price / volume column、liquidity pool 与 depth pricing helper 拆入 `src/engine_v2/execution/orderbook_liquidity.py`，long-only / long-short 行为不变。
8. **已完成本轮清债**：`ENGINE_V2_EXECUTION_CASH_MARGIN_CLOSEOUT_SPLIT_PLAN_2026-04-28.md` 已把 long-only cash settlement、maintenance check、forced maintenance closeout 与 closeout rejection helper 拆入 `src/engine_v2/execution/cash_margin_closeout.py`，long-only / long-short 行为不变。
9. **已完成本轮清债**：`ENGINE_V2_EXECUTION_LONG_SHORT_BORROW_LOCATE_SPLIT_PLAN_2026-04-28.md` 已把 long-short fill state、locate recall closeout、borrow capacity 与 borrow fee helper 拆入 `src/engine_v2/execution/long_short_borrow_locate.py`，long-short 行为不变。
10. **随后处理**：继续拆 long-short maintenance closeout 边界；同时为 docs 建立 archive / active 状态约定，避免每轮都追加到同一个长文档。
11. **再推进孵化**：已先冻结 production IO 与 calendar / corporate action implementation execution approval contract；下一步只能围绕 broker rule profile implementation execution approval 或 rollout observability implementation execution approval 继续拆 contract，或暂停孵化回到结构债收口；default entrypoint cutover 继续延后。

---

## 7. 继续推进前的恢复条件

继续推进 feature / rollout 孵化前，至少满足：

- 当前状态入口只有 `README.md`、`docs/README.md` 与本快照三处，不再依赖长计划文档推断 gate。
- 本地运行产物默认被忽略，临时目录可以安全清理。
- `adapters/cli.py` 已清薄为 argparse / stdout / exit-code surface；`shadow_runner.py` 已聚焦 orchestration / artifact / manifest，剩余 registry 大文件有明确后续拆分计划。
- `tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract` 继续通过，确认 gate contract 没有漂移。
