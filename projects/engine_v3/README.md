# Engine V3 Standalone Project

`projects/engine_v3/` is the planned standalone V3 research-engine track.

Status:
- Frozen incubation snapshot covering the snapshot manifest contract/preflight, fixture batch runtime, artifact writer, local run record layout, manifest-backed slice run, real A-share CSV sample snapshot, bridge payload, and local CLI
- Phase 0 starts with freezing a real benchmark suite before any kernel work
- V3 is intentionally independent from the current V1 mainline and the V2 execution-engine track
- Historical phase implementation notes live under `projects/engine_v3/docs/archive/` and are not current execution entrypoints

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
- `projects/engine_v3/benchmarks/data/` - V3-owned small sample snapshots, including a real A-share signal panel CSV sample and a d2 CSV contract sample
- `projects/engine_v3/benchmarks/reports/` - first environment and V1 baseline reports
- `projects/engine_v3/src/engine_v3/benchmarks/` - benchmark runner skeleton for manifest-backed planning / dry-run
- `projects/engine_v3/src/engine_v3/api/` - minimal public contracts (`StrategyIR`, `ResearchRequest`, `ResearchResult`)
- `projects/engine_v3/src/engine_v3/template/` + `projects/engine_v3/src/engine_v3/compiler/` - minimal template-to-IR compiler placeholder
- `projects/engine_v3/src/engine_v3/data/` - dataset catalog plus dataset inspection/materialization planning, snapshot manifest preflight, and tabular panel projection
- `projects/engine_v3/src/engine_v3/research/` - fixture-backed ranking kernel, batch reporting, manifest-backed run/preflight, local run record writer, and thin engine orchestration
- `projects/engine_v3/src/engine_v3/bridges/` - placeholder `ResearchRequest/ResearchResult -> V2 payload` bridge surface
- `projects/engine_v3/src/engine_v3/cli.py` - local CLI for workload dry-run, dataset inspection, template compile, fixture run, and fixture batch run records
- `projects/engine_v3/tests/` - minimal contract tests

Current incubation milestone:
- Initial standalone prototype is now closed at the "manifest + contracts + fixture runtime + placeholder bridge/CLI" stage
- The latest status checkpoint is `projects/engine_v3/docs/ENGINE_V3_INCUBATION_STATUS_2026-04-12.md`
- Historical Phase 0-4 round notes are archived under `projects/engine_v3/docs/archive/`
- Latest Phase 3 add-on: `run-fixture-batch --output-root <dir> [--run-id <id>]` writes `<output-root>/<run-id>/run_record.json` plus batch artifacts
- Latest manifest-backed entry: `preflight-fixture-batch-manifest` / `run-fixture-batch-manifest` fixes dataset/template/window/output in a JSON run spec
- Latest data add-on: `d8_ashare_signal_panel_sample_20240219_20240221` is a V3-owned real A-share CSV sample snapshot for runtime smoke, not performance proof
- Latest Phase 4 contract add-on: `preflight-snapshot --snapshot-manifest <path>` validates a materialized snapshot manifest plus CSV partitions before runtime adoption
- Latest d2 sample export: `export-d2-sample-snapshot` wrote a 20-symbol / 440-row d2 CSV sample under `benchmarks/data/d2_ashare_growth_pool_mysql_logical_20240101_20251231/`
- Deferred work remains outside this closed milestone: real MySQL export flow, parquet/arrow runtime loader, array kernel, real V2 adapter, and AI operator flow

Recommended reading order:
1. `projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
2. `projects/engine_v3/docs/ENGINE_V3_INCUBATION_STATUS_2026-04-12.md`
3. `projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`
4. `projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md`
5. `projects/engine_v3/docs/ENGINE_V3_STANDALONE_PROJECT_PLAN_2026-04-11.md`
6. `projects/engine_v3/docs/README.md`

Current implementation boundary:
- Do not couple V3 to the current `main.py` / V1 run chain
- Do not use V3 as a drop-in replacement before the benchmark suite, contract tests, and validation bridge are in place
- Do not let free-form AI-generated Python bypass the V3 template/IR compiler path
- Every V3 implementation round must follow `doc first -> implement -> update progress -> update indexes -> then next round`
