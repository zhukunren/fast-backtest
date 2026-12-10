# Web 文档索引

`web/README.md` 是 Web 策略库与受限维护台的当前使用和运维事实源。本目录只保留子系统规则与明确标识的
发布证据，不再把已完成实施计划列为活动文档。

## 当前规则

- 策略详情的“AI 助手”通过右下角悬浮入口打开，允许原生命令与临时工具，项目源码保持只读；会话固定历史 generation，正式诊断回测经受控 worker 写入独立目录，使用和部署边界见 `web/README.md`“AI 助手”。
- `web/docs/WORKFLOW_RULES.md` - Web 子系统修改规则。
- `web/frontend/ARCHITECTURE.md` - 当前前端入口、目录职责、History API 路由、响应式状态和 HTTP 数据流。
- `/codex` 提供鉴权后的 SDK 策略生产面板，本机账号登录、固定条件迭代、真实回测反馈和安装流程见
  `web/README.md` 的“Codex 策略生产面板”；正式缓存仍走现有两段导出。
- Web 回测采用独立任务队列和受内存预算限制的 worker 进程；同一请求内复用 RuntimeHost，保留先导出本轮
  Web 数据再发布正式缓存的两段流程。队列、取消、资源参数及同机 WSGI 约束见 `web/README.md`。
- Web 信任检查和 `SessionRequest` 共用同一份已解析配置，隔离 descriptor 在会话调用期间保持有效；
  已移除旧的 cfg/overrides 混合会话入口，迁移合同见主项目当前架构及 `tests/backtest/test_execution_entrypoints.py`。
- Web 策略库按当前 generation 展示历史回测结果；源码或配置变化不会单独使结果过期，策略对比只要求回测起止区间一致。
- `mark_to_market` 窗口末只生成估值；Web cache generation 始终从当前 `RunResult` 生成，已有 generation
  可在详情页只读比较；只有管理命令执行审计或回切，查看历史不会修改 current。
- 净值历史情景、双版本回测比较及个股 K 线成交抽屉的使用和 API 见 `web/README.md`；成交穿透绑定
  表格的 generation，行情明确使用当前本地 Panel，不宣称历史行情版本一致。
- `web/shared/`、`web/domains/factors/` 与 `web/frontend/src/app/` 已由 `server.py` 提供策略/因子只读双工作区；
  因子 evaluate、管理和交易执行仍未开放。M5 是静态股票池下的 definition-only Diagnostic 示例，边界见
  `web/README.md`。
- 因子 `config.ini` 使用 `factor_runtime.config` 的 canonical schema；catalog/detail/health 会校验配置 hash
  与当前 FactorRunResult RunContract，配置变化不会复用旧因子 generation。
- 八个页面的密度、图表顺序、中文因子状态、真实标题导航、窄屏生产指标与后台操作说明见
  `web/frontend/README.md`“页面阅读与视觉验证”；本轮浏览器证据位于 `output/tools/site_visual_refresh_20261014/`。
  使用模拟响应验证布局与交互，结果以实际报告为准，不构成真实回测、因子评价或部署成功证明。

## 发布证据

- `web/docs/PRODUCT_V1_CLEAN_RELEASE_ACCEPTANCE_2026-07-24.md` - product V1 clean release 验收结论。
- `web/docs/PRODUCT_V1_CLEAN_RELEASE_NOTES_2026-07-24.md` - 对应发布说明。

发布证据是固定日期记录，不覆盖 `docs/architecture/CURRENT_ARCHITECTURE.md` 的当前事实源地位。
更早的迁移和修复记录由 Git 保存，取回方法见 `web/docs/archive/README.md` 和
`docs/archive/README.md`。

- 当前研究交互：草稿恢复、任务跟踪、并排 AI 分析与保存研究条件见 `web/README.md`“研究操作连续性”；前端验证证据说明见 `web/frontend/README.md`。
