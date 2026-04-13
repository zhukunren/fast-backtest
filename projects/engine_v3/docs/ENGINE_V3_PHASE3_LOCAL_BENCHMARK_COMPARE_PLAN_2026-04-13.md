# Engine V3 Phase 3 Local Benchmark Compare Plan (2026-04-13)

## 1. 文档定位

本文件是 V3 在补完多 workload 本地 benchmark batch 执行之后的下一轮实施文档。

上一轮已经让 V3 具备：

- 多 workload 本地 benchmark batch 执行
- `batch_index.json` / `summary.md`
- `run-benchmark-batch` CLI
- 单 workload 失败继续执行的批次留痕

但当前批次结果仍然只能“独立查看”，还缺少最小批次对比能力。

这意味着：

- 同一组 workload 的前后两批结果难以快速看出差异
- 还不能把批次运行真正用于“改动前后效果比较”
- 后续正式 benchmark aggregation 之前，缺少一个足够轻量的 diff 入口

因此，本轮只补最小 local benchmark batch compare / diff summary，不进入历史数据库、趋势面板或正式对照系统。

## 2. 本轮目标

本轮只做以下最小交付：

1. 能读取两个 local benchmark batch 的 `batch_index.json`
2. 生成按 workload 对齐的最小 diff 结果
3. 输出 machine-readable compare JSON 与 human-readable markdown summary
4. 为 CLI 新增 `compare-benchmark-batches`
5. 保持低复杂度：只做两批之间的静态比较，不做历史序列分析

## 3. 本轮边界

### 3.1 做什么

- 新增 local benchmark batch compare 模块
- 支持从 batch 目录或 `batch_index.json` 读取批次结果
- 按 workload_id 对齐比较 completed item
- 标记新增 / 删除 / 变化 / 不变 workload
- 生成稳定 compare artifact

### 3.2 不做什么

- 不做多批次时间序列历史库
- 不做交互式 dashboard
- 不做统计显著性检验
- 不做真实 benchmark 基线门禁
- 不做自动 promotion / reject 决策

## 4. 设计原则

- `diff from artifacts`：比较层直接消费 `batch_index.json`，不重新执行 workload
- `workload-aligned compare`：以 workload_id 为主键做对齐，不引入更复杂 join 规则
- `simple categories`：只区分 `added` / `removed` / `changed` / `unchanged`
- `artifact first`：先固定 compare JSON / markdown 产物，再考虑更复杂的 compare UI

## 5. 计划交付物

代码：

- `projects/engine_v3/src/engine_v3/benchmarks/compare.py`
- 更新 `projects/engine_v3/src/engine_v3/benchmarks/__init__.py`
- 更新 `projects/engine_v3/src/engine_v3/cli.py`

测试：

- `projects/engine_v3/tests/test_benchmark_compare.py`
- 更新 `projects/engine_v3/tests/test_cli.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 更新 `projects/engine_v3/README.md`
- 更新 `projects/engine_v3/benchmarks/reports/README.md`
- 更新 `projects/engine_v3/tests/README.md`
- 回写本轮结果到本文档

## 6. 最小 compare 产物

目标输出：

```text
<output-dir>/
  benchmark_compare.json
  summary.md
```

其中 compare JSON 至少包含：

- `base_batch_id`
- `target_batch_id`
- `added_workloads`
- `removed_workloads`
- `changed_workloads`
- `unchanged_workloads`
- workload 级 diff items

## 7. 风险与控制

### 风险 A：比较口径开始侵入执行逻辑

控制：
- compare 层只读取 batch artifact，不调用执行器

### 风险 B：过早做复杂 compare 规则

控制：
- 仅以 workload_id 对齐
- 仅比较已存在的 batch item 核心字段

### 风险 C：compare 输出结构漂移

控制：
- 固定 JSON + markdown 两类最小产物
- CLI 只做参数转发与输出

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/benchmarks/compare.py`
- [x] 更新 `src/engine_v3/benchmarks/__init__.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 新增 `tests/test_benchmark_compare.py`
- [x] 更新 `tests/test_cli.py`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 仅提交 V3 目录改动

## 9. 实际结果

本轮完成后，V3 已经从“批次结果可留痕”推进到“批次之间可做最小差异对比”。

实际交付如下：

- 新增 `projects/engine_v3/src/engine_v3/benchmarks/compare.py`
- 新增：
  - `BenchmarkBatchCompareArtifactPaths`
  - `BenchmarkBatchCompareItem`
  - `BenchmarkBatchCompareReport`
  - `compare_local_benchmark_batches()`
- 支持从 batch 目录或 `batch_index.json` 读取批次结果
- 对 completed workload 按 `workload_id` 对齐比较
- 输出稳定 compare 产物：
  - `benchmark_compare.json`
  - `summary.md`
- CLI 新增 `compare-benchmark-batches`
- compare 层完全基于已有 artifact，不会重新执行 benchmark workload

测试补充如下：

- 新增 `projects/engine_v3/tests/test_benchmark_compare.py`
- 新增 CLI compare 回归测试
- 覆盖：
  - changed workload
  - added workload
  - compare artifact 落盘

测试记录：

```bash
python -m pytest projects/engine_v3/tests -q
```

结果：

- `50 passed`

## 10. 本轮结论

- V3 现在已经具备最小 local benchmark compare 能力，能把两批 prototype benchmark 结果对齐到 workload 级别做静态差异摘要
- 这为后续更正式的 benchmark aggregation / gate / baseline compare 提供了稳定且低复杂度的前置产物形态
- 当前仍然保持低复杂度边界：只对比两批静态 artifact，不进入历史数据库、趋势分析和正式门禁系统

## 11. 预期验收条件

满足以下条件后，本轮结束：

- 两个 local benchmark batch 可生成稳定 compare 结果
- `benchmark_compare.json` 与 `summary.md` 落盘
- CLI 可通过 `compare-benchmark-batches` 触发
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动
