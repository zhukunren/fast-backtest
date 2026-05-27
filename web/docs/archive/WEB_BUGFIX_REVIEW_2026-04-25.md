# WEB 子系统缺陷修复记录（2026-04-25）

## 背景

本轮基于“审查 WEB 子系统”的结果，优先修复会影响策略库数据正确性、前端可用性和本地服务安全默认值的问题。

## 修复范围

- 修正 `bulk_0215_rsi_reclaim` 策略库配置的错误模块路径。
- 避免策略配置与缓存元数据不匹配时继续展示陈旧缓存。
- 收紧 Flask 默认运行安全项：默认关闭 debug，CORS 改为显式配置。
- 修正目录卡片回测区间展示为配置值，而不是统一硬编码区间。
- 修正对比页单个策略净值缺失导致整页失败的问题。
- 修正收益热力图周 / 月 / 季收益遗漏区间首日涨跌的问题。
- 修正创业板指基准展示代码。
- 策略卡片在回测失败或配置校验失败时明确显示失败提示与错误原因。
- 新回测没有产出某类 JSON payload 时，自动删除同名旧缓存文件，避免继续展示上一轮结果。

## 验证计划

- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py -q`
- `npm run typecheck`
- `npm run build`

## 进度

- 2026-04-25：创建本轮修复记录，开始实施。
- 2026-04-25：已修复策略配置、缓存兼容性、安全默认值、目录日期、对比页容错、收益热力图与基准展示代码。
- 2026-04-25：追加策略卡片失败提示；后端会写入失败状态，前端会展示错误原因，并避免失败后继续读取旧净值。
- 2026-04-25：追加缓存清理修复；`net_value.json` / `trades.json` / `daily_holdings.json` 等 payload 缺失时会删除旧文件。
- 2026-04-25：验证通过 `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py -q`，结果 `51 passed`。
- 2026-04-25：验证通过 `npm run typecheck`。
- 2026-04-25：验证通过 `npm run build`；保留 Vite 对 `vendor-echarts` 大于 500 kB 的既有体积提示。
