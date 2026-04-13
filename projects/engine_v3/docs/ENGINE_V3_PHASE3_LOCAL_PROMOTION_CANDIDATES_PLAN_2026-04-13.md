# Engine V3 Phase 3 Local Promotion Candidates Plan (2026-04-13)

## 1. 文档定位

本文件是 V3 在补完 local benchmark gate batch scope 之后的下一轮实施文档。

当前 V3 已经具备：

- local benchmark batch 执行
- local compare / leaderboard / baseline gate
- batch 范围筛选后的 gate verdict

但 gate 仍然停留在“评估结论”层，还缺少一个更接近下一阶段验证输入的轻量产物：

- 没有稳定的通过名单导出
- 无法把 `passed` workload 结果整理成下一阶段验证的输入清单
- 后续若接 V2 validation 或人工复核，缺少更聚焦的 artifact

因此，本轮只补一个只读、artifact-first 的 promotion candidates 导出层，不直接接 V2，不做自动执行。

## 2. 本轮目标

本轮只做以下最小交付：

1. 新增 promotion candidates 导出模块
2. 读取已有 `benchmark_gate.json` 或其目录
3. 仅导出 `verdict == passed` 的候选条目
4. 为 CLI 新增导出入口
5. 保持低复杂度：只做 artifact 整理，不回调 benchmark / validation 执行链

## 3. 本轮边界

### 3.1 做什么

- 读取 `benchmark_gate.json`
- 提取 `passed` gate items
- 生成 machine-readable `promotion_candidates.json`
- 生成 human-readable `summary.md`
- 支持可选 `top_n` 截断
- 输出 `selected_batch_ids`、来源 gate 路径与候选数量

### 3.2 不做什么

- 不直接调用 V2 validation
- 不做自动 promotion / merge / deploy
- 不做复杂候选评分器
- 不做数据库或历史候选仓库
- 不做二次规则过滤器

## 4. 设计原则

- `gate first`：只消费 gate artifact，不越级读取 leaderboard / batch 原始产物
- `passed only`：promotion candidates 只包含 gate 已通过项
- `stable order`：默认按 `rank -> batch_id -> workload_id` 稳定输出
- `thin handoff`：这是下一阶段输入清单，不是新的决策引擎

## 5. 计划交付物

代码：

- `projects/engine_v3/src/engine_v3/benchmarks/promotion.py`
- 更新 `projects/engine_v3/src/engine_v3/benchmarks/__init__.py`
- 更新 `projects/engine_v3/src/engine_v3/cli.py`

测试：

- `projects/engine_v3/tests/test_benchmark_promotion.py`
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
python -m engine_v3.cli export-promotion-candidates   --gate output/engine_v3/gate   --output-dir output/engine_v3/candidates   --top-n 5
```

输出产物至少包含：

- `promotion_candidates.json`
- `summary.md`

其中 JSON 至少包含：

- gate 来源路径
- selected_batch_ids
- candidate_count
- applied_top_n
- candidate item 列表

## 7. 风险与控制

### 风险 A：把候选导出做成新的筛选引擎

控制：
- 只导出 `passed` 项
- 不引入额外规则系统

### 风险 B：导出顺序不稳定

控制：
- 固定按 `rank -> batch_id -> workload_id` 输出
- `top_n` 在稳定排序后再截断

### 风险 C：空候选静默产出

控制：
- 若 gate 中没有 `passed` 项，直接报错

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/benchmarks/promotion.py`
- [x] 更新 `src/engine_v3/benchmarks/__init__.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 新增 `tests/test_benchmark_promotion.py`
- [x] 更新 `tests/test_cli.py`
- [x] 更新 `projects/engine_v3/README.md`
- [x] 更新 `projects/engine_v3/tests/README.md`
- [x] 更新 `projects/engine_v3/benchmarks/reports/README.md`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 仅提交 V3 目录改动（提交前完成本项验收）

## 9. 预期验收条件

满足以下条件后，本轮结束：

- 可从 gate artifact 导出稳定的 promotion candidates
- `top_n` 行为稳定且可验证
- gate 中无通过项时会显式报错
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动


## 10. 实施结果

### 10.1 已交付能力

- 新增 `export_promotion_candidates(...)`，支持从 `benchmark_gate.json` 或其目录导出稳定的 promotion candidates artifact
- promotion candidates 只包含 `verdict == passed` 的 gate 项，保持 handoff 语义清晰
- 输出固定包含 `selected_batch_ids`、`total_passed_in_gate`、`candidate_count`、`applied_top_n` 与候选明细
- CLI 新增 `export-promotion-candidates`，支持可选 `--top-n` 截断
- 若 gate 中没有任何通过项，会直接报错，避免静默导出空候选集

### 10.2 测试与验证

- 定向验证：`python -m pytest projects/engine_v3/tests/test_benchmark_promotion.py projects/engine_v3/tests/test_cli.py -q` -> `22 passed`
- 全量验证：`python -m pytest projects/engine_v3/tests -q` -> `71 passed`

### 10.3 复杂度控制结果

- 本轮没有把 promotion candidates 直接接到 V2 validation，也没有引入自动 promotion 流程
- 导出层只读取 gate artifact，不回读 leaderboard / batch 原始产物，保持依赖方向单一
- 筛选逻辑仍然极薄：只导出 `passed` 项，并在稳定排序后可选 `top_n` 截断
