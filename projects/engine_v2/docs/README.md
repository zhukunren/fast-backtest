# Engine V2 Docs

本目录存放 V2 独立子项目自己的规划文档与差异归因文档。

使用顺序建议：

1. `projects/engine_v2/README.md` - V2 子项目总览、当前能力与快速检查命令
2. `projects/engine_v2/docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` - V2 后续主线必须遵守的推进规则：先文档、按文档实施、回写进度、完成后提交
3. `projects/engine_v2/docs/ENGINE_V2_ORDER_INTERACTION_QUEUE_PLAN_2026-04-07.md` - 当前已完成主线记录：replacement lineage 的 active-leaf-only cancel/replace/modify 语义、stale target ignore 与新增 baseline
4. `projects/engine_v2/docs/ENGINE_V2_PRIORITY_PROVENANCE_PLAN_2026-04-08.md` - 当前已完成主线记录：replacement lineage 的 priority provenance、replace 重置 leaf priority、modify 保持 leaf priority
5. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md` - 当前后续推进顺序单点：Phase 0/1/2/3 已完成，`Phase 4` 继续 deferred，只有在 shadow diff 提供明确证据时才重开
6. `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_ACTION_MATRIX_CLOSURE_PLAN_2026-04-10.md` - 最新完成的 supporting mainline：把 fixed shadow 的 terminal pure `missing / unsupported` target-kind × action coverage 补成闭环，冻结剩余的 `missing_target` on `modify` 与 `unsupported_target` on `replace`
7. `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_ACTION_MATRIX_PLAN_2026-04-10.md` - 上一轮完成的 supporting mainline：补 fixed shadow 的 terminal pure target-kind action-matrix coverage，冻结 `missing_target` on `replace` 与 `unsupported_target` on `modify`
8. `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_MULTIBRANCH_PLAN_2026-04-10.md` - 再上一轮完成的 supporting mainline：补 fixed shadow 的 terminal multi-branch crossover coverage，冻结三段式 `unsupported > future > incompatible` 与 modify-action `future > incompatible`
9. `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_CROSSOVER_PLAN_2026-04-10.md` - 更早一轮完成的 supporting mainline：补 fixed shadow 的 terminal target-resolution crossover coverage，冻结 `unsupported > future` 与 `future > incompatible` 两段 precedence
10. `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_KIND_PLAN_2026-04-10.md` - 更早一轮完成的 supporting mainline：补 fixed shadow 的 terminal `missing / unsupported` target kind coverage，让 terminal target-kind evidence 更接近闭环
8. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LINEAGE_RUNTIME_PLAN_2026-04-09.md` - 已完成的 supporting mainline：补 fixed shadow 的 stale ancestor modify ignored parity 与 multi-replace lineage chain parity 两个 lineage-runtime blind spot
9. `projects/engine_v2/docs/ENGINE_V2_SHADOW_STALE_LINEAGE_PLAN_2026-04-09.md` - 已完成的 supporting mainline：补 fixed shadow 的 stale ancestor cancel ignored parity 与 competing stale replacement ignored parity 两个 stale-lineage blind spot
10. `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_RUNTIME_PLAN_2026-04-09.md` - 已完成的 supporting mainline：修正 repo-local fixed-order V1 bridge 的 same-day control timing，并补 fixed shadow 的 `replace -> cancel(new leaf)` / multi-revision `modify -> cancel` 两个 control-runtime blind spot
11. `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXECUTION_GUARDRAILS_PLAN_2026-04-09.md` - 已完成的 supporting mainline：补 fixed shadow 的 shared bar liquidity queue parity 与 sell-side position-limit partial-fill parity 两个 execution guardrail blind spot
12. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md` - 当前阶段判断单点：总结 46-case fixed shadow 已覆盖什么、仍缺什么，以及为什么当前仍不能替换 V1
12. `projects/engine_v2/docs/ENGINE_V2_SHADOW_SELL_BID_DEPTH_CASE_PLAN_2026-04-08.md` - 已完成的 supporting mainline：扩 fixed shadow 到 sell-side bid-depth VWAP divergence case，并同步落盘 replace-gate assessment
13. `projects/engine_v2/docs/ENGINE_V2_SHADOW_SELL_LIQUIDITY_CASE_PLAN_2026-04-08.md` - 已完成的 supporting mainline：扩 fixed shadow 到 sell-side open-only `partial_fill_volume_cap` 与 `no_volume` divergence case
14. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REJECTION_LIQUIDITY_CASE_PLAN_2026-04-08.md` - 已完成的 supporting mainline：扩 fixed shadow 到 open-only `partial_fill_volume_cap` 与 zero-volume `no_volume` divergence case
15. `projects/engine_v2/docs/ENGINE_V2_SHADOW_V1_BRIDGE_PLAN_2026-04-08.md` - 已完成的 supporting mainline：把 repo-local V1 bridge 提升为最小结构化 `orders/fills/rejections/ledger` 合同
16. `projects/engine_v2/docs/ENGINE_V2_SHADOW_SUITE_STATUS_PLAN_2026-04-08.md` - 已完成的 supporting mainline：冻结 shadow suite 的 case/comparison status 合同，并汇总 divergence / bridge-gap reason codes
17. `projects/engine_v2/docs/ENGINE_V2_SHADOW_COVERAGE_MANIFEST_PLAN_2026-04-08.md` - 已完成的 supporting mainline：冻结 fixed shadow 的 coverage contract，并新增 root-level suite manifest
18. `projects/engine_v2/docs/ENGINE_V2_SHADOW_BRIDGE_GAP_PLAN_2026-04-08.md` - 已完成的 supporting mainline：冻结 unsupported section 的 V1 bridge gap 合同，并把 fixed shadow coverage 扩到 6 个 case
19. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REASON_EVIDENCE_PLAN_2026-04-08.md` - 已完成的 supporting mainline：冻结 intentional-divergence shadow cases 的 reason/evidence 合同
20. `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASE_EXPANSION_PLAN_2026-04-08.md` - 已完成的 supporting mainline：扩 fixed shadow cases，补 orderbook-driven intentional-divergence 证据
21. `projects/engine_v2/docs/ENGINE_V2_DIFF_DRIVEN_PAYLOAD_PLAN_2026-04-08.md` - 已完成的 Phase 3 实施文档：按 CLI shadow 诊断需要补最小 replay / broker_report / orderbook payload
22. `projects/engine_v2/docs/ENGINE_V2_CLI_SHADOW_PLAN_2026-04-08.md` - 已完成的 Phase 2 实施文档：repo-local CLI-only `v2_shadow` 最小接入
23. `projects/engine_v2/docs/ENGINE_V2_CONTROL_ORDER_CORRECTNESS_PLAN_2026-04-08.md` - 已完成的 Phase 0 实施文档：invalid / incompatible control target rejection，同时保留 stale-lineage ignore
24. `projects/engine_v2/docs/ENGINE_V2_RESIDUAL_QUANTITY_POLICY_PLAN_2026-04-08.md` - 已完成的 Phase 1 实施文档：把 replace / modify quantity 统一到 lineage-total residual 口径
25. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md` - 当前 V2 独立项目实施计划与进度更新单点
26. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md` - V1/V2 baseline cases 与差异归因
27. `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md` - 面向破坏性替换的目标终局方案（不是当前生效计划）
28. `projects/engine_v2/docs/PLUGGABLE_ENGINE_REFACTOR_PLAN_2026-04-05.md` - 更早的“插件化引擎”替代草案，保留供比较，不是当前推荐路线
29. `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_BLINDSPOTS_PLAN_2026-04-09.md` - 已完成的 supporting mainline：补 fixed shadow 的 multi-order cash-chain partial-fill parity 与 multi-symbol rank-competition parity 两个 portfolio blind spot
30. `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXECUTION_GUARDRAILS_PLAN_2026-04-09.md` - 已完成的 supporting mainline：补 fixed shadow 的 shared bar liquidity queue parity 与 sell-side position-limit partial-fill parity 两个 execution guardrail blind spot
31. `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_ORDER_PLAN_2026-04-09.md` - 已完成的 supporting mainline：补 fixed shadow 的 GTC resting-priority queue parity 与 replacement-leaf priority-reset parity 两个 control-order blind spot
32. `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_EVENT_PLAN_2026-04-09.md` - 已完成的 supporting mainline：补 fixed shadow 的 GTC cancel-acknowledged parity 与 GTC modify-in-place parity 两个 control-event blind spot
33. `projects/engine_v2/docs/ENGINE_V2_SHADOW_MIXED_LINEAGE_CANCEL_RUNTIME_PLAN_2026-04-09.md` - 最新完成的 supporting mainline：补 fixed shadow 的 same-day `modify -> replace -> cancel(new leaf)` parity 与 `replace -> modify(active leaf) -> cancel` residual parity 两个 mixed cancel-runtime blind spot
34. `projects/engine_v2/docs/ENGINE_V2_SHADOW_POST_CANCEL_TARGET_RESOLUTION_PLAN_2026-04-09.md` - 最新完成的 supporting mainline：补 fixed shadow 的 `replace -> cancel` 后 stale root inactive-target rejection parity，与 `replace -> modify -> cancel` 后 inactive leaf control rejection parity 两个 post-cancel target-resolution blind spot

说明：

- 主项目当前生效计划仍以 `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` 为准。
- 替换窗口正式实施准则仍在主项目文档：`docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md`。
- 本目录只收 V2 / future-engine 相关文档，避免继续占用主项目 `docs/architecture/` 主入口。
- V2 从 2026-04-07 起新增强制流程：任何新一轮主线修改都必须先写实施文档、依照文档推进、随进度回写，并在完成后提交保存；规则单点见 `projects/engine_v2/docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md`。
- 当前 baseline 已扩展到 53 个 case；最近五轮主线分别冻结了 replacement lineage active-leaf-only stale-target 语义、priority provenance / multi-leaf queue priority 语义、invalid / incompatible control-target rejection hardening、lineage-total residual quantity ownership，以及 repo-local CLI-only `v2_shadow` 入口。
- 当前推荐的后续顺序已单点记录到 `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`；其中 Phase 0/1/2/3 已完成，`Phase 4` 继续 deferred，只有在 shadow diff 提供明确 forced-closeout / house-rule 证据时才重开。
- 最新完成的实现主线是 `projects/engine_v2/docs/ENGINE_V2_DIFF_DRIVEN_PAYLOAD_PLAN_2026-04-08.md`，用于把 `execution_replay` / `broker_report` 与最小 orderbook payload 一起冻结进 `v2_result.json`。
- 最新完成的 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASE_EXPANSION_PLAN_2026-04-08.md`，已把 fixed shadow registry 扩到 4 个 case，并补齐 2 个 orderbook-driven intentional-divergence 证据。
- 最新完成的 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_REASON_EVIDENCE_PLAN_2026-04-08.md`，用于把 intentional-divergence 的理由与证据也冻结进 `shadow_diff.json`，并把 evidence failure 纳入 `unexpected_diff_count`。
- 最新完成的 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_BRIDGE_GAP_PLAN_2026-04-08.md`，用于把 unsupported section 冻结成显式 V1 bridge gap 合同，并把 fixed shadow coverage 继续扩到 6 个 case。
- 最新完成的 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_COVERAGE_MANIFEST_PLAN_2026-04-08.md`，用于把 fixed shadow coverage 冻结成 machine-readable case manifest / suite manifest，而不再只存在于 README 文本里。
- 最新完成的 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_SUITE_STATUS_PLAN_2026-04-08.md`，用于把 suite-level health/status 与 divergence / bridge-gap reason summary 也冻结进 `shadow_suite_manifest.json`。
- 最新完成的 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_V1_BRIDGE_PLAN_2026-04-08.md`，用于把 fixed shadow 的 V1 bridge 从 `metrics/trades/curve` 推进到最小结构化 `orders/fills/rejections/ledger`，把 shadow diff 提升到 broker-fact 级别的最小对照。
- 当前 fixed shadow suite 的 `unsupported_section_counts` / `bridge_gap_reason_counts` 已回落为空字典，说明 repo-local V1 structured bridge 已经补上了这批 case 最关键的结构化对照缺口。
- 最新完成的 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_REJECTION_LIQUIDITY_CASE_PLAN_2026-04-08.md`，用于把 fixed shadow 继续扩到 open-only `partial_fill_volume_cap` 与 zero-volume `no_volume` divergence case，并把 rejection/liquidity 证据也冻结进 suite。
- 当前 fixed shadow suite 已扩到 8 个 case，其中 intentional-divergence case 已覆盖 orderbook spread / depth、cash-limit partial fill、open-only volume-cap partial fill 与 zero-volume rejection。
- 最新完成的 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_SELL_LIQUIDITY_CASE_PLAN_2026-04-08.md`，用于把 fixed shadow 再扩到 sell-side open-only `partial_fill_volume_cap` 与 `no_volume` divergence case，补齐卖侧 liquidity / rejection 证据。
- 当前 fixed shadow suite 已扩到 10 个 case，其中 intentional-divergence case 已同时覆盖 buy/sell-side open-only liquidity / rejection 以及 orderbook spread / depth divergence。
- 最新完成的 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_SELL_BID_DEPTH_CASE_PLAN_2026-04-08.md`，用于把 fixed shadow 再扩到 sell-side bid-depth VWAP divergence case，并同步新增 replace-gate 阶段判断文档。
- 最新完成的 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXECUTION_GUARDRAILS_PLAN_2026-04-09.md`，用于补 fixed shadow 的 shared bar liquidity queue parity 与 sell-side position-limit partial-fill parity 两个 execution guardrail blind spot。
- 最新完成的 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_ACTION_MATRIX_CLOSURE_PLAN_2026-04-10.md`，用于把 terminal lineage 后 pure `missing_target / unsupported_target` 在 `cancel / replace / modify` 上的 action invariance 补成 fixed parity 闭环，让 target kind 不再只在局部 action 上闭环。
- 上一轮 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_ACTION_MATRIX_PLAN_2026-04-10.md`，用于继续把 terminal lineage 后 pure `missing_target / unsupported_target` 的 action invariance 先推进一半，让 target kind 不再只在 `cancel` action 上闭环。
- 再上一轮 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_MULTIBRANCH_PLAN_2026-04-10.md`，用于继续把 terminal lineage 后三段式 `unsupported > future > incompatible` 与 modify-action `future > incompatible` 也补成 fixed parity evidence，让 target-resolution 不再只在两两 precedence 上闭环。
- 更早一轮 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_CROSSOVER_PLAN_2026-04-10.md`，用于继续把 terminal lineage 后 `unsupported > future` 与 `future > incompatible` 两段 precedence crossover 也补成 fixed parity evidence，让 target-resolution 不再只在单点分类上闭环。
- 更早一轮 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_KIND_PLAN_2026-04-10.md`，用于继续把 terminal lineage 后 `missing_target / unsupported_target` 也补成 fixed parity evidence，让 target kind coverage 更接近闭环。
- 更早一轮 supporting mainline 是 `projects/engine_v2/docs/ENGINE_V2_SHADOW_POST_CANCEL_TARGET_RESOLUTION_PLAN_2026-04-09.md`，用于把 `replace -> cancel` 后 stale root inactive-target rejection，与 `replace -> modify -> cancel` 后 inactive leaf control rejection 冻结成 fixed parity evidence，并补齐 fixed shadow 的 post-cancel target-resolution blind spot。
- 当前 fixed shadow suite 已扩到 46 个 case，其中 parity coverage 已包含 multi-symbol same-day proceeds、same-day multi-order cash-chain partial fill、multi-symbol rank competition、shared bar liquidity queue、sell-side position-limit partial fill、GTC resting-priority queue、GTC replacement-leaf priority-reset、GTC cancel-acknowledged、GTC modify-in-place、GTC modify-then-replace-same-day、GTC modify-replace-cancel-same-day、GTC replace-modify-residual、GTC replace-modify-cancel-residual、GTC replace-cancel-stale-root-rejected、GTC replace-cancel-stale-root-replace-rejected、GTC replace-cancel-incompatible-stale-root-replace-rejected、GTC post-cancel-future-target-cancel-rejected、GTC post-cancel-future-unsupported-target-cancel-rejected、GTC post-cancel-future-incompatible-target-replace-rejected、GTC post-cancel-future-incompatible-target-modify-rejected、GTC post-cancel-future-unsupported-incompatible-target-replace-rejected、GTC post-cancel-missing-target-cancel-rejected、GTC post-cancel-missing-target-modify-rejected、GTC post-cancel-missing-target-replace-rejected、GTC post-cancel-unsupported-target-cancel-rejected、GTC post-cancel-unsupported-target-modify-rejected、GTC post-cancel-unsupported-target-replace-rejected、GTC replace-modify-cancel-inactive-leaf-rejected、GTC replace-modify-cancel-inactive-leaf-replace-rejected、GTC replace-then-cancel-new-leaf、GTC multi-modify-then-cancel、GTC stale-cancel-ignored、GTC stale-competing-replace-ignored、GTC stale-modify-ignored 与 GTC multi-replace-chain 35 类最小 blind-spot slice，而 intentional-divergence coverage 已同时覆盖 buy/sell-side open-only liquidity / rejection 与 buy/sell-side depth-driven orderbook divergence。
