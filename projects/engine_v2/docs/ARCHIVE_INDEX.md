# Engine V2 Historical Docs Index

**文档状态**: active index
**更新日期**: 2026-07-14

本文件是 V2 历史计划与审计材料的入口。当前事实不要从历史文档反推，优先阅读：

- `README.md`
- `ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md`
- `ENGINE_V2_MAIN_PROJECT_CONSUMER_CUTOVER_PLAN_2026-05-18.md`
- `ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md`

## Archive Layout

- `archive/`：completed、historical、superseded 的 V2 计划、shadow evidence、execution split、test split、production IO / rollout contract、debt-stop 与早期 standalone/replacement 审计材料。
- `archive/ENGINE_V2_AI_RULE_DSL_DESIGN_2026-05-20.md`：旧规则生成 DSL 设计记录；旧生成链路废弃后仅作审计资料。
- `archive/ENGINE_V2_LLM_RULE_GENERATION_IMPROVEMENT_2026-05-31.md`：旧规则生成改进记录；当前 authoring 入口已切到 `tools/strategy_authoring/` 与模板验收工具。
- `archive/README.md`：早期已归档文档说明。
- `archive/legacy_shadow_tests_2026-07-14/`：主项目移除 V1 bridge 后冻结的历史 `v2_shadow` 对比测试，仅作契约审计文本。
- `validation/`：仍作为当前校验协议入口保留。

## Current Rule

- `projects/engine_v2/docs/` 根目录只保留当前入口、状态、架构、规则产品化、主项目 cutover 与少数 active implementation record。
- 新增 V2 文档必须先判断是当前事实、完成记录还是历史审计。
- 完成记录默认进入 `archive/`，除非 `README.md` 明确列为当前入口。
- 历史文档内部的旧相对路径保留为审计文本，不再逐条重写为 archive 路径。

## Why This Exists

V2 曾经按小步主线累积大量 `ENGINE_V2_*_PLAN_*.md` 文档。它们仍有追溯价值，但继续留在 docs 根目录会让日常入口过宽。2026-05-27 起，这批材料统一物理归档到 `archive/`，由本文件说明边界。
