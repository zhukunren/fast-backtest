# Engine V3 Phase 3 Local Benchmark Batch Plan (2026-04-13)

## 1. 文档定位

本文件是 V3 在补完 manifest-backed 本地 benchmark 单 workload 执行入口之后的下一轮实施文档。

上一轮已经让 V3 具备：

- workload manifest -> local fixture batch execution
- stable run dir / `run_record.json`
- `run-benchmark-workload` CLI
- 对多 `dataset_refs` 和非支持数据源的显式边界控制

但当前 benchmark 执行仍然只有“单 workload 单次运行”能力。

这会直接限制下一阶段推进：

- 不能把一组 workload 当成一个最小 benchmark batch 留痕
- 不能生成 batch 级索引与摘要
- 不利于后续同批次对照、批次归档与多 workload 结果浏览

因此，本轮只补一个最小的 local benchmark batch execution / summary / index，不进入正式 benchmark aggregation、历史 diff 或真实数据面。

## 2. 本轮目标

本轮只做以下最小交付：

1. 支持按 workload 列表顺序执行多 workload 本地 benchmark batch
2. 固定 batch 级输出布局与 `batch_index.json`
3. 为 batch 增加最小 markdown summary
4. 为 CLI 新增 `run-benchmark-batch`
5. 保持低复杂度：串行执行、复用现有单 workload 执行入口、不引入调度器/registry/并发层

## 3. 本轮边界

### 3.1 做什么

- 新增 local benchmark batch orchestration
- 复用 `execute_local_benchmark_workload()`
- 固定 batch 输出布局
- 生成 batch 级 machine-readable / human-readable 摘要
- 对单个 workload 失败做显式记录，并继续后续 workload

### 3.2 不做什么

- 不做正式 benchmark 历史数据库
- 不做跨批次 diff / trend dashboard
- 不做并发执行器
- 不做真实 W1/W2/W3/W4 列式数据运行
- 不做 scheduler / queue / registry
- 不做 workload-template matrix 扩展调度

## 4. 设计原则

- `batch is just orchestration`：batch 层只做顺序编排和汇总，不复制单 workload 执行逻辑
- `continue on workload failure`：单 workload 失败不终止整批，只在 batch index 中留痕
- `stable layout`：固定目录结构，避免为原型期引入复杂 run registry
- `reuse existing contracts`：优先复用现有 `LocalBenchmarkExecution` 与 run record contract

## 5. 计划交付物

代码：

- `projects/engine_v3/src/engine_v3/benchmarks/batch.py`
- 更新 `projects/engine_v3/src/engine_v3/benchmarks/__init__.py`
- 更新 `projects/engine_v3/src/engine_v3/cli.py`

测试：

- `projects/engine_v3/tests/test_benchmark_batch.py`
- 更新 `projects/engine_v3/tests/test_cli.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 更新 `projects/engine_v3/README.md`
- 更新 `projects/engine_v3/benchmarks/reports/README.md`
- 更新 `projects/engine_v3/tests/README.md`
- 回写本轮结果到本文档

## 6. 最小 batch 布局

目标布局：

```text
<output-root>/<batch-id>/
  batch_index.json
  summary.md
  runs/
    <workload-id>/
      run_record.json
      batch_report.json
      top_results.json
      summary.md
```

其中：

- `batch_index.json`：整批 workload 执行索引
- `summary.md`：整批人工阅读摘要
- `runs/<workload-id>/...`：复用单 workload 稳定输出布局

## 7. 风险与控制

### 风险 A：批次层复制单 workload 逻辑，导致结构债

控制：
- 批次层只调用 `execute_local_benchmark_workload()`，不重写 workload 解析与运行逻辑

### 风险 B：一个 workload 失败导致整批中断

控制：
- 捕获单 workload 异常，记录 failure item，继续后续 workload

### 风险 C：过早引入复杂批次调度参数

控制：
- 只接受显式 workload 列表，顺序串行执行
- 本轮不做矩阵、队列、并发、历史比较

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/benchmarks/batch.py`
- [x] 更新 `src/engine_v3/benchmarks/__init__.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 新增 `tests/test_benchmark_batch.py`
- [x] 更新 `tests/test_cli.py`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 仅提交 V3 目录改动

## 9. 实际结果

本轮完成后，V3 已经从“单 workload 本地 benchmark 执行”推进到“多 workload 本地 benchmark batch 执行 + batch 级索引/摘要”。

实际交付如下：

- 新增 `projects/engine_v3/src/engine_v3/benchmarks/batch.py`
- 新增：
  - `LocalBenchmarkBatchArtifactPaths`
  - `LocalBenchmarkBatchItem`
  - `LocalBenchmarkBatchFailure`
  - `LocalBenchmarkBatchReport`
  - `execute_local_benchmark_batch()`
- 固定 batch 布局：
  - `batch_index.json`
  - `summary.md`
  - `runs/<workload-id>/...`
- 单个 workload 失败时，现在会进入 batch failure 记录，但不会中断整批
- CLI 新增 `run-benchmark-batch`
- 继续复用现有单 workload 执行入口与 run record contract，没有重复实现 workload 解析逻辑

测试补充如下：

- 新增 `projects/engine_v3/tests/test_benchmark_batch.py`
- 新增 CLI batch execution 回归测试
- 覆盖成功批次与单 workload 失败后继续执行的路径

测试记录：

```bash
python -m pytest projects/engine_v3/tests -q
```

结果：

- `47 passed`

## 10. 本轮结论

- V3 现在已经具备最小 local benchmark batch orchestration，能够把多 workload 作为一轮本地 prototype benchmark 批次留痕
- 这为下一步做同批次结果浏览、批次对照和更接近正式 benchmark 的输出面提供了稳定基础
- 当前仍然保持低复杂度边界：串行执行、fixture/lightweight 数据源、无 registry、无 scheduler、无跨批次历史系统

## 11. 预期验收条件

满足以下条件后，本轮结束：

- 多 workload 可顺序执行并生成稳定 batch 输出目录
- `batch_index.json` 与 `summary.md` 落盘
- 单 workload 失败会进入 batch failure 记录，但不会中断整批
- CLI 可通过 `run-benchmark-batch` 触发
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动
