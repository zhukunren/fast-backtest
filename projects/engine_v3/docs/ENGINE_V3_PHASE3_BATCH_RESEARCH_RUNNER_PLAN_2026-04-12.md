# Engine V3 Phase 3 Batch Research Runner Plan (2026-04-12)

## 1. 文档定位

本文件是 V3 在完成 ranking kernel 之后的下一轮实施文档。

上一轮已经把 V3 从“engine 内联逻辑”推进到了：

- dataset / panel
- ranking kernel
- engine orchestration

但当前执行链仍然只支持“单个模板 -> 单次研究”。

这对验证单点功能已经够用，但对 V3 的核心定位还不够：

- V3 的目标不是只跑单策略
- V3 的目标是服务候选批量筛选与搜索吞吐

因此，本轮先不碰真实列式数据，也不碰真实 benchmark 主数据，而是补一条最小 batch research runner：

- 在 fixture 数据上
- 批量执行多个模板
- 输出结构化批量结果与排序摘要

## 2. 本轮目标

本轮只做以下最小交付：

1. 支持批量编译模板并逐个运行 fixture research
2. 输出稳定的批量结果对象，含排名、关键指标与失败项
3. CLI 增加本地 batch research 入口
4. 保持当前复杂度可控，不引入并发和新依赖

## 3. 本轮边界

### 3.1 做什么

- 新增 V3 batch runner
- 支持输入一个目录下的多个模板 JSON
- 支持按 `final_net_value` 排序输出
- 支持限制 `top_n` 摘要
- 对单个模板失败做结构化记录，而不是整批中断

### 3.2 不做什么

- 不做多进程/多线程
- 不做真实 benchmark workload 执行
- 不做真实 MySQL/parquet 读取
- 不做 AI prompt/operator
- 不接 V2 真实 adapter

## 4. 设计原则

- `batch first, still local`：先把批量研究的控制面补齐，但仍停留在本地 fixture
- `structured failure`：单模板失败不拖垮整批，失败必须被结构化记录
- `sort once, summarize clearly`：先冻结最小排序规则与摘要口径
- `no concurrency yet`：当前先保证链路清晰，不提前把复杂度带上去

## 5. 计划交付物

代码：

- `projects/engine_v3/src/engine_v3/research/batch.py`
- 更新 `projects/engine_v3/src/engine_v3/research/__init__.py`
- 更新 `projects/engine_v3/src/engine_v3/cli.py`

测试：

- `projects/engine_v3/tests/test_batch_research_runner.py`
- 更新 `projects/engine_v3/tests/test_cli.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 回写本轮结果到本文档

## 6. 最小接口草案

```python
run_fixture_batch(
    template_payloads,
    *,
    dataset_catalog,
    dataset_id,
    start_date,
    end_date,
    benchmark_id,
    forward_return_field="next_ret_1",
) -> BatchResearchReport
```

输出至少包含：

- `total_templates`
- `completed_count`
- `failed_count`
- `ranked_results`
- `failures`

## 7. 风险与控制

### 风险 A：又把 batch runner 做成新的 engine

控制：
- batch runner 只负责“批量编排 + 排序摘要”
- 单次研究仍然复用现有 compiler + fixture engine

### 风险 B：失败处理不清晰

控制：
- 单模板异常必须转成结构化 failure record

### 风险 C：CLI 膨胀

控制：
- 只增加一个本地批量入口：`run-fixture-batch`

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/research/batch.py`
- [x] 更新 `src/engine_v3/research/__init__.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 新增 `tests/test_batch_research_runner.py`
- [x] 更新 `tests/test_cli.py`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 仅提交 V3 目录改动

## 9. 实际结果

本轮完成后，V3 在“单策略研究”之外，已经具备了最小批量候选筛选能力。

实际交付如下：

- 新增 `run_fixture_batch()`，负责在 fixture 数据上批量执行多个模板
- 新增 `BatchTemplateInput / BatchResearchItem / BatchResearchFailure / BatchResearchReport`
- 批量结果现在显式区分：
  - 成功完成并参与排名的结果
  - 编译/执行失败但被结构化记录的失败项
- CLI 新增 `run-fixture-batch`
- 批量结果默认按 `final_net_value` 降序排序，并支持 `top_n` 摘要输出
- 新增 `projects/engine_v3/tests/test_batch_research_runner.py` 与对应 CLI 回归用例

测试记录：

```bash
python -m pytest projects/engine_v3/tests -q
```

结果：

- `34 passed`

## 10. 本轮结论

- V3 现在已经从“单模板单次研究”推进到了“最小批量模板筛选”
- 这仍然是 fixture-backed local batch，不是最终高吞吐实现，但已经把候选批量筛选这条控制面补了出来
- 后续如果继续推进，可以在保持 batch contract 稳定的前提下，把底层数据面与执行内核逐步替换为真实 benchmark 路径

## 11. 退出条件

满足以下条件后，本轮结束：

- V3 可在 fixture 数据上批量运行多个模板
- 批量结果有稳定排序与失败记录
- CLI 可直接执行 `run-fixture-batch`
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动
