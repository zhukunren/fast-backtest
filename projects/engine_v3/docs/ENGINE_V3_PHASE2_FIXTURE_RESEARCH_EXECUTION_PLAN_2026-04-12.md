# Engine V3 Phase 2 Fixture Research Execution Plan (2026-04-12)

## 1. 文档定位

本文件是 V3 在 Phase 2 的第一轮实施文档。

上一轮已经完成 compiler placeholder，本轮只推进“fixture research execution”最小可运行链，
且只修改 `projects/engine_v3/` 下的文件。

相关文档：
- 总规划：`projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
- 工作流规则：`projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`
- Phase 1 compiler 记录：`projects/engine_v3/docs/ENGINE_V3_PHASE1_COMPILER_PLACEHOLDER_PLAN_2026-04-12.md`

## 2. 本轮目标

让 V3 至少能在一个受控 fixture 数据集上跑通：

`TemplateSpec -> StrategyIR -> ResearchRequest -> CSV fixture loader -> filter/score/top_k -> ResearchResult`

本轮限定交付物：
- `projects/engine_v3/src/engine_v3/data/loader.py`
- `projects/engine_v3/src/engine_v3/research/expression.py`
- `projects/engine_v3/src/engine_v3/research/engine.py`
- `projects/engine_v3/src/engine_v3/research/__init__.py`
- `projects/engine_v3/tests/fixtures/research_fixture.csv`
- `projects/engine_v3/tests/test_research_fixture_engine.py`

## 3. 本轮边界

### 3.1 做什么

- 支持从 dataset payload 中的 CSV path 读取 fixture 数据
- 提供安全受限的表达式求值器
- 在 fixture 上跑最小 TopK research engine
- 生成 `ResearchResult`

### 3.2 不做什么

- 不接真实 MySQL / parquet / duckdb
- 不做真正 benchmark 执行
- 不做复杂交易成本、涨跌停、候补、T+1 执行细节
- 不宣称这就是最终高性能 research kernel

## 4. 设计原则

- `fixture first`：先用受控 fixture 跑通闭环，再扩真实数据 plane
- `safe eval only`：表达式求值只允许受限 AST 节点
- `small but real`：哪怕是小 fixture，也必须产出真正 `ResearchResult`

## 5. 计划中的最小能力

### 5.1 CSV fixture loader

要求：
- dataset payload 中包含 `path`
- 默认字段：`trade_date`、`stock_code`
- 其他数字字段自动转 float

### 5.2 表达式求值器

支持：
- 常量
- 字段名
- `+ - * /`
- `> >= < <= == !=`
- `and / or / not`

### 5.3 Fixture research engine

要求：
- 按 `trade_date` 分组
- 对每行应用 filter expressions
- 对候选计算 score
- 取每日 `top_k`
- 用 `forward_return_field` 计算日收益与累计净值

## 6. 测试范围

本轮至少覆盖：
- CSV fixture 读取
- 表达式求值
- end-to-end fixture research run
- 输出 `ResearchResult.metrics.final_net_value`

## 7. 风险与控制

### 风险 A：直接把 fixture engine 当成正式 research kernel

控制：
- 文档明确它只是 Phase 2 的最小可运行链
- 后续仍需换成面向列式/数组的真正 research kernel

### 风险 B：表达式求值器引入任意执行

控制：
- 只允许受限 AST 节点
- 禁止 call / attribute / subscript

## 8. 进度清单

- [x] 新增本轮 fixture execution 文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/data/loader.py`
- [x] 新增 `src/engine_v3/research/expression.py`
- [x] 新增 `src/engine_v3/research/engine.py`
- [x] 新增 `src/engine_v3/research/__init__.py`
- [x] 新增 `tests/fixtures/research_fixture.csv`
- [x] 新增 `tests/test_research_fixture_engine.py`
- [x] 运行 V3 tests
- [x] 回写本轮进度
- [ ] 仅提交 V3 目录改动

## 9. 退出条件

满足以下条件后，本轮结束：
- fixture research 链可跑通
- 最小测试通过
- 已单独提交 V3 目录改动

## 10. 下一轮输入

只有本轮关闭后，才允许进入：
- V2 bridge payload
- V3 local CLI / run adapter

## 11. 本轮结果

本轮已完成：
- 在 `projects/engine_v3/src/engine_v3/data/loader.py` 增加最小 CSV fixture loader
- 在 `projects/engine_v3/src/engine_v3/research/expression.py` 增加受限 AST 表达式求值器
- 在 `projects/engine_v3/src/engine_v3/research/engine.py` 增加 `FixtureResearchEngine`
- 在 `projects/engine_v3/tests/test_research_fixture_engine.py` 冻结 end-to-end fixture research 行为

本轮刻意没有做：
- 真实 benchmark 执行
- MySQL / parquet / duckdb 数据读取
- 复杂组合调仓 / T+1 / 候补执行语义

本轮验证：
- `python -m pytest projects/engine_v3/tests -q`
- 手工表达式求值自检：`evaluate_expression(...)`

结果：
- V3 tests: 19 passed
