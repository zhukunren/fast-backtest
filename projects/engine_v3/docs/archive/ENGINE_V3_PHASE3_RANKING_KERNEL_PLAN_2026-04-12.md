# Engine V3 Phase 3 Ranking Kernel Plan (2026-04-12)

## 1. 文档定位

本文件是 V3 在完成 dataset inspection / panel projection 后的下一轮实施文档。

上一轮已经把 research runtime 从“直接绑死 CSV 行分组”推进到了“tabular dataset -> panel projection”。
但当前 `FixtureResearchEngine` 里仍然混着：

- 日期窗口处理
- 过滤表达式求值
- 打分
- TopK 选择
- 日收益汇总
- 诊断统计

这意味着 V3 虽然已经开始有 data plane，但 research kernel 仍然没有独立出来。

因此，本轮目标是再向前走一步：抽离最小 ranking kernel，并把 request 时间窗真正接入执行链。

相关文档：
- 总规划：`projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
- 当前状态：`projects/engine_v3/docs/ENGINE_V3_INCUBATION_STATUS_2026-04-12.md`
- 上一轮记录：`projects/engine_v3/docs/ENGINE_V3_PHASE3_DATASET_INSPECTION_AND_PANEL_PLAN_2026-04-12.md`

## 2. 本轮目标

本轮只做以下最小收口：

1. 抽出 panel -> filter -> score -> top_k 的 ranking kernel
2. 让 request 的 `start_date/end_date` 真正控制研究窗口
3. 让 `FixtureResearchEngine` 只负责 orchestration 与结果封装
4. 补充更细的 ranking diagnostics 与回归测试

## 3. 本轮边界

### 3.1 做什么

- 新增 `projects/engine_v3/src/engine_v3/research/ranking.py`
- 定义最小 day selection / ranking trace 数据结构
- 接入请求时间窗过滤
- 在 engine 中复用 ranking kernel 输出

### 3.2 不做什么

- 不引入 NumPy / Polars / DuckDB
- 不做向量化 kernel
- 不引入复杂 portfolio rules
- 不接真实 benchmark runner
- 不接真实 V2 adapter

## 4. 设计原则

- `kernel first, engine thin`：把 ranking 逻辑从 engine 拆出去
- `request is real`：既然 `ResearchRequest` 已有时间窗，就必须真正生效
- `diagnostics stay structured`：保留按日候选数、过滤后数量、选中标的等信息

## 5. 计划交付物

代码：

- `projects/engine_v3/src/engine_v3/research/ranking.py`
- 更新 `projects/engine_v3/src/engine_v3/research/__init__.py`
- 更新 `projects/engine_v3/src/engine_v3/research/engine.py`

测试：

- `projects/engine_v3/tests/test_ranking_kernel.py`
- 更新 `projects/engine_v3/tests/test_research_fixture_engine.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 回写本轮进度到本文档

## 6. 最小接口草案

```python
run_fixture_ranking(
    panel,
    strategy_ir,
    start_date,
    end_date,
    forward_return_field="next_ret_1",
) -> RankingTrace
```

最小返回信息：

- `trade_dates`
- `candidate_count`
- `passed_count`
- `selected_count`
- `day_return`
- `top_stock_codes`

## 7. 风险与控制

### 风险 A：抽象过头

控制：
- 只服务 fixture engine 当前已用到的 ranking 路径

### 风险 B：日期格式不一致导致窗口失效

控制：
- 统一把日期标准化到可比较 key，再做窗口判断

### 风险 C：engine 与 kernel 双份逻辑并存

控制：
- 本轮必须删除 engine 内部的重复 ranking 分支

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/research/ranking.py`
- [x] 更新 `src/engine_v3/research/__init__.py`
- [x] 更新 `src/engine_v3/research/engine.py`
- [x] 新增 `tests/test_ranking_kernel.py`
- [x] 更新 `tests/test_research_fixture_engine.py`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 仅提交 V3 目录改动

## 9. 实际结果

本轮把 V3 的 research 逻辑从“engine 内部内联实现”推进到了“可复用的最小 ranking kernel”。

实际交付如下：

- 新增 `run_fixture_ranking()`，负责：
  - 时间窗过滤
  - filter 表达式求值
  - score 计算
  - TopK 选择
  - 按日 candidate/passed/selected 统计
- 新增 `RankingDay` / `RankingTrace`，让 ranking 过程本身可被测试与复用
- `FixtureResearchEngine` 改为只做：
  - 载入 dataset/panel
  - 调用 ranking kernel
  - 汇总净值与回撤
  - 封装 `ResearchResult`
- `ResearchRequest.start_date/end_date` 现在真正参与执行窗口控制

测试记录：

```bash
python -m pytest projects/engine_v3/tests -q
```

结果：

- `31 passed`

## 10. 本轮结论

- V3 现在已经形成了更清晰的三层：
  - dataset / panel
  - ranking kernel
  - engine orchestration
- request contract 不再只是占位字段，时间窗已经真正生效
- 这仍然是纯 Python 的最小 kernel，不是最终高吞吐实现，但已经为后续 array/panel kernel 替换建立了稳定落点

## 11. 退出条件

满足以下条件后，本轮结束：

- ranking kernel 可独立驱动 fixture TopK 选择
- request 时间窗真正生效
- fixture engine 复用 ranking kernel 后仍保持结果稳定
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动
