# Engine V3 Benchmark Reports

This directory stores benchmark outputs produced from the manifests under
`projects/engine_v3/benchmarks/specs/`.

Current status:
- phase 0a seeded the workload and dataset manifests
- phase 0 baseline now includes:
  - `environment_2026-04-11.json`
  - `v1_baseline_2026-04-11.json`
- raw sampling artifacts live under `projects/engine_v3/benchmarks/reports/raw/phase0_2026-04-11/`
- the current local benchmark prototype can also write stable single-run, batch, and compare directories under `projects/engine_v3/benchmarks/reports/`

Planned report files:
- `environment_<date>.json` - machine, Python, CPU, RAM, OS, and dependency versions
- `v1_baseline_<date>.json` - first frozen V1 baseline sampled against the phase-0 workloads
- `v3_run_<date>.json` - future V3 benchmark result once a runner exists
- `local_runs/<run-id>/` - current local single-run layout: `run_record.json`, `batch_report.json`, `top_results.json`, `summary.md`
- `local_batches/<batch-id>/` - current local benchmark batch layout: `batch_index.json`, `summary.md`, `runs/<workload-id>/...`
- `local_compares/<compare-id>/` or custom compare output dir - current local compare layout: `benchmark_compare.json`, `summary.md`

Rules:
- Do not drop ad hoc benchmark JSON files here without a manifest-backed workload id
- Keep raw evidence in the existing repo output folders; only frozen benchmark reports belong here
- For manifest-backed formal benchmark runs, raw sampling artifacts may live under `reports/raw/<batch-id>/`
- For the current local prototype, stable local directories may live under `reports/local_runs/<run-id>/`, `reports/local_batches/<batch-id>/`, and compare output directories
- The first report batch should cover at least W1 and one larger real workload before any V3 kernel work starts
