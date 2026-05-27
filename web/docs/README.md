# Web 文档索引

本目录存放 `web/` 子系统专属文档。

使用规则：

- `web/` 范围内的需求、重构、迁移、界面优化，文档统一放在 `web/docs/`
- 每一轮修改必须先创建或更新对应计划文档，再按文档实施
- 实施过程中必须把进度、偏差、验证结果持续回写到文档
- 进入下一轮修改前，必须重新阅读本轮代码与文档，确认一致后再继续

当前文档：

1. `web/docs/WORKFLOW_RULES.md`
   - `web/` 子系统文档先行规则
   - 每轮修改的必经步骤
   - 文档回写与验收要求

2. `web/docs/CODEX_TERMINAL_BRIDGE_PLAN_2026-05-26.md`
   - Codex CLI Web 终端桥接层设计与实施记录
   - 固定“薄桥 + 真实 Codex CLI + PTY/WebSocket + 隔离工作区”的方向
   - 本轮先实现控制面和启动契约，不用普通 subprocess 伪装交互终端
   - 当前已新增策略库内嵌开发者终端入口 `/strategy/<name>/codex`
   - 当前已新增策略绑定 session context 与显式导入策略库 API

归档文档：

- `web/docs/archive/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`
- `web/docs/archive/WEB_BUGFIX_REVIEW_2026-04-25.md`
- `web/docs/archive/WEB_LOG_SERVICE_PLAN_2026-04-25.md`
- `web/docs/archive/STRATEGY_LIBRARY_EXTENSION_2026-04-25.md`
