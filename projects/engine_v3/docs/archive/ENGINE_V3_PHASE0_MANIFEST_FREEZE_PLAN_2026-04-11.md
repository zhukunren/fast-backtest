# Engine V3 Phase 0 Manifest Freeze Plan (2026-04-11)

## 1. 文档定位

本文件是 V3 在 Phase 0 的第一轮实施文档。

本轮不实现 research kernel，不接入 `main.py`，也不伪造 benchmark 完成状态；只把
`ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md` 落成可追踪的 manifest 与目录骨架。

配套文档：
- 总规划：`projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
- 工作流规则：`projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`
- benchmark 规范：`projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md`
- 详细项目计划：`projects/engine_v3/docs/ENGINE_V3_STANDALONE_PROJECT_PLAN_2026-04-11.md`

## 2. 本轮目标

把 V3 Phase 0 从“只有规范文本”推进到“已有可执行冻结清单”的状态。

本轮交付物限定为：
- `projects/engine_v3/benchmarks/specs/workloads.json`
- `projects/engine_v3/benchmarks/specs/datasets.json`
- `projects/engine_v3/benchmarks/reports/README.md`
- 更新 `projects/engine_v3/docs/README.md`
- 更新根索引 `docs/README.md`
- 必要时补充 `projects/engine_v3/benchmarks/README.md`

## 3. 本轮边界

### 3.1 做什么

- 用仓库里已经存在的运行证据，给 W1 / W2 / W3 / W4 写出初版 workload manifest
- 明确哪些数据集已经存在、哪些只是“逻辑数据集”且仍待导出
- 把 `offline_smoke` 明确标记为反例/负控，而不是 V3 主战场
- 给下一轮 baseline 采样准备目录和命名规范

### 3.2 不做什么

- 不提前实现 V3 contract / data plane / kernel
- 不伪造 `environment_<date>.json` 或 `v1_baseline_<date>.json`
- 不把 MySQL 逻辑数据集假装成已经完成列式快照导出
- 不在本轮讨论替换 V1 或接 V2 bridge

## 4. 证据来源

本轮 manifest 只允许引用仓库中已经存在的证据。

优先使用以下资产：
- `output/tools/perf_smoke/perf_smoke_20260411_210646.json`
- `output/tools/oss_perf_compare/oss_perf_compare_subprocess_20260411_212030.json`
- `output/tools/multi_strategy_custom_scan/run_meta/20260316_171939_203407_32724.json`
- `output/tools/multi_strategy_qualified_scan/run_meta/20260316_162630_476783_49588.json`
- `output/tools/multi_strategy_qualified_scan/run_meta/20260316_162937_250717_49588.json`
- `output/tools/strategy_validation/20260409_110157_890211_40824_openclaw_batch_fast_exit/validation_report.json`
- `output/tools/strategy_validation/20260409_110159_976963_40824_openclaw_batch_balanced/validation_report.json`
- `output/tools/strategy_validation/20260409_110202_927469_40824_openclaw_batch_slow_exit/validation_report.json`
- `tools/multi_strategy_backtest.py`
- `tools/validate_strategy.py`
- `tools/perf_smoke.py`
- `tools/profile_backtest.py`
- `tools/benchmark_ai_models.py`
- `tests_support/fixtures/offline_smoke/prices/300001.SZ.csv`

## 5. 本轮实施策略

### 5.1 Workload 冻结策略

本轮先冻结 workload 的“名称、用途、输入边界、建议命令、指标口径、证据来源”，
不声称 benchmark 已经闭环。

### 5.2 Dataset 冻结策略

本轮把 dataset 分成两类：
- `available_fixture`: 仓库里已有的固定文件，可直接引用
- `logical_snapshot_pending_export`: 逻辑边界已明确，但列式快照与 hash 仍待下一轮导出

### 5.3 完成口径

完成本轮后，仓库里必须满足：
- V3 benchmark 目录中已有 `specs/` 与 `reports/` 入口
- 至少 4 组 workload 被 manifest 化
- 至少 1 个负控数据集被明确排除为非主战场
- 至少 1 个真实主战场市场数据集被明确标为待导出逻辑快照

## 6. 本轮预计冻结的 workload

- W1: A-share daily TopN medium research
- W2: A-share daily TopN large search
- W3: timing / board constrained research
- W4: AI candidate batch screening

## 7. 风险与控制

### 风险 A：把旧输出误当成正式 benchmark

控制：
- manifest 必须标注 `status`
- 旧输出只能作为证据，不等于 benchmark closure

### 风险 B：workload 描述与当前代码入口脱节

控制：
- 每个 workload 至少写一个当前可关联的入口脚本
- 无法单命令复现的 workload 必须显式标为 `runner_pending`

### 风险 C：继续让 offline_smoke 代表主战场

控制：
- 在 datasets manifest 中把它冻结为 `negative_control_only`

## 8. 进度清单

- [x] 新增本轮 Phase 0 实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 更新 `docs/README.md`
- [x] 新增 `projects/engine_v3/benchmarks/specs/workloads.json`
- [x] 新增 `projects/engine_v3/benchmarks/specs/datasets.json`
- [x] 新增 `projects/engine_v3/benchmarks/reports/README.md`
- [x] 更新 `projects/engine_v3/benchmarks/README.md`
- [x] 运行最小文档/JSON 自检

## 9. 退出条件

满足以下条件后，本轮结束：
- manifest 文件已落地
- 文档索引已更新
- 进度已回写
- 至少完成一轮最小自检

## 10. 下一轮输入

下一轮才允许推进：
- baseline 采样脚本/命令固化
- `environment_<date>.json`
- `v1_baseline_<date>.json`
- V3 contract skeleton

## 11. 本轮结果

本轮已完成：
- 用真实仓库证据把 W1 / W2 / W3 / W4 写入 `workloads.json`
- 把主市场数据冻结为 `logical_snapshot_pending_export`，避免假装已经完成列式导出
- 把 `offline_smoke` 明确降级为 `negative_control_only`
- 建立 `reports/README.md`，为下一轮正式 baseline 采样预留命名与边界
- 完成最小自检：JSON 解析通过，`python -m pytest tests/test_documentation_contracts.py -q` 通过

本轮没有完成、并且明确留给下一轮的内容：
- 真实环境采样文件
- V1 benchmark baseline JSON
- 任何 V3 contract / data plane / kernel 代码
