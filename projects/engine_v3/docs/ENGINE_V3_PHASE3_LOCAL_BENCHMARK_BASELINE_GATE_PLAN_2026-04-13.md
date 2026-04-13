# Engine V3 Phase 3 Local Benchmark Baseline Gate Plan (2026-04-13)

## 1. 文档定位

本文件是 V3 在补完 local benchmark leaderboard 之后的下一轮实施文档。

当前 V3 已经具备：

- local benchmark batch 执行
- batch compare / diff summary
- workload selector
- 多 batch 聚合摘要与 leaderboard

但 leaderboard 仍然停留在“可读结果”层，还缺少一个更接近决策面的最小 gate：

- 无法把 leaderboard 结果和冻结 baseline 做结构化对照
- 无法用统一阈值快速判断哪些 workload 结果值得继续推进
- 后续要做 benchmark gate / candidate promotion 时，缺少稳定的前置 artifact 形态

因此，本轮只补一个只读、artifact-first 的 baseline gate skeleton，不进入自动 promotion、历史趋势或服务化决策系统。

## 2. 本轮目标

本轮只做以下最小交付：

1. 新增 local benchmark baseline gate 模块
2. 读取已有 `benchmark_leaderboard.json` 与可选 baseline report
3. 输出 workload 级 gate verdict 与整体验收摘要
4. 为 CLI 新增 baseline gate 入口
5. 保持低复杂度：只做静态评估，不回调执行链

## 3. 本轮边界

### 3.1 做什么

- 读取 `benchmark_leaderboard.json` 或其所在目录
- 支持读取 `v1_baseline_<date>.json` 一类 baseline report
- 支持最小阈值规则：
  - `min_final_net_value`
  - `max_warning_count`
  - `max_failed_template_count`
  - `min_delta_vs_baseline`（有 baseline 匹配时生效）
- 输出 machine-readable JSON 与 human-readable markdown summary
- 提供 workload 级 pass / fail / no_baseline_match 结果

### 3.2 不做什么

- 不做自动 promotion / reject 流程
- 不做数据库或历史 gate 趋势
- 不做复杂策略质量评分器
- 不做 batch 自动 rerun
- 不做 V2 validation 接入

## 4. 设计原则

- `artifact first`：只消费现有 leaderboard / baseline artifact，不进入执行路径
- `rule set stays tiny`：规则只保留最小几项，避免提前做复杂评估框架
- `workload aligned`：以 `workload_id` 为主键对齐 baseline 与 V3 leaderboard
- `explicit unknown`：没有 baseline 匹配时不静默通过，明确标记 `no_baseline_match`

## 5. 计划交付物

代码：

- `projects/engine_v3/src/engine_v3/benchmarks/gate.py`
- 更新 `projects/engine_v3/src/engine_v3/benchmarks/__init__.py`
- 更新 `projects/engine_v3/src/engine_v3/cli.py`

测试：

- `projects/engine_v3/tests/test_benchmark_gate.py`
- 更新 `projects/engine_v3/tests/test_cli.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 更新 `projects/engine_v3/README.md`
- 更新 `projects/engine_v3/tests/README.md`
- 更新 `projects/engine_v3/benchmarks/reports/README.md`
- 回写本轮结果到本文档

## 6. 最小输出形态

CLI 目标形态：

```bash
python -m engine_v3.cli gate-benchmark-leaderboard   --leaderboard output/engine_v3/leaderboard   --baseline-report projects/engine_v3/benchmarks/reports/v1_baseline_2026-04-11.json   --output-dir output/engine_v3/gate   --min-final-net-value 1.0   --min-delta-vs-baseline 0.0   --max-warning-count 0   --max-failed-template-count 0
```

输出产物至少包含：

- `benchmark_gate.json`
- `summary.md`

其中 JSON 至少包含：

- gate 规则
- 总 workload 数
- pass / fail / no_baseline_match 计数
- workload 级 gate item 列表
- artifact 路径

## 7. 风险与控制

### 风险 A：把 gate 做成复杂决策引擎

控制：
- 本轮只保留 4 条简单规则
- 不做权重、打分、历史趋势、优先级系统

### 风险 B：baseline 对齐语义不清

控制：
- 只按 `workload_id` 做显式匹配
- 匹配不到时输出 `no_baseline_match`，不隐式忽略

### 风险 C：gate 与 leaderboard / baseline 强耦合

控制：
- gate 只读取稳定 JSON artifact
- 不反向依赖 runner、research kernel、execution bridge

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/benchmarks/gate.py`
- [x] 更新 `src/engine_v3/benchmarks/__init__.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 新增 `tests/test_benchmark_gate.py`
- [x] 更新 `tests/test_cli.py`
- [x] 更新 `projects/engine_v3/README.md`
- [x] 更新 `projects/engine_v3/tests/README.md`
- [x] 更新 `projects/engine_v3/benchmarks/reports/README.md`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 仅提交 V3 目录改动（提交前完成本项验收）

## 9. 预期验收条件

满足以下条件后，本轮结束：

- 可从 leaderboard artifact 生成稳定 gate verdict
- 可与 baseline artifact 做 workload 级对齐
- CLI 可直接输出 gate JSON / summary
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动


## 10. 实施结果

### 10.1 已交付能力

- 新增 `build_local_benchmark_gate(...)`，支持从 `benchmark_leaderboard.json` 或其目录生成最小 baseline gate verdict
- 支持最小 gate 规则：`min_final_net_value`、`max_warning_count`、`max_failed_template_count`、`min_delta_vs_baseline`
- baseline 对齐按 `workload_id` 进行，缺少匹配时显式标记 `no_baseline_match`，避免静默通过
- CLI 新增 `gate-benchmark-leaderboard`，可直接输出 `benchmark_gate.json` 与 `summary.md`
- reports 目录文档现在明确记录 local leaderboard / local gate 产物布局

### 10.2 测试与验证

- 定向验证：`python -m pytest projects/engine_v3/tests/test_benchmark_gate.py projects/engine_v3/tests/test_cli.py -q` -> `20 passed`
- 全量验证：`python -m pytest projects/engine_v3/tests -q` -> `64 passed`

### 10.3 复杂度控制结果

- 本轮未引入自动 promotion、历史 gate 趋势、数据库或复杂评分器
- gate 层只读取 leaderboard / baseline JSON artifact，不和 runner / execution / V2 bridge 形成反向耦合
- 规则集合保持为 4 项最小阈值，后续若要扩展应继续以独立 artifact-first 方式推进
