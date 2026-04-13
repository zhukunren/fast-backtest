# Engine V3 Benchmarks

本目录保留 V3 的 benchmark 规范、manifest 与结果产物入口。

当前状态：
- Phase 0a 已把 workload / dataset manifest 骨架落地
- 真实主战场 workload 已完成初版 manifest 化
- W1 / W3 已完成首批正式 baseline 采样，结果见 `projects/engine_v3/benchmarks/reports/environment_2026-04-11.json` 与 `projects/engine_v3/benchmarks/reports/v1_baseline_2026-04-11.json`
- `offline_smoke` 已明确降级为负控，不再代表 V3 主战场

预期后续内容：

```text
projects/engine_v3/benchmarks/
  specs/
    workloads.json
    datasets.json
    rules/
      gate_rules.example.json
      promotion_rules.example.json
  reports/
    README.md
    environment_<date>.json
    v1_baseline_<date>.json
    v3_run_<date>.json
```

当前说明：

- `projects/engine_v3/benchmarks/specs/workloads.json` 是 Phase 0 的 workload 单点清单
- `projects/engine_v3/benchmarks/specs/datasets.json` 是 Phase 0 的 dataset 单点清单
- `projects/engine_v3/benchmarks/specs/rules/` 存放当前 gate / promotion CLI 的最小 JSON rules 示例模板
- `projects/engine_v3/benchmarks/reports/README.md` 说明后续报告命名与边界
- `projects/engine_v3/benchmarks/reports/environment_2026-04-11.json` 是当前冻结的环境口径
- `projects/engine_v3/benchmarks/reports/v1_baseline_2026-04-11.json` 是当前冻结的首批 V1 baseline
- 市场主数据当前仍以 `logical_snapshot_pending_export` 为入口；当本地 `manifest.json` 就位后，V3 已能读取其最小 summary、生成 slice plan，并解析单文件 loader target，但还不能直接做正式列式扫描
