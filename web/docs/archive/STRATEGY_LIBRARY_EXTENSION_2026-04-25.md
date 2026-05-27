# 策略库扩展实施记录（2026-04-25）

本轮采纳三项扩展建议：研究分析能力、数据导出与报告、工程与治理。

## 实施范围

- 后端新增策略研究分析能力：基于本地 `net_value.json`、`trades.json`、`daily_holdings.json` 计算样本质量、年度 / 季度 / 月度表现、交易盈亏画像、诊断标签与研究评分。
- 后端新增数据导出与报告：提供策略库目录 CSV / JSON 导出，以及单策略 Markdown 报告。
- 后端新增治理接口：提供策略库健康检查 API，统一暴露配置、模块路径和缓存状态。
- Vue 前端新增入口：目录页展示健康治理摘要与导出入口；详情页展示研究分析面板与 Markdown 报告入口。

## 新增 API

- `GET /api/library/health`
  - 返回策略库健康概览和逐策略治理状态。
- `GET /api/library/export?format=csv|json`
  - 导出策略目录；CSV 适合表格分析，JSON 同时包含 catalog 与 health。
- `GET /api/library/<name>/analysis`
  - 返回单策略研究分析结果。
- `GET /api/library/<name>/report`
  - 返回单策略 Markdown 报告；`?format=json` 返回 `{ content }`。

## 验证计划

- 后端回归：`python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py tests/test_log_service.py -q`
- 健康工具：`python tools/check_strategy_library_health.py`
- 缓存清理 dry-run：`python tools/clean_invalid_library_cache.py`
- 前端构建：`cd frontend && npm run build`

## 当前状态

- 已实现后端分析、导出、报告与健康治理函数。
- 已接入 Flask API。
- 已接入 Vue 目录页和详情页。
- 已补充回归测试覆盖核心 API 与报告导出。
- 策略源码与配置根目录统一为 `web/strategy_library/`，Web 子系统不再从主项目 `output/library/` 读取策略库。
- 市场状态切片已前移到主回测产物导出阶段，生成 `market_state.json`；Web 研究分析优先读取缓存，缺失时再兼容性现算。

## 验证结果

- `python -m py_compile library.py server.py`：通过
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py tests/test_log_service.py -q`：60 passed
- `python tools/check_strategy_library_health.py`：全部策略 ok，当前仅 `bulk_0312_rsi_reclaim` 有有效缓存，其余为 missing
- `python tools/clean_invalid_library_cache.py`：未发现无效缓存
- `cd frontend && npm run build`：通过；保留既有 ECharts chunk 体积提示

## 口径修复补充

- 衍生指标统一先按交易日排序、按日期去重，再计算年化收益、夏普比率、Calmar 和月度收益。
- 年化收益改为使用净值区间数 `len(points) - 1`，不再把首个净值点误当作收益区间。
- Calmar 改为从净值曲线兜底推导 drawdown，缺少 `drawdown` 字段时仍可计算。
- 收益热力图输入统一按日期升序排序、同日保留最后值，避免缓存顺序异常导致周/月/季收益错位。
