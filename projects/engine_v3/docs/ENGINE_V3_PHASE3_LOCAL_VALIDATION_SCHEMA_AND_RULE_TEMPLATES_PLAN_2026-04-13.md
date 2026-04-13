# Engine V3 Phase 3 Local Validation Schema And Rule Templates Plan (2026-04-13)

## 1. 文档定位

本文件是 V3 在补完 local validation payload 与 gate/promotion JSON 规则文件支持之后的下一轮小批次实施文档。

上一轮已经做到：

- `promotion_candidates -> validation_payload` 的 placeholder handoff
- `gate-benchmark-leaderboard` / `export-promotion-candidates` 的 `--rules-file`

但还有两个薄弱点：

- validation payload 顶层还没有显式 `schema_version`
- 规则文件能力已经存在，但仓库里没有固定的示例模板，使用者仍需要自己猜字段

因此，本轮只做一个很小的尾扫批次：补 schema version，补示例模板，然后停在当前边界，不继续扩真实 adapter。

## 2. 本轮目标

本轮只做以下最小交付：

1. 给 validation payload 顶层增加稳定 `schema_version`
2. 在仓库里新增 gate / promotion 示例 rules 文件模板
3. 在 README / docs 中补充模板位置与使用说明
4. 保持低复杂度：不新增任何新的执行链、配置系统或 adapter

## 3. 本轮边界

### 3.1 做什么

- validation payload JSON 增加顶层 `schema_version`
- `summary.md` 中体现 schema version
- 新增：
  - `projects/engine_v3/benchmarks/specs/rules/gate_rules.example.json`
  - `projects/engine_v3/benchmarks/specs/rules/promotion_rules.example.json`
- 让模板字段与当前 CLI / loader 支持范围一致
- 为模板增加最小说明与测试覆盖

### 3.2 不做什么

- 不新增 validation 的 rules-file
- 不接真实 V2 adapter
- 不新增 YAML/INI/TOML 配置支持
- 不把规则模板提升成正式 schema engine

## 4. 设计原则

- `schema explicit`：handoff artifact 必须有明确版本标识
- `template over prose`：直接给 JSON 示例文件，减少口头说明歧义
- `match implementation`：模板字段必须与当前代码支持范围一一对应
- `stop after sweep`：本轮是尾扫，不借机扩范围

## 5. 模板最小形态

### 5.1 Gate 示例模板

只覆盖当前 CLI 已支持字段：

- `baseline_report`
- `min_final_net_value`
- `max_warning_count`
- `max_failed_template_count`
- `min_delta_vs_baseline`
- `batch_ids`
- `latest_batches`

说明：

- `batch_ids` 与 `latest_batches` 仍互斥
- 示例中只保留字段示意，不要求默认可直接运行

### 5.2 Promotion 示例模板

只覆盖当前 CLI 已支持字段：

- `top_n`

## 6. 计划交付物

代码：

- 更新 `projects/engine_v3/src/engine_v3/benchmarks/validation.py`

规范模板：

- `projects/engine_v3/benchmarks/specs/rules/gate_rules.example.json`
- `projects/engine_v3/benchmarks/specs/rules/promotion_rules.example.json`

测试：

- 更新 `projects/engine_v3/tests/test_benchmark_validation.py`
- 新增/更新模板校验测试

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 更新 `projects/engine_v3/README.md`
- 更新 `projects/engine_v3/benchmarks/README.md`
- 更新 `projects/engine_v3/tests/README.md`
- 回写本轮结果到本文档

## 7. 风险与控制

### 风险 A：schema version 命名随意，后续无法稳定演进

控制：

- 使用明确、固定的字符串版本，例如 `engine_v3.validation_payload.v1`

### 风险 B：示例模板与实际支持字段偏离

控制：

- 模板字段只允许来自当前 CLI 已支持键
- 用测试直接解析模板

### 风险 C：尾扫时顺手扩功能

控制：

- 本轮只做 schema + 模板
- 结束后在文档中明确停线，不继续扩 adapter

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 更新 `src/engine_v3/benchmarks/validation.py`
- [x] 新增 `benchmarks/specs/rules/gate_rules.example.json`
- [x] 新增 `benchmarks/specs/rules/promotion_rules.example.json`
- [x] 更新测试
- [x] 更新 `projects/engine_v3/README.md`
- [x] 更新 `projects/engine_v3/benchmarks/README.md`
- [x] 更新 `projects/engine_v3/tests/README.md`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [ ] 仅提交 V3 目录改动

## 9. 预期验收条件

满足以下条件后，本轮结束：

- validation payload JSON 含稳定 `schema_version`
- 仓库中存在 gate / promotion 示例 rules 模板
- 模板可被测试解析，且字段与实现一致
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动

## 10. 实施结果

### 10.1 已交付能力

- `validation_payload.json` 顶层新增稳定字段 `schema_version`
- 当前 schema 版本固定为 `engine_v3.validation_payload.v1`
- validation summary markdown 也会显式写出 schema version
- 新增仓库内示例模板：
  - `projects/engine_v3/benchmarks/specs/rules/gate_rules.example.json`
  - `projects/engine_v3/benchmarks/specs/rules/promotion_rules.example.json`
- 示例模板字段与当前 CLI 已支持字段保持一致，没有扩成新的配置系统

### 10.2 测试与验证

- 定向验证：
  - `python -m pytest projects/engine_v3/tests/test_benchmark_validation.py -q` -> `3 passed`
- 语法编译检查：
  - `python -m compileall projects/engine_v3/src/engine_v3`
- 全量验证：
  - `python -m pytest projects/engine_v3/tests -q` -> `77 passed`

### 10.3 停线说明

- 本轮完成后，V3 继续停在当前低风险边界
- 本轮没有继续扩真实 V2 adapter，也没有新增 validation rules-file、配置继承或更复杂 schema 系统
- 后续若没有新的真实接入需求，建议先停止继续扩 V3 外围接口
