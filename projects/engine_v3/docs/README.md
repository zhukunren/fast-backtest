# Engine V3 Docs

本目录存放 V3 独立子项目自己的总规划、流程规则、benchmark 规范与冻结状态说明。

当前状态：冻结孵化快照。V3 不是主项目默认执行链，也不是 V2 的替代品；当前保留的是 "manifest + contracts + fixture runtime + placeholder bridge/CLI" 阶段结果。历史 Phase 0-4 轮次记录已经移入 `projects/engine_v3/docs/archive/`，不再作为当前入口平铺。

## 当前入口

1. `projects/engine_v3/README.md` - V3 子项目总览、边界与目录结构
2. `projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md` - V3 总体规划单点：目标、架构、Phase、当前边界
3. `projects/engine_v3/docs/ENGINE_V3_INCUBATION_STATUS_2026-04-12.md` - 冻结孵化快照：已完成能力、边界与 deferred 项
4. `projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md` - V3 推进规则：每轮必须先文档、按文档实施、回写进度、更新索引后才能进入下一轮
5. `projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md` - Phase 0 benchmark 冻结规范：工作负载、数据快照、指标、验收口径
6. `projects/engine_v3/docs/ENGINE_V3_STANDALONE_PROJECT_PLAN_2026-04-11.md` - V3 详细项目计划与架构分层说明
7. `projects/engine_v3/docs/archive/README.md` - 历史 Phase 0-4 轮次记录索引

## 边界

- V3 当前不是主项目默认执行链，也不是 V2 的替代品。
- 当 V2 与 V3 并行推进时，隔离规则以 `docs/architecture/V2_V3_ISOLATION_POLICY_2026-04-12.md` 为准；正式 V3 主线应放在独立 worktree + `track/v3/...` 分支前缀下推进。
- V3 的第一优先级不是写内核，而是冻结真实主战场 benchmark，避免再次在缺乏目标负载的情况下空转优化。
- V3 研究引擎和 V2 执行引擎是分工关系：V3 负责高吞吐搜索，V2 负责执行真实性验证。
- 在 V3 中，AI 策略默认应生成模板/DSL/IR，而不是直接生成自由回测主逻辑。
- 当前轮次已固定 materialized snapshot manifest contract 与 `preflight-snapshot` 验收入口；这不是列式 runtime loader 完成标志。
- V3 恢复推进前，先更新当前入口和冻结状态，不直接在历史 Phase 轮次文档上继续叠加。
