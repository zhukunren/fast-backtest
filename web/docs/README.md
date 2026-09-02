# Web 文档索引

`web/README.md` 是 Web 策略库与受限维护台的当前使用和运维事实源。本目录只保留子系统规则与明确标识的
发布证据，不再把已完成实施计划列为活动文档。

## 当前规则

- `web/docs/WORKFLOW_RULES.md` - Web 子系统修改规则。
- Web 策略库按当前 generation 展示历史回测结果；源码或配置变化不会单独使结果过期，策略对比只要求回测起止区间一致。
- `mark_to_market` 窗口末只生成估值；Web cache generation 始终从当前 `RunResult` 生成，已有 generation
  仅通过管理命令审计或回切。
- `web/shared/`、`web/domains/factors/` 与 `web/frontend/src/app/` 已由 `server.py` 提供策略/因子只读双工作区；
  因子 evaluate、管理和交易执行仍未开放。M5 是静态股票池下的 definition-only Diagnostic 示例，边界见
  `web/README.md`。
- 因子 `config.ini` 使用 `factor_runtime.config` 的 canonical schema；catalog/detail/health 会校验配置 hash
  与当前 FactorRunResult RunContract，配置变化不会复用旧因子 generation。

## 发布证据

- `web/docs/PRODUCT_V1_CLEAN_RELEASE_ACCEPTANCE_2026-07-24.md` - product V1 clean release 验收结论。
- `web/docs/PRODUCT_V1_CLEAN_RELEASE_NOTES_2026-07-24.md` - 对应发布说明。

发布证据是固定日期记录，不覆盖 `docs/architecture/CURRENT_ARCHITECTURE.md` 的当前事实源地位。
更早的迁移和修复记录由 Git 保存，取回方法见 `web/docs/archive/README.md` 和
`docs/archive/README.md`。
