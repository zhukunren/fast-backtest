# Engine V3 Phase 3 Local Benchmark Leaderboard Plan (2026-04-13)

## 1. 文档定位

本文件是 V3 在补完 local benchmark workload selector 之后的下一轮实施文档。

当前 V3 已经具备：

- 单 workload 本地 benchmark 执行
- 多 workload 本地 benchmark batch 执行
- 两个 batch 的静态 compare / diff summary
- 基于 manifest 元数据的 workload selector

但本地 benchmark 结果仍然缺少一个更高层的聚合视角：

- 能看单个 batch，不能快速看一组 batch 的总体质量
- 能 compare 两个 batch，不能从多个 batch 中直接看到最佳 workload / 最佳结果
- 缺少一个稳定的 leaderboard artifact，无法为后续 benchmark gate 或 AI operator 提供更简洁的读入口

因此，本轮只补最小 local benchmark aggregation / leaderboard，不进入历史数据库、趋势仪表盘或正式 gate 系统。

## 2. 本轮目标

本轮只做以下最小交付：

1. 新增本地 benchmark batch 聚合模块
2. 能从一个 `batch_root` 下读取多批 `batch_index.json`
3. 输出稳定的 batch-level summary 与 workload-level leaderboard
4. 为 CLI 新增 leaderboard / aggregation 入口
5. 保持低复杂度：只聚合已有 artifact，不重新执行 workload

## 3. 本轮边界

### 3.1 做什么

- 读取 `output_root/<batch_id>/batch_index.json`
- 生成 batch 级摘要（完成数、失败数、最佳 workload、最佳净值）
- 生成 workload 级 leaderboard（跨 batch 拉平排序）
- 输出 machine-readable JSON 与 human-readable markdown summary
- 支持 CLI 触发本地 leaderboard 构建

### 3.2 不做什么

- 不做数据库或状态仓库
- 不做时间趋势图
- 不做 compare 历史链分析
- 不做自动 gate / promote / reject
- 不做复杂查询语言或多维过滤器

## 4. 设计原则

- `artifact first`：只消费现有 `batch_index.json`，不回调执行链
- `stable ranking`：leaderboard 必须稳定排序，避免同条件下顺序漂移
- `batch root scoped`：只面向一个本地 `batch_root` 的轻量聚合，不扩展到分布式索引
- `summary + details`：同时提供 batch 级摘要与 workload 级明细，避免只有一张扁平表

## 5. 计划交付物

代码：

- `projects/engine_v3/src/engine_v3/benchmarks/leaderboard.py`
- 更新 `projects/engine_v3/src/engine_v3/benchmarks/__init__.py`
- 更新 `projects/engine_v3/src/engine_v3/cli.py`

测试：

- `projects/engine_v3/tests/test_benchmark_leaderboard.py`
- 更新 `projects/engine_v3/tests/test_cli.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 更新 `projects/engine_v3/README.md`
- 更新 `projects/engine_v3/tests/README.md`
- 回写本轮结果到本文档

## 6. 最小输出形态

CLI 目标形态：

```bash
python -m engine_v3.cli aggregate-benchmark-batches   --batch-root output/engine_v3/local_benchmark_batches   --output-dir output/engine_v3/leaderboard   --top-n 10
```

输出产物至少包含：

- `benchmark_leaderboard.json`
- `leaderboard.json`
- `summary.md`

其中 JSON 至少包含：

- batch 数量
- workload leaderboard 条目数量
- batch summary 列表
- leaderboard 条目列表
- artifact 路径

## 7. 风险与控制

### 风险 A：聚合层重新进入执行路径

控制：
- 只读取现有 `batch_index.json`
- 不接 benchmark runner / execution

### 风险 B：leaderboard 排序不稳定

控制：
- 固定按 `top_final_net_value desc -> batch_id -> workload_id` 排序
- 对缺失净值的 workload 统一放到后面

### 风险 C：范围失控演变成 dashboard 系统

控制：
- 本轮只落 JSON / Markdown artifact
- 不做服务化接口、UI、数据库、趋势面板

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/benchmarks/leaderboard.py`
- [x] 更新 `src/engine_v3/benchmarks/__init__.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 新增 `tests/test_benchmark_leaderboard.py`
- [x] 更新 `tests/test_cli.py`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 仅提交 V3 目录改动（提交前完成本项验收）

## 9. 预期验收条件

满足以下条件后，本轮结束：

- 可从一个 `batch_root` 聚合出多批 batch 摘要
- 可生成稳定 workload leaderboard
- CLI 可直接构建 leaderboard artifact
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动


## 10. 实施结果

### 10.1 已交付能力

- 新增 `build_local_benchmark_leaderboard(...)`，支持从一个 `batch_root` 下聚合多批 `batch_index.json`
- 生成两层稳定产物：batch 级 summary 与 workload 级 leaderboard
- leaderboard 固定按 `top_final_net_value desc -> batch_id -> workload_id` 排序，避免同净值条件下顺序漂移
- CLI 新增 `aggregate-benchmark-batches`，可直接输出聚合 JSON / leaderboard JSON / markdown summary
- 聚合层完全基于已有 artifact，不会重新调用 benchmark 执行链

### 10.2 测试与验证

- 定向验证：`python -m pytest projects/engine_v3/tests/test_benchmark_leaderboard.py projects/engine_v3/tests/test_cli.py -q` -> `19 passed`
- 全量验证：`python -m pytest projects/engine_v3/tests -q` -> `61 passed`

### 10.3 复杂度控制结果

- 本轮未引入数据库、dashboard、历史状态库或自动 gate
- 聚合层只读取 `batch_index.json`，不和 runner / execution 形成反向耦合
- 输出仍然保持 JSON + Markdown 两类静态 artifact，方便后续再决定是否上升为更正式的 benchmark gate
