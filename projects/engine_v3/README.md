# Engine V3 Standalone Project

`projects/engine_v3/` is the planned standalone V3 research-engine track.

Status:
- Scaffold plus early Phase 4 data-plane entry prototype: fixture runtime, ranking kernel, batch runner, artifact writer, local run record, manifest-backed local benchmark entry, multi-workload local benchmark batch, batch compare, manifest-driven workload selector, local leaderboard aggregation, batch-scoped baseline gate, promotion candidates export, validation payload export, placeholder bridge, gate/promotion rules-file support, materialized snapshot manifest summary inspection, materialized slice planning, thin columnar loader skeleton targets, and local CLI
- Phase 0 starts with freezing a real benchmark suite before any kernel work
- V3 is intentionally independent from the current V1 mainline and the V2 execution-engine track
- Current formal decision: keep the prototype and pause unconditional expansion until a real snapshot, a real throughput bottleneck, or an explicit multi-round investment decision appears

V3 goal:
- Build a benchmark-first, high-throughput research engine for large-scale factor/strategy search
- Keep AI strategy generation under template/IR constraints instead of free-form engine code generation
- Route only shortlisted candidates into an execution-aware validator (`V2` first, `V1` only as temporary bridge where needed)

Planned layout:

```text
projects/engine_v3/
  pyproject.toml
  README.md
  docs/
  benchmarks/
  src/engine_v3/
  tests/
```

Current implemented surface:
- `projects/engine_v3/benchmarks/specs/` - frozen workload / dataset manifests
- `projects/engine_v3/benchmarks/specs/rules/` - gate / promotion CLI 的最小 JSON rules 示例模板
- `projects/engine_v3/benchmarks/reports/` - first environment and V1 baseline reports plus stable local run, local batch, and compare directories
- `projects/engine_v3/src/engine_v3/benchmarks/` - benchmark runner skeleton, local single-workload execution entry, local multi-workload batch orchestration, batch compare, manifest-driven workload selector, local leaderboard aggregation, batch-scoped baseline gate, promotion candidates export, and validation payload export
- `projects/engine_v3/src/engine_v3/api/` - minimal public contracts (`StrategyIR`, `ResearchRequest`, `ResearchResult`)
- `projects/engine_v3/src/engine_v3/template/` + `projects/engine_v3/src/engine_v3/compiler/` - minimal template-to-IR compiler placeholder
- `projects/engine_v3/src/engine_v3/data/` - dataset catalog plus dataset inspection/materialization planning, materialized snapshot manifest summary inspection, materialized slice planning, thin columnar loader skeleton targets, and tabular panel projection
- `projects/engine_v3/src/engine_v3/research/` - fixture-backed ranking kernel plus batch research/report/run-record orchestration, with request time window now enforced
- `projects/engine_v3/src/engine_v3/bridges/` - placeholder `ResearchRequest/ResearchResult -> V2 payload` bridge surface
- `projects/engine_v3/src/engine_v3/cli.py` - local CLI for workload dry-run, dataset inspection, template compile, fixture run, fixture batch run, benchmark workload selection, local benchmark run, local benchmark batch run, local benchmark compare, local benchmark leaderboard aggregation, batch-scoped local benchmark gate, promotion candidates export, validation payload export, batch artifact export, stable local run records, and gate/promotion rules-file overrides
- `projects/engine_v3/tests/` - contract, benchmark, CLI, and local integration tests

Current incubation milestone:
- Local prototype is now extended to the "manifest + contracts + fixture runtime + ranking kernel + fixture batch runner + artifact writer + local run record + local benchmark execution + local benchmark batch + local benchmark compare + manifest-driven workload selector + local leaderboard aggregation + batch-scoped baseline gate + promotion candidates export + validation payload export + placeholder bridge/CLI + materialized snapshot manifest summary inspection + materialized slice planning + thin columnar loader skeleton targets" stage
- The latest execution-round record is `projects/engine_v3/docs/ENGINE_V3_PHASE4_COLUMNAR_LOADER_SKELETON_PLAN_2026-04-13.md`
- The latest decision record is `projects/engine_v3/docs/ENGINE_V3_CONTINUE_DECISION_2026-04-13.md`
- Deferred work remains outside this round: real columnar data plane, array kernel, formal benchmark aggregation, real V2 adapter, and AI operator flow

Recommended reading order:
1. `projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
2. `projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`
3. `projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md`
4. `projects/engine_v3/docs/ENGINE_V3_CONTINUE_DECISION_2026-04-13.md`
5. `projects/engine_v3/docs/ENGINE_V3_PHASE4_COLUMNAR_LOADER_SKELETON_PLAN_2026-04-13.md`
6. `projects/engine_v3/docs/README.md`

Current implementation boundary:
- Do not couple V3 to the current `main.py` / V1 run chain
- Do not use V3 as a drop-in replacement before the benchmark suite, contract tests, and validation bridge are in place
- Do not let free-form AI-generated Python bypass the V3 template/IR compiler path
- Current benchmark execution / batch / compare surfaces remain `local` / `fixture` / `lightweight`; they are not proof that frozen W1/W2/W3/W4 are already runnable on the V3 data plane
- `validation_payload.json` 现在带有显式 `schema_version`，用于后续 placeholder handoff 的稳定演进
- `inspect-dataset` 现在能够在 materialized snapshot ready 时返回最小 manifest summary，但这仍不是正式列式读取
- `inspect-dataset` 现在也能在给定字段/时间窗时返回 `materialized_slice_plan`，但这仍只是 planning artifact，不执行真实列式切片
- `inspect-dataset --resolve-loader-target` 现在能返回单文件 columnar loader skeleton target，但它仍不会读取 parquet/arrow 内容
- Every V3 implementation round must follow `doc first -> implement -> update progress -> update indexes -> then next round`
