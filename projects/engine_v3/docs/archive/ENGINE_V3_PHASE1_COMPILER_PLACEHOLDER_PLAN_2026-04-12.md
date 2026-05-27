# Engine V3 Phase 1 Compiler Placeholder Plan (2026-04-12)

## 1. 文档定位

本文件是 V3 在 Phase 1 的第四轮实施文档。

上一轮已经完成 benchmark runner skeleton，本轮只推进 compiler placeholder，且只修改
`projects/engine_v3/` 下的文件。

相关文档：
- 总规划：`projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
- 工作流规则：`projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`
- benchmark 规范：`projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md`
- Phase 1 benchmark runner 记录：`projects/engine_v3/docs/ENGINE_V3_PHASE1_BENCHMARK_RUNNER_SKELETON_PLAN_2026-04-12.md`

## 2. 本轮目标

把“模板/受控配置 -> `StrategyIR`”接出一个最小可用 compiler placeholder，让 V3 不再只有
裸 `StrategyIR` 数据结构，而是开始具备模板入口。

本轮限定交付物：
- `projects/engine_v3/src/engine_v3/template/models.py`
- `projects/engine_v3/src/engine_v3/template/__init__.py`
- `projects/engine_v3/src/engine_v3/compiler/placeholder.py`
- `projects/engine_v3/src/engine_v3/compiler/__init__.py`
- `projects/engine_v3/tests/test_compiler_placeholder.py`

## 3. 本轮边界

### 3.1 做什么

- 定义最小 `TemplateSpec`
- 支持从 `dict` / `TemplateSpec` 编译为 `StrategyIR`
- 对缺字段、空字段、无效结构做最小校验
- 保留 `metadata` / `constraints` / `compile_notes` 的透传能力

### 3.2 不做什么

- 不实现 DSL parser
- 不实现未来函数检测
- 不实现复杂 schema version migration
- 不实现 AI prompt/operator 流程

## 4. 设计原则

- `template first`：哪怕只是 placeholder，也必须体现“先模板再 IR”
- `strict enough`：关键字段要校验，但不提前做完整静态分析器
- `ir preserving`：compiler 只生成 `StrategyIR`，不引入执行器耦合

## 5. 计划中的最小接口

### 5.1 `TemplateSpec`

最小字段：
- `template_id`
- `template_version`
- `strategy_id`
- `universe_id`
- `feature_fields`
- `filter_expressions`
- `score_expression`
- `top_k`
- `rebalance_calendar`
- `metadata`

### 5.2 `TemplateCompilerPlaceholder`

最小方法：
- `compile(spec)`
- `compile_mapping(mapping)`

## 6. 测试范围

本轮至少覆盖：
- `TemplateSpec` 基本构造
- `compile_mapping()` 生成 `StrategyIR`
- 缺失关键字段报错
- `metadata` 透传到 `StrategyIR`

## 7. 风险与控制

### 风险 A：placeholder 变成永久入口

控制：
- 文档明确它只是最小 compiler placeholder
- 后续真正 DSL/schema compiler 仍要替换或扩展它

### 风险 B：模板面和 IR 面再次分叉

控制：
- compiler 最终只产出 `StrategyIR`
- 不保留平行的第二套运行模型

## 8. 进度清单

- [x] 新增本轮 compiler 文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/template/models.py`
- [x] 新增 `src/engine_v3/template/__init__.py`
- [x] 新增 `src/engine_v3/compiler/placeholder.py`
- [x] 新增 `src/engine_v3/compiler/__init__.py`
- [x] 新增 `tests/test_compiler_placeholder.py`
- [x] 运行 V3 tests
- [x] 回写本轮进度
- [ ] 仅提交 V3 目录改动

## 9. 退出条件

满足以下条件后，本轮结束：
- template -> IR 最小编译链打通
- 最小测试通过
- 已单独提交 V3 目录改动

## 10. 下一轮输入

只有本轮关闭后，才允许进入：
- research fixture execution
- data loader / expression evaluator

## 11. 本轮结果

本轮已完成：
- 在 `projects/engine_v3/src/engine_v3/template/models.py` 定义 `TemplateSpec`
- 在 `projects/engine_v3/src/engine_v3/compiler/placeholder.py` 定义 `TemplateCompilerPlaceholder`
- 让 compiler placeholder 支持 `dict -> TemplateSpec -> StrategyIR`
- 在 `projects/engine_v3/tests/test_compiler_placeholder.py` 冻结最小编译与 dry-run 行为

本轮刻意没有做：
- DSL parser
- schema migration
- future-function 静态检测

本轮验证：
- `python -m pytest projects/engine_v3/tests -q`
- 手工 dry-run 自检：`TemplateCompilerPlaceholder().dry_run(...)`

结果：
- V3 tests: 16 passed
