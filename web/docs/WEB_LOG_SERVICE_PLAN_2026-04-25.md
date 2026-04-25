# WEB 日志服务实施记录（2026-04-25）

## 背景

当前 WEB 子系统已经能在策略卡片上展示回测失败状态，但失败排查仍依赖后端控制台输出。用户要求增加日志服务，使回测启动、单策略执行、失败原因与前端查看入口形成闭环，避免“失败只显示一句错误，无法继续追踪”的问题。

## 目标

- 新增 WEB 侧结构化日志服务，默认写入本地可忽略的运行目录。
- 提供只读日志 API，支持列出日志文件和读取最近日志。
- 在回测启动、批量任务、单策略执行、执行异常、导出异常、API 错误处写入日志。
- 前端目录页提供轻量日志入口，策略卡片失败时可直接查看最近日志。
- 补充回归测试，验证日志写入、tail、文件名校验和 API 行为。

## 范围

- 后端：`web/log_service.py`、`web/server.py`、`web/library.py`、`web/execution.py`
- 前端：`web/frontend/src/api/`、`web/frontend/src/types/library.ts`、目录页与策略卡片
- 文档：`web/docs/README.md`、`web/README.md`
- 测试：新增或扩展 WEB 子系统本地测试

## 非范围

- 不新增清空 / 删除日志 API，避免误删排查资料。
- 不接入远端日志平台或账号权限系统。
- 不记录密钥、数据库连接串、完整请求体等敏感信息。
- 不改动旧版页面主逻辑，仅保留 Vue 目录页轻量入口。

## 实施步骤

1. 新增结构化日志模块，统一负责写入、列出、tail 和字段清洗。
2. 在 Flask 中注册日志 API，并记录 API 错误与回测启动事件。
3. 在回测后台任务与单策略执行链路中记录开始、完成、失败。
4. 在 Vue 目录页增加日志面板与失败卡片“查看日志”入口。
5. 补充测试和文档，执行 pytest、typecheck、build 验证。

## 风险与回滚

- 风险：日志量过大。当前仅记录关键事件和 API 错误，不记录高频状态轮询成功请求。
- 风险：路径穿越。日志 API 文件名必须通过白名单并限制在日志目录内。
- 风险：日志写入异常影响回测。日志服务应吞掉写入异常，不阻断业务主流程。
- 回滚：移除日志 API 注册与前端入口后，既有回测与缓存逻辑应保持可用。

## 验证方案

- `python -m pytest tests/test_log_service.py tests/test_strategy_library_catalog.py tests/test_library_regressions.py -q`
- `cd frontend && npm run typecheck`
- `cd frontend && npm run build`

## 进度记录

- 2026-04-25：已完成相关代码、现有文档与测试结构梳理。
- 2026-04-25：已新增 `web/log_service.py`，默认写入 `web/data/logs/web-YYYYMMDD.jsonl`，支持日志文件列表、tail、字段截断与敏感字段脱敏。
- 2026-04-25：已新增 `GET /api/logs`、`GET /api/logs/tail`、`POST /api/logs/client`，并对日志文件名做白名单校验。
- 2026-04-25：已接入 Flask API 错误、未捕获异常、回测启动、批量任务开始 / 结束、单策略开始 / 结束 / 失败、导出异常日志。
- 2026-04-25：已在 Vue 目录页新增“日志服务”面板，策略卡片失败提示中新增“查看最近日志”入口。
- 2026-04-25：已同步 `web/docs/README.md` 与 `web/README.md`。

## 验证结果

- 2026-04-25：`python -m pytest tests/test_log_service.py tests/test_strategy_library_catalog.py tests/test_library_regressions.py -q` -> `54 passed`
- 2026-04-25：`npm run typecheck` -> 通过
- 2026-04-25：`npm run build` -> 通过；仍有既有 `vendor-echarts` chunk 超过 500 kB 的 Vite 警告

## 遗留事项

- 当前仅提供本地只读日志查看，不提供日志清理、检索过滤或远端采集。
- 当前日志服务记录关键事件，不记录高频 `/api/backtest/status` 成功轮询。
