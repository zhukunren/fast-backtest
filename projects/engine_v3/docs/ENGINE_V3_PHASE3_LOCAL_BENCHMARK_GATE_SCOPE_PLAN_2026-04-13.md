# Engine V3 Phase 3 Local Benchmark Gate Scope Plan (2026-04-13)

## 1. 文档定位

本文件是 V3 在补完 local benchmark baseline gate skeleton 之后的下一轮实施文档。

当前 V3 已经具备：

- local benchmark batch 执行
- local benchmark compare
- workload selector
- local leaderboard aggregation
- baseline gate skeleton

但 gate 仍然默认一次评估整个 leaderboard，缺少最小 batch 范围控制：

- 无法只评估某几个指定 batch
- 无法快速只看最近 N 批结果
- 当 leaderboard 持续累积时，gate 会逐渐失去局部决策价值

因此，本轮只补一个最小 batch-scope gate，不进入历史数据库、复杂查询语言或多维看板。

## 2. 本轮目标

本轮只做以下最小交付：

1. 为 baseline gate 增加 batch 范围筛选能力
2. 支持显式 `batch_id` 列表筛选
3. 支持 `latest_batches` 最近 N 批筛选
4. CLI 暴露对应参数
5. 保持低复杂度：只消费现有 leaderboard artifact，不回调执行链

## 3. 本轮边界

### 3.1 做什么

- 读取 `benchmark_leaderboard.json`
- 基于其中 `batch_summaries` / `leaderboard` 做 batch 范围收缩
- 支持 `--batch-id` 多次传入
- 支持 `--latest-batches N`
- 输出实际生效的 `selected_batch_ids`
- 若筛选后无条目，给出显式错误

### 3.2 不做什么

- 不做复杂布尔筛选表达式
- 不做日期范围 / 指标范围混合查询
- 不做 batch tag / label 系统
- 不做自动 baseline promotion
- 不做服务化 leaderboard / gate API

## 4. 设计原则

- `artifact first`：只读 leaderboard artifact
- `scope stays tiny`：只支持两种 batch 选择方式，避免提前做 mini query engine
- `explicit over implicit`：显式 `batch_id` 与 `latest_batches` 混用时报错
- `stable latest selection`：最近批次按 `generated_at_utc desc -> batch_id` 稳定选择

## 5. 计划交付物

代码：

- 更新 `projects/engine_v3/src/engine_v3/benchmarks/gate.py`
- 更新 `projects/engine_v3/src/engine_v3/cli.py`

测试：

- 更新 `projects/engine_v3/tests/test_benchmark_gate.py`
- 更新 `projects/engine_v3/tests/test_cli.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 更新 `projects/engine_v3/README.md`
- 回写本轮结果到本文档

## 6. 最小输出形态

CLI 目标形态：

```bash
python -m engine_v3.cli gate-benchmark-leaderboard   --leaderboard output/engine_v3/leaderboard   --batch-id benchmark_batch_a   --batch-id benchmark_batch_b
```

或：

```bash
python -m engine_v3.cli gate-benchmark-leaderboard   --leaderboard output/engine_v3/leaderboard   --latest-batches 2
```

JSON 需要至少补充：

- `selected_batch_ids`
- `total_count`
- `passed_count`
- `failed_count`
- `no_baseline_match_count`

## 7. 风险与控制

### 风险 A：演化成复杂筛选语言

控制：
- 只保留 `batch_id` 与 `latest_batches` 两种方式
- 混用时报错，不做组合语义

### 风险 B：最近批次定义不稳定

控制：
- 优先按 `generated_at_utc` 排序
- 用 `batch_id` 做稳定 tie-break

### 风险 C：筛选结果为空时静默通过

控制：
- 若没有 batch 命中或没有 workload 条目，直接报错

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 更新 `src/engine_v3/benchmarks/gate.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 更新 `tests/test_benchmark_gate.py`
- [x] 更新 `tests/test_cli.py`
- [x] 更新 `projects/engine_v3/README.md`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 仅提交 V3 目录改动（提交前完成本项验收）

## 9. 预期验收条件

满足以下条件后，本轮结束：

- gate 可只评估指定 batch_id 或最近 N 批
- 混用 `batch_id` / `latest_batches` 时会显式报错
- 空命中时会显式报错
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动


## 10. 实施结果

### 10.1 已交付能力

- baseline gate 现在支持两种最小 batch 范围筛选：显式 `batch_id` 列表与 `latest_batches` 最近 N 批
- gate 输出新增 `selected_batch_ids`，可清楚看到本次评估实际作用到哪些 batch
- 显式 `batch_id` 与 `latest_batches` 混用时会直接报错，避免语义歧义
- 若 batch 过滤后没有命中任何 leaderboard 条目，会直接报错，避免静默产出空 gate
- CLI `gate-benchmark-leaderboard` 已暴露 `--batch-id` / `--latest-batches` 参数

### 10.2 测试与验证

- 定向验证：`python -m pytest projects/engine_v3/tests/test_benchmark_gate.py projects/engine_v3/tests/test_cli.py -q` -> `24 passed`
- 全量验证：`python -m pytest projects/engine_v3/tests -q` -> `68 passed`

### 10.3 复杂度控制结果

- 本轮没有引入查询语言、历史 gate 仓库、数据库或 dashboard
- batch 范围控制仍然只依赖 leaderboard artifact，不反向接入执行链
- 作用域控制保持在最小集合：只支持 `batch_id` 和 `latest_batches` 两类选择方式
