# Engine V3 Docs

本目录存放 V3 独立子项目自己的总规划、流程规则、benchmark 规范与后续轮次实施文档。

当前阅读顺序：

1. `projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md` - V3 总体规划单点：目标、架构、Phase、当前边界
2. `projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md` - V3 硬性推进规则：每轮必须先文档、按文档实施、回写进度、更新索引后才能进入下一轮
3. `projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md` - Phase 0 benchmark 冻结规范：工作负载、数据快照、指标、验收口径
4. `projects/engine_v3/docs/ENGINE_V3_CONTINUE_DECISION_2026-04-13.md` - 当前决策文档：正式整理“V3 是否需要继续推进”的判断、暂停建议、继续触发条件与重启顺序
5. `projects/engine_v3/docs/ENGINE_V3_PHASE4_COLUMNAR_LOADER_SKELETON_PLAN_2026-04-13.md` - 最近完成轮次记录：基于 materialized snapshot manifest 中的单文件 artifact，补一个极薄的 columnar loader skeleton
6. `projects/engine_v3/docs/ENGINE_V3_PHASE4_MATERIALIZED_SLICE_PLAN_2026-04-13.md` - 更早轮次记录：基于 materialized snapshot manifest 构建最小 columnar slice plan，但仍不读取 parquet/arrow
7. `projects/engine_v3/docs/ENGINE_V3_PHASE4_MATERIALIZED_SNAPSHOT_MANIFEST_PLAN_2026-04-13.md` - 更早轮次记录：为 logical snapshot 增加 materialized snapshot manifest summary，迈出真实 data plane 的第一小步
8. `projects/engine_v3/docs/ENGINE_V3_PHASE3_LOCAL_VALIDATION_SCHEMA_AND_RULE_TEMPLATES_PLAN_2026-04-13.md` - 更早轮次记录：给 validation payload 增加 schema_version，并落地 gate/promotion 示例 rules 文件模板
9. `projects/engine_v3/docs/ENGINE_V3_PHASE3_LOCAL_VALIDATION_PAYLOAD_AND_RULES_PLAN_2026-04-13.md` - 更早轮次记录：补 promotion candidates 之后的 validation payload 导出与 gate/promotion JSON 规则文件支持
10. `projects/engine_v3/docs/ENGINE_V3_PHASE3_LOCAL_PROMOTION_CANDIDATES_PLAN_2026-04-13.md` - 更早轮次记录：补本地 gate 之后的 promotion candidates 导出
11. `projects/engine_v3/docs/ENGINE_V3_PHASE3_LOCAL_BENCHMARK_GATE_SCOPE_PLAN_2026-04-13.md` - 更早轮次记录：补本地 benchmark gate 的 batch 范围筛选
12. `projects/engine_v3/docs/ENGINE_V3_PHASE3_LOCAL_BENCHMARK_BASELINE_GATE_PLAN_2026-04-13.md` - 更早轮次记录：补本地 benchmark leaderboard 的 baseline gate skeleton
13. `projects/engine_v3/docs/ENGINE_V3_PHASE3_LOCAL_BENCHMARK_COMPARE_PLAN_2026-04-13.md` - 更早轮次记录：补本地 benchmark batch compare 与差异摘要
14. `projects/engine_v3/docs/ENGINE_V3_PHASE3_LOCAL_BENCHMARK_BATCH_PLAN_2026-04-13.md` - 更早轮次记录：补多-workload 本地 benchmark 批次执行与 batch 索引/摘要
15. `projects/engine_v3/docs/ENGINE_V3_PHASE3_LOCAL_BENCHMARK_EXECUTION_PLAN_2026-04-12.md` - 更早轮次记录：补 manifest-backed 本地 benchmark 执行入口，把 workload 定义接到 local batch runner
16. `projects/engine_v3/docs/ENGINE_V3_PHASE3_LOCAL_RUN_RECORD_PLAN_2026-04-12.md` - 更早轮次记录：补 local run record，把 batch 输出固定成稳定 run 目录布局
17. `projects/engine_v3/docs/ENGINE_V3_PHASE3_BATCH_ARTIFACT_REPORT_PLAN_2026-04-12.md` - 更早轮次记录：补 batch artifact writer，把批量研究结果落成稳定 JSON/Markdown 报告
18. `projects/engine_v3/docs/ENGINE_V3_PHASE3_BATCH_RESEARCH_RUNNER_PLAN_2026-04-12.md` - 更早轮次记录：补 fixture-backed batch research runner，把 V3 推进到最小批量候选筛选
19. `projects/engine_v3/docs/ENGINE_V3_PHASE3_RANKING_KERNEL_PLAN_2026-04-12.md` - 更早轮次记录：抽离最小 ranking kernel，并让 request 时间窗真正生效
20. `projects/engine_v3/docs/ENGINE_V3_PHASE3_DATASET_INSPECTION_AND_PANEL_PLAN_2026-04-12.md` - 更早轮次记录：补 dataset inspection/materialization plan 与最小 panel projection
21. `projects/engine_v3/docs/ENGINE_V3_INCUBATION_STATUS_2026-04-12.md` - 上一阶段收口文档：冻结 V3 初始孵化已完成能力、边界与 deferred 项
22. `projects/engine_v3/docs/ENGINE_V3_PHASE2_BRIDGE_AND_CLI_PLAN_2026-04-12.md` - 更早轮次记录：补 V2 bridge payload 与 V3 本地 CLI/runner
23. `projects/engine_v3/docs/ENGINE_V3_PHASE2_FIXTURE_RESEARCH_EXECUTION_PLAN_2026-04-12.md` - 更早轮次记录：在受控 CSV fixture 上跑通最小 `TemplateSpec -> StrategyIR -> ResearchResult`
24. `projects/engine_v3/docs/ENGINE_V3_PHASE1_COMPILER_PLACEHOLDER_PLAN_2026-04-12.md` - 更早轮次记录：把模板入口接成最小 `TemplateSpec -> StrategyIR` 编译链
25. `projects/engine_v3/docs/ENGINE_V3_PHASE1_BENCHMARK_RUNNER_SKELETON_PLAN_2026-04-12.md` - 更早轮次记录：把 workload manifest 接成最小 benchmark runner skeleton
26. `projects/engine_v3/docs/ENGINE_V3_PHASE1_DATASET_CATALOG_SKELETON_PLAN_2026-04-12.md` - 更早轮次记录：把 `datasets.json` 接成最小 typed dataset catalog
27. `projects/engine_v3/docs/ENGINE_V3_PHASE1_CONTRACTS_SKELETON_PLAN_2026-04-11.md` - 更早轮次记录：定义最小 `StrategyIR / ResearchRequest / ResearchResult` contract skeleton
28. `projects/engine_v3/docs/ENGINE_V3_PHASE0_BASELINE_SAMPLING_PLAN_2026-04-11.md` - 更早轮次记录：冻结首批正式环境信息与 W1/W3 的 V1 baseline
29. `projects/engine_v3/docs/ENGINE_V3_PHASE0_MANIFEST_FREEZE_PLAN_2026-04-11.md` - 更早轮次记录：把 benchmark 规范落成 manifest、目录骨架与负控说明
30. `projects/engine_v3/docs/ENGINE_V3_STANDALONE_PROJECT_PLAN_2026-04-11.md` - V3 详细项目计划与架构分层说明
31. `projects/engine_v3/README.md` - V3 子项目总览、边界与目录结构
当前生效文档：

- 总规划单点：`projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
- 流程规则单点：`projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`
- benchmark 规范单点：`projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md`
- 当前判断单点：`projects/engine_v3/docs/ENGINE_V3_CONTINUE_DECISION_2026-04-13.md`

说明：

- V3 当前不是主项目默认执行链，也不是 V2 的替代品。
- 当 V2 与 V3 并行推进时，隔离规则以 `docs/architecture/V2_V3_ISOLATION_POLICY_2026-04-12.md` 为准；正式 V3 主线应放在独立 worktree + `track/v3/...` 分支前缀下推进。
- V3 的第一优先级不是写内核，而是冻结真实主战场 benchmark，避免再次在缺乏目标负载的情况下空转优化。
- V3 研究引擎和 V2 执行引擎是分工关系：V3 负责高吞吐搜索，V2 负责执行真实性验证。
- 在 V3 中，AI 策略默认应生成模板/DSL/IR，而不是直接生成自由回测主逻辑。
- 从现在起，任何 V3 新一轮实施都必须先新增/更新轮次实施文档，并在结束后同步更新本索引，才允许进入下一轮。
- 当前正式判断是：V3 已完成原型孵化与 data-plane skeleton 搭建，现阶段更适合暂停无条件继续推进，等待真实 snapshot、真实性能瓶颈或明确投入决策再进入下一主线。
- V3 当前遵守额外约束：每轮结束后只提交 `projects/engine_v3/` 下的改动，不动其他条线。
