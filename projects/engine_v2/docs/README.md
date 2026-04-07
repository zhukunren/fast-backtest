# Engine V2 Docs

本目录存放 V2 独立子项目自己的规划文档与差异归因文档。

使用顺序建议：

1. `projects/engine_v2/README.md` - V2 子项目总览、当前能力与快速检查命令
2. `projects/engine_v2/docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` - V2 后续主线必须遵守的推进规则：先文档、按文档实施、回写进度、完成后提交
3. `projects/engine_v2/docs/ENGINE_V2_ORDER_INTERACTION_QUEUE_PLAN_2026-04-07.md` - 当前已完成主线记录：replacement lineage 的 active-leaf-only cancel/replace/modify 语义、stale target ignore 与新增 baseline
4. `projects/engine_v2/docs/ENGINE_V2_PRIORITY_PROVENANCE_PLAN_2026-04-08.md` - 当前已完成主线记录：replacement lineage 的 priority provenance、replace 重置 leaf priority、modify 保持 leaf priority
5. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md` - priority provenance 主线完成后的后续推进顺序：先补 control-order correctness，再做 residual，再进入 CLI `v2_shadow`
6. `projects/engine_v2/docs/ENGINE_V2_CONTROL_ORDER_CORRECTNESS_PLAN_2026-04-08.md` - 当前进行中的 Phase 0 实施文档：invalid / incompatible control target rejection，同时保留 stale-lineage ignore
7. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md` - 当前 V2 独立项目实施计划与进度更新单点
8. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md` - V1/V2 baseline cases 与差异归因
9. `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md` - 面向破坏性替换的目标终局方案（不是当前生效计划）
10. `projects/engine_v2/docs/PLUGGABLE_ENGINE_REFACTOR_PLAN_2026-04-05.md` - 更早的“插件化引擎”替代草案，保留供比较，不是当前推荐路线

说明：

- 主项目当前生效计划仍以 `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` 为准。
- 替换窗口正式实施准则仍在主项目文档：`docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md`。
- 本目录只收 V2 / future-engine 相关文档，避免继续占用主项目 `docs/architecture/` 主入口。
- V2 从 2026-04-07 起新增强制流程：任何新一轮主线修改都必须先写实施文档、依照文档推进、随进度回写，并在完成后提交保存；规则单点见 `projects/engine_v2/docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md`。
- 当前 baseline 已扩展到 51 个 case；最近三轮主线分别冻结了 replacement lineage active-leaf-only stale-target 语义、priority provenance / multi-leaf queue priority 语义，以及 invalid / incompatible control-target rejection hardening。
- 当前推荐的下一步顺序已单点记录到 `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`；其中“最小化接入”被明确收缩为 CLI-only `v2_shadow`，不等于主项目默认接入。
- 最近完成的实现主线是 `projects/engine_v2/docs/ENGINE_V2_CONTROL_ORDER_CORRECTNESS_PLAN_2026-04-08.md`，用于收口 invalid / incompatible control target rejection contract，同时保留 stale-lineage ignore。
