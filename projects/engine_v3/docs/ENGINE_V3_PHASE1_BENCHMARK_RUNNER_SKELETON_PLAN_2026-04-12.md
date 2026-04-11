# Engine V3 Phase 1 Benchmark Runner Skeleton Plan (2026-04-12)

## 1. 文档定位

本文件是 V3 在 Phase 1 的第三轮实施文档。

上一轮已经完成 dataset catalog skeleton，本轮只推进 benchmark runner skeleton，且只修改
`projects/engine_v3/` 下的文件。

相关文档：
- 总规划：`projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
- 工作流规则：`projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`
- benchmark 规范：`projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md`
- Phase 1 dataset catalog 记录：`projects/engine_v3/docs/ENGINE_V3_PHASE1_DATASET_CATALOG_SKELETON_PLAN_2026-04-12.md`

## 2. 本轮目标

把已经冻结的 `workloads.json` 与 `datasets.json` 接成一个最小 benchmark runner skeleton，
让 V3 至少具备：
- 读取默认 workload manifest
- 解析 workload 到 dataset refs
- 形成一个可审计的 run plan / dry-run payload

本轮限定交付物：
- `projects/engine_v3/src/engine_v3/benchmarks/runner.py`
- `projects/engine_v3/src/engine_v3/benchmarks/__init__.py`
- `projects/engine_v3/tests/test_benchmark_runner.py`

## 3. 本轮边界

### 3.1 做什么

- 定义最小 workload entry 结构
- 定义 benchmark manifest / runner skeleton
- 让 runner 能结合 `DatasetCatalog` 解析 workload
- 提供 `plan_workload()` / `dry_run()` 最小接口
- 增加最小单元测试

### 3.2 不做什么

- 不实际执行 benchmark 命令
- 不调度 subprocess
- 不写结果文件
- 不采集耗时、内存
- 不接 data loader / compiler / kernel

## 4. 设计原则

- `plan first`：当前 runner 只负责形成计划，不负责执行
- `manifest first`：workload 仍以 `benchmarks/specs/workloads.json` 为唯一 source of truth
- `catalog reuse`：dataset 解析必须复用 `DatasetCatalog`
- `warning friendly`：对 pending-export dataset、manual-only runner 要显式暴露 warning

## 5. 计划中的最小接口

### 5.1 `BenchmarkWorkloadEntry`

最小字段：
- `workload_id`
- `name`
- `priority`
- `status`
- `runner_status`
- `dataset_refs`
- `repro_commands`
- `payload`

### 5.2 `BenchmarkRunPlan`

最小字段：
- `workload`
- `datasets`
- `warnings`

### 5.3 `BenchmarkRunnerSkeleton`

最小方法：
- `from_manifest_path(path, dataset_catalog=None)`
- `load_default(project_root=None)`
- `ids()`
- `get(workload_id)`
- `require(workload_id)`
- `plan_workload(workload_id)`
- `dry_run(workload_id)`

## 6. 校验要求

- manifest 顶层 `version` / `status` 非空
- 每个 workload 必须有 `id` / `name` / `status` / `runner_status`
- workload id 必须唯一
- `dataset_refs` / `repro_commands` 必须能转成字符串元组

## 7. warning 规则

以下情况至少给出 warning：
- dataset 的 status 是 `logical_snapshot_pending_export`
- workload 的 runner_status 不是 `available_now`
- workload 没有 `repro_commands`

## 8. 测试范围

本轮至少覆盖：
- 载入默认 workload manifest
- 对 W1 形成 run plan
- 对 W3 暴露 pending-export warning
- 对 W4 暴露 manual-loop / non-available-now warning
- duplicate workload id 报错

## 9. 风险与控制

### 风险 A：过早把 runner 做成真正执行器

控制：
- 本轮只做 plan / dry-run
- 不出现 subprocess / profile / report 写盘逻辑

### 风险 B：workload schema 再次复杂化

控制：
- 只抽运行计划必需字段
- 其余内容继续保存在 payload

## 10. 进度清单

- [x] 新增本轮 benchmark runner 文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/benchmarks/runner.py`
- [x] 新增 `src/engine_v3/benchmarks/__init__.py`
- [x] 新增 `tests/test_benchmark_runner.py`
- [x] 运行 V3 tests
- [x] 回写本轮进度
- [ ] 仅提交 V3 目录改动

## 11. 退出条件

满足以下条件后，本轮结束：
- 默认 benchmark manifest 可被 runner skeleton 读取
- 可形成至少 W1 / W3 / W4 的 dry-run 计划
- 最小测试通过
- 已单独提交 V3 目录改动

## 12. 下一轮输入

只有本轮关闭后，才允许进入：
- compiler placeholder
- benchmark execution adapter

## 13. 本轮结果

本轮已完成：
- 在 `projects/engine_v3/src/engine_v3/benchmarks/runner.py` 定义 `BenchmarkWorkloadEntry`、`BenchmarkRunPlan`、`BenchmarkRunnerSkeleton`
- 让 runner 直接消费 `projects/engine_v3/benchmarks/specs/workloads.json`
- 让 runner 复用 `DatasetCatalog` 解析 workload 对应的数据集
- 在 `projects/engine_v3/tests/test_benchmark_runner.py` 冻结默认 manifest 读取、W3 pending-export warning、W4 manual-only warning 与 duplicate-id 校验

本轮刻意没有做：
- 真实 benchmark 执行
- subprocess 调度
- 结果文件写盘
- profiler / timing 采样

本轮验证：
- `python -m pytest projects/engine_v3/tests -q`
- 手工 dry-run 自检：`BenchmarkRunnerSkeleton.load_default(...).dry_run('w4_ai_candidate_batch_screening')`

结果：
- V3 tests: 12 passed
