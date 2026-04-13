# Engine V3 Phase 3 Local Benchmark Workload Selector Plan (2026-04-13)

## 1. 文档定位

本文件是 V3 在补完 local benchmark batch compare 之后的下一轮实施文档。

上一轮已经让 V3 具备：

- 单 workload 本地 benchmark 执行
- 多 workload 本地 benchmark batch 执行
- batch compare / diff summary
- 对 batch artifact 的稳定留痕与对比

但当前 batch 入口仍然过度依赖手工枚举 workload id。

这会带来两个直接问题：

- 运行一批 `available_now` workload 时，需要重复手写 `--workload-id`
- benchmark manifest 明明已经有 `priority`、`status`、`runner_status`、`dataset_refs`，却没有被真正用于 workload 选择

因此，本轮只补最小 workload selector，让 benchmark batch 可以基于 manifest 条件选择 workload，但不进入更复杂的调度器或 gate 系统。

## 2. 本轮目标

本轮只做以下最小交付：

1. 新增 benchmark workload selector
2. 支持按 manifest 元数据筛选 workload：`runner_status`、`status`、`dataset_ref`、`max_priority`、`limit`
3. 为 CLI 新增 `select-benchmark-workloads`
4. 让 `run-benchmark-batch` 可以基于 selector 结果执行，而不是只能手写 workload 列表
5. 保持低复杂度：只做静态选择与排序，不做自动 gate / 自动执行策略

## 3. 本轮边界

### 3.1 做什么

- 新增 workload selector 模块
- 输出稳定、可读的 selection payload
- 支持选择结果按 `priority -> workload_id` 稳定排序
- `run-benchmark-batch` 接入 selector
- 对显式 `workload_id` 与 selector 条件混用增加显式校验

### 3.2 不做什么

- 不做 scheduler
- 不做执行预算分配
- 不做自动 promotion / reject
- 不做复杂布尔查询语言
- 不做基于历史 compare 结果的自动 workload 过滤

## 4. 设计原则

- `manifest metadata first`：先消费已有 manifest 字段，不新增复杂配置层
- `stable sorted selection`：选择结果必须稳定排序，避免同一条件下顺序漂移
- `selector is read-only`：selector 只做 workload 选择，不触发执行副作用
- `explicit over implicit`：显式 id 与 selector 条件混用时直接报错，避免语义歧义

## 5. 计划交付物

代码：

- `projects/engine_v3/src/engine_v3/benchmarks/selector.py`
- 更新 `projects/engine_v3/src/engine_v3/benchmarks/__init__.py`
- 更新 `projects/engine_v3/src/engine_v3/cli.py`

测试：

- `projects/engine_v3/tests/test_benchmark_selector.py`
- 更新 `projects/engine_v3/tests/test_cli.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 更新 `projects/engine_v3/README.md`
- 更新 `projects/engine_v3/tests/README.md`
- 回写本轮结果到本文档

## 6. 最小 selector 输出

CLI 目标形态：

```bash
python -m engine_v3.cli select-benchmark-workloads   --runner-status available_now   --max-priority 2
```

输出 payload 至少包含：

- `selected_workload_ids`
- `selected_count`
- `criteria`
- workload item 列表（含 `workload_id`、`priority`、`status`、`runner_status`、`dataset_refs`）

## 7. 风险与控制

### 风险 A：selector 与 batch 执行耦合过深

控制：
- selector 只返回 workload ids / metadata
- batch 执行层继续只消费 workload id 序列

### 风险 B：选择语义不明确

控制：
- 所有 filter 都是简单的精确匹配 / 上界 / 截断
- 显式 id 与 selector 条件混用时报错

### 风险 C：范围失控演变成 mini scheduler

控制：
- 本轮不做并发、预算、资源分层、历史 gate
- 仅做 read-only selection

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/benchmarks/selector.py`
- [x] 更新 `src/engine_v3/benchmarks/__init__.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 新增 `tests/test_benchmark_selector.py`
- [x] 更新 `tests/test_cli.py`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 仅提交 V3 目录改动（提交前完成本项验收）

## 9. 预期验收条件

满足以下条件后，本轮结束：

- selector 可稳定筛选 workload 并输出结构化结果
- `run-benchmark-batch` 可基于 selector 条件执行
- 混合显式 workload id 与 selector 条件时会显式报错
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动


## 10. 实施结果

### 10.1 已交付能力

- 新增 `select_benchmark_workloads(...)`，支持按 `runner_status`、`workload_status`、`dataset_ref`、`max_priority`、`limit` 做只读筛选
- 选择结果固定按 `priority -> workload_id` 排序，避免同条件下结果漂移
- CLI 新增 `select-benchmark-workloads`，可直接输出结构化 selection payload
- `run-benchmark-batch` 现在支持两种入口：显式 `--workload-id`，或 selector filters；两者混用时显式报错
- 当 selector 条件为空或匹配为空时，batch 入口会给出明确错误，避免静默跑空

### 10.2 测试与验证

- 定向验证：`python -m pytest projects/engine_v3/tests/test_benchmark_selector.py projects/engine_v3/tests/test_cli.py -q` -> `19 passed`
- 全量验证：`python -m pytest projects/engine_v3/tests -q` -> `58 passed`

### 10.3 复杂度控制结果

- 本轮未引入 scheduler、execution gate、历史状态库存储
- selector 只消费 manifest 元数据并返回 workload id / metadata，不向执行层泄漏额外状态
- batch 层仍只依赖 workload id 序列，保持调用链简单
