# Engine V3 Benchmarks

本目录保留 V3 的 benchmark 规范、manifest 与结果产物入口。

当前状态：
- Phase 0a 已把 workload / dataset manifest 骨架落地
- 真实主战场 workload 已完成初版 manifest 化
- W1 / W3 已完成首批正式 baseline 采样，结果见 `projects/engine_v3/benchmarks/reports/environment_2026-04-11.json` 与 `projects/engine_v3/benchmarks/reports/v1_baseline_2026-04-11.json`
- `offline_smoke` 已明确降级为负控，不再代表 V3 主战场
- 已新增 V3-owned 真实 A 股 CSV 小样本 snapshot：`benchmarks/data/ashare_signal_panel_sample_2024/signal_panel_sample.csv`
- 已新增该样本的 manifest-backed run spec：`benchmarks/specs/run_manifests/ashare_signal_panel_sample_run.json`
- 已新增 materialized snapshot manifest contract/preflight；后续 d2 导出必须先通过 `preflight-snapshot`
- 已新增 d2 主战场小样本 CSV snapshot：`benchmarks/data/d2_ashare_growth_pool_mysql_logical_20240101_20251231/`

预期后续内容：

```text
projects/engine_v3/benchmarks/
  specs/
    workloads.json
    datasets.json
    templates/
    run_manifests/
  data/
    ashare_signal_panel_sample_2024/
    d2_ashare_growth_pool_mysql_logical_20240101_20251231/
      manifest.json
      part-000.csv
    <dataset_id>/
      manifest.json
  reports/
    README.md
    environment_<date>.json
    v1_baseline_<date>.json
    v3_run_<date>.json
```

当前说明：

- `projects/engine_v3/benchmarks/specs/workloads.json` 是 Phase 0 的 workload 单点清单
- `projects/engine_v3/benchmarks/specs/datasets.json` 是 Phase 0 的 dataset 单点清单
- `projects/engine_v3/benchmarks/specs/run_manifests/ashare_signal_panel_sample_run.json` 是当前真实 CSV 小样本 runtime smoke 的可复现入口
- `projects/engine_v3/benchmarks/data/ashare_signal_panel_sample_2024/signal_panel_sample.csv` 来自历史 A 股 signal panel artifact，只用于证明 V3 manifest run 可跑非 fixture CSV
- `projects/engine_v3/benchmarks/data/d2_ashare_growth_pool_mysql_logical_20240101_20251231/manifest.json` 是 d2 主战场小样本 snapshot manifest，当前只用于数据 contract 验证
- `projects/engine_v3/benchmarks/data/<dataset_id>/manifest.json` 是后续 materialized snapshot 的 contract 入口，当前先由 preflight 校验，不代表已经有全量列式 runtime loader
- `projects/engine_v3/benchmarks/reports/README.md` 说明后续报告命名与边界
- `projects/engine_v3/benchmarks/reports/environment_2026-04-11.json` 是当前冻结的环境口径
- `projects/engine_v3/benchmarks/reports/v1_baseline_2026-04-11.json` 是当前冻结的首批 V1 baseline
- 市场主数据当前仍是 `logical_snapshot_pending_export`，后续轮次才允许补列式快照与 hash
- 小样本 snapshot 不能用于宣称 V3 性能优势或策略质量
