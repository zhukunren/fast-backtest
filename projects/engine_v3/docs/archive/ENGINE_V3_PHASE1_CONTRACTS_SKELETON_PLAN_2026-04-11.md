# Engine V3 Phase 1 Contracts Skeleton Plan (2026-04-11)

## 1. 文档定位

本文件是 V3 在 Phase 1 的第一轮实施文档。

Phase 0 已经完成：
- workload / dataset manifest
- 首批环境报告
- 首批 V1 baseline

本轮开始进入最小 contract skeleton，但仍然不实现 data plane、compiler、research kernel。

相关文档：
- 总规划：`projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
- 工作流规则：`projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`
- benchmark 规范：`projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md`
- Phase 0 manifest 记录：`projects/engine_v3/docs/ENGINE_V3_PHASE0_MANIFEST_FREEZE_PLAN_2026-04-11.md`
- Phase 0 baseline 记录：`projects/engine_v3/docs/ENGINE_V3_PHASE0_BASELINE_SAMPLING_PLAN_2026-04-11.md`

## 2. 本轮目标

建立 V3 的最小 contract skeleton，作为后续 data plane / compiler / kernel 的共同入口。

本轮限定交付物：
- `projects/engine_v3/src/engine_v3/api/errors.py`
- `projects/engine_v3/src/engine_v3/api/models.py`
- `projects/engine_v3/src/engine_v3/api/__init__.py`
- `projects/engine_v3/tests/conftest.py`
- `projects/engine_v3/tests/test_api_models.py`

## 3. 本轮边界

### 3.1 做什么

- 定义 `StrategyIR`
- 定义 `ResearchRequest`
- 定义 `ResearchResult`
- 定义最小 contract 错误类型
- 增加最小单元测试，保证 import / validation / serialization 稳定

### 3.2 不做什么

- 不实现模板 compiler
- 不实现 dataset loader
- 不实现 panel / ndarray kernel
- 不接 V1 / V2 bridge
- 不引入 pydantic 或额外重量依赖

## 4. 设计原则

- `stdlib first`：优先使用 `dataclasses` + 简单校验，避免过早引入额外框架
- `small surface first`：只暴露后续各层都必需的字段
- `json-friendly`：contract 必须容易序列化为 JSON
- `immutable by default`：尽量使用 `frozen=True, slots=True`

## 5. 计划中的最小 contract

### 5.1 `StrategyIR`

用于表达“模板/DSL 编译后的结构化研究策略”。

当前最小字段：
- `strategy_id`
- `template_id`
- `template_version`
- `universe_id`
- `feature_fields`
- `filter_expressions`
- `score_expression`
- `top_k`
- `rebalance_calendar`
- `metadata`

### 5.2 `ResearchRequest`

用于表达“一次 research run 的输入”。

当前最小字段：
- `request_id`
- `strategy_ir`
- `dataset_id`
- `start_date`
- `end_date`
- `benchmark_id`
- `execution_timing`
- `cost_model`
- `constraints`
- `metadata`

### 5.3 `ResearchResult`

用于表达“一次 research run 的输出”。

当前最小字段：
- `run_id`
- `request`
- `status`
- `elapsed_sec`
- `metrics`
- `diagnostics`
- `artifact_paths`

## 6. 校验要求

- 所有标识符字段必须非空
- `top_k` 必须大于 0
- `elapsed_sec` 必须非负
- `start_date` / `end_date` 必须非空
- `status` 必须非空

## 7. 测试范围

本轮至少覆盖：
- `StrategyIR` 的非空与 `top_k` 校验
- `ResearchRequest` 的基本构造
- `ResearchResult` 的基本构造
- `as_dict()` / JSON 友好序列化

## 8. 风险与控制

### 风险 A：字段一次性设计过多

控制：
- 只保留当前文档列出的最小字段
- 任何新字段推迟到真实需要出现时再加

### 风险 B：contract 提前绑定实现细节

控制：
- 不出现 V1 / V2 专属运行对象
- 不出现具体 loader / kernel 类型

### 风险 C：为了“严格类型”过早上复杂框架

控制：
- 当前轮只用 stdlib dataclass + 轻量错误类型

## 9. 进度清单

- [x] 新增 Phase 1 contract skeleton 文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 更新 `docs/README.md`
- [x] 新增 `api/errors.py`
- [x] 新增 `api/models.py`
- [x] 新增 `api/__init__.py`
- [x] 新增 `tests/conftest.py`
- [x] 新增 `tests/test_api_models.py`
- [x] 运行 V3 tests
- [x] 回写本轮进度

## 10. 退出条件

满足以下条件后，本轮结束：
- contract skeleton 可 import
- 单元测试通过
- 文档索引和本轮进度已更新

## 11. 下一轮输入

只有本轮关闭后，才允许进入：
- dataset catalog skeleton
- benchmark runner skeleton
- compiler 占位结构

## 12. 本轮结果

本轮已完成：
- 在 `projects/engine_v3/src/engine_v3/api/models.py` 定义 `StrategyIR`、`ResearchRequest`、`ResearchResult`
- 在 `projects/engine_v3/src/engine_v3/api/errors.py` 定义 `InvalidResearchContractError`
- 在 `projects/engine_v3/tests/test_api_models.py` 冻结最小 contract 校验与 JSON 友好序列化行为

本轮刻意没有做：
- compiler
- dataset catalog
- benchmark runner
- data plane / panel / kernel

本轮验证：
- `python -m pytest projects/engine_v3/tests -q`
- `python -m pytest tests/test_documentation_contracts.py -q`

结果：
- V3 tests: 4 passed
- documentation contracts: 3 passed
