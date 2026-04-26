# Engine V3 Benchmark Reports

This directory stores benchmark outputs produced from the manifests under
`projects/engine_v3/benchmarks/specs/`.

Current status:
- phase 0a seeded the workload and dataset manifests
- phase 0 baseline now includes:
  - `environment_2026-04-11.json`
  - `v1_baseline_2026-04-11.json`
- raw sampling artifacts live under `projects/engine_v3/benchmarks/reports/raw/phase0_2026-04-11/`
- local fixture batch runs now have a stable run layout when the CLI is called with `--output-root <dir> [--run-id <id>]`

Planned report files:
- `environment_<date>.json` - machine, Python, CPU, RAM, OS, and dependency versions
- `v1_baseline_<date>.json` - first frozen V1 baseline sampled against the phase-0 workloads
- `v3_run_<date>.json` - future V3 benchmark result once a runner exists

Local run layout:

```text
<output-root>/
  <run-id>/
    run_record.json
    batch_report.json
    top_results.json
    summary.md
```

Rules:
- Do not drop ad hoc benchmark JSON files here without a manifest-backed workload id
- Keep raw evidence in the existing repo output folders; only frozen benchmark reports belong here
- For manifest-backed formal benchmark runs, raw sampling artifacts may live under `reports/raw/<batch-id>/`
- The first report batch should cover at least W1 and one larger real workload before any V3 kernel work starts
- CLI local run records are user-selected output artifacts; only copy them under `benchmarks/reports/` after promoting them to manifest-backed evidence
