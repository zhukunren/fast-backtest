# Web 策略库

`web/` 提供一个面向策略目录的 Flask 面板，用于浏览、回测和对比策略。

当前状态：独立 Web 策略库子系统。仓库瘦身边界见 `docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md`；策略库 Web 功能和前端迁移细节只在 `web/README.md` 与 `web/docs/` 维护，不再扩写根 README。

## 文档

`web/` 子系统专属文档统一放在：

```text
web/docs/
```

文档索引见：

```text
web/docs/README.md
```

当前已新增：

- `web/docs/WORKFLOW_RULES.md`：文档先行规则
- `web/docs/CODEX_TERMINAL_BRIDGE_PLAN_2026-05-26.md`：当前 Codex 终端桥接实施记录
- `web/docs/archive/`：Vue 3 迁移、日志服务、策略库扩展与历史修复记录

## 启动

```powershell
python -m web
```

或：

```powershell
python web/server.py
```

默认地址：

```text
http://127.0.0.1:5000
```

## Vue 3 前端骨架

`web/frontend/` 已建立 Vue 3 + TypeScript + Vite 渐进迁移骨架。

说明：

- Flask 默认入口现优先加载 Vue 构建产物
- Vue 工程当前已进入 Phase 4
- 已承载迁移期列表页、详情页、对比页主要能力
- 缺少 Vue 构建产物时，会自动回落旧版页面
- 开发模式下会把 `/api/*` 代理到 Flask 服务

启动方式：

```powershell
python -m web
cd web/frontend
npm install
npm run dev
```

如需让 Flask 路由直接接入 Vite 开发服务器，可额外设置：

```powershell
$env:WEB_VUE_DEV_SERVER='http://127.0.0.1:5173'
python -m web
```

安全默认值：

- `WEB_DEBUG` 默认关闭；本地调试需要时可显式设置 `$env:WEB_DEBUG='1'`
- API 默认不启用跨域；如确需允许指定来源访问，可设置 `$env:WEB_CORS_ORIGINS='http://127.0.0.1:5173'`

日志服务：

- 默认写入 `web/data/logs/web-YYYYMMDD.jsonl`，该目录属于本地运行数据，不应提交
- 可通过 `$env:WEB_LOG_DIR='D:\path\to\logs'` 覆盖日志目录
- `GET /api/logs`：列出 WEB 日志文件
- `GET /api/logs/tail?lines=200`：读取最近日志事件
- `POST /api/logs/client`：允许前端上报轻量客户端事件
- Vue 目录页“日志服务”面板可直接查看最近回测与 API 错误日志；策略卡片回测失败时也提供“查看最近日志”入口

如需生成供 Flask 默认入口加载的生产前端产物：

```powershell
cd web/frontend
npm install
npm run build
```

当前 Vue 前端已覆盖：

- 列表页：
  - 对比选择
  - 回测状态轮询
  - 单策略 / 批量回测
  - 卡片级回测区间设置
- 详情页首批非图表区域：
  - 策略摘要与衍生指标
  - 每日持仓日期切换
  - 普通模式 / 专业模式切换
  - 当日账户摘要
  - 当日持仓原始明细 / 按股票汇总 / 按槽位汇总
  - 当日交易记录
  - 持仓历史表搜索 / 筛选
  - 焦点日持仓 CSV / Excel 导出
  - 完整账单展示
- 详情页图表区：
  - 净值图
  - 基准 / 超额曲线
  - 持仓热力图交易周视图（仅展示周一至周五，横轴区分年份，并带跨年分隔线）
  - 收益热力图
  - 默认按月打开收益分布
  - 0 附近使用更细的盈亏过渡色带
  - 按周 / 按月 / 按季查看收益分布
  - 按同样粒度查看超额分布
  - 近 10 日 / 近 60 日 / 全区间
  - 黑底提示卡
  - 框选与取消框选
  - 与每日持仓焦点同步
- 对比页：
  - 多策略概览卡
  - 净值对比图
  - 超额对比图
  - 多策略收益热力图对比
  - 默认按月打开收益分布
  - 按周 / 按月 / 按季查看收益分布
  - 按同样粒度查看超额分布

当前前端构建已额外做过一轮体积优化：

- 列表页入口只保留基础运行时代码
- 详情页 / 对比页改为路由级异步加载
- 图表面板改为组件级异步加载
- ECharts 改为按需注册
- 构建产物会拆分 `vendor-vue` 与 `vendor-echarts`

当前仍复用旧页面 / 旧实现的部分：

- 旧版 `static/library.js` 仍作为回滚路径保留

## Codex 终端桥接预览

`web/` 已新增 Codex CLI Web 终端桥接的第一片控制面，设计文档见：

```text
web/docs/CODEX_TERMINAL_BRIDGE_PLAN_2026-05-26.md
```

当前入口：

```text
http://127.0.0.1:5000/codex
http://127.0.0.1:5000/terminal
http://127.0.0.1:5000/strategy/<name>/codex
```

当前状态：

- 已提供 bridge / codex / workspace / transport 状态 API
- 已提供真实 Codex CLI 启动 argv 预览
- 已接入 `xterm.js + node-pty sidecar` 的真实 PTY/WebSocket 终端
- 策略详情页可进入 Codex 开发者终端，并把策略上下文写入 session workspace 的 `.codex_context.md`
- Codex workspace 中的候选策略可通过显式导入 API 复制到 `web/strategy_library/`，导入后需重新回测生成正式缓存
- 未启用 PTY/WebSocket adapter 前，不启动假交互进程

回滚方式：

- 任意页面追加 `?legacy=1` 可强制打开旧版页面
- 若未执行 `npm run build` 且未配置 `WEB_VUE_DEV_SERVER`，Flask 默认也会自动回落旧版页面


## 策略目录

策略库根目录是：

```text
web/strategy_library/
```

每个策略一个子目录：

```text
strategy_name/
  config.ini
  strategy.py
  cache/
    meta.json
    net_value.json
    market_state.json
    trades.json
    daily_holdings.json
```

其中 `strategy.py` 是策略库的权威源码；`config.ini` 只引用本目录内的本地文件，不再指向主项目 `strategies.*` 模块。策略文件与配置固定存放在 `web/strategy_library/`，不再依赖主项目 `output/library/` 运行产物目录，便于 Web 子系统独立归档、迁移与回测。

策略详情页当前已支持“每日持仓回看”：

- 默认进入 `普通模式`，聚焦 `总资产 / 今日盈亏 / 持仓盈亏 / 今日成交`
- 普通模式下默认按 `股票汇总` 展示，只保留股票、当前股数、持仓市值、浮动盈亏、盈亏比例，降低普通用户认知负担
- 可一键切换到 `专业模式`，查看完整账户摘要、当日交易记录、原始明细 / 按股票汇总 / 按槽位汇总、历史表与导出
- 跟随净值图十字光标同步查看当日持仓
- 支持直接指定交易日，查看类似券商持仓页的当日账户摘要
- 支持手动切换上一日 / 下一日
- 持仓明细现展示成本价、成本市值、浮动盈亏、浮动盈亏比
- 持仓股数现拆分为“有效股数 / 原始股数”，风控缩放后的有效股数会带 `风控缩放` 标签
- 股票名旁会直接展示该股当前是 `盈利 / 亏损 / 持平`
- 专业模式下账户摘要现区分浮动盈亏与 `已卖出收益`
- 每日持仓回看现包含指定日期的 `当日交易记录`，其中风控减仓/加仓/恢复会一并展示，并按 `卖出 / 买入` 计入当日统计
- 当日持仓支持在“原始明细 / 按股票汇总 / 按槽位汇总”之间切换，导出会跟随当前视图
- 旧版详情页中的“按股票汇总 / 按槽位汇总”现会避免重复累加共享仓位，并按聚合后的总成本 / 总股数计算股票汇总成本价
- `broker / slot_broker` 的原始明细 / 历史表仓位现按单只持仓拆分展示，不再把组合总仓位重复显示到每一行
- 支持查看“按日持仓历史表”，并按日期 / 槽位 / 方向 / 股票代码 / 名称搜索筛选
- 支持将当前焦点日持仓导出为 CSV / Excel
- 若净值曲线最后一个交易日本身已空仓，详情页会优先回落到最近一个“仍有持仓”的交易日，避免“当日持仓”面板一打开就始终为空
- 当日空仓会明确显示为空仓，而不是“无数据”
- 若 `daily_holdings.json` 缓存缺失或结构无效，详情页会明确提示“请重新回测生成新版持仓缓存”
- 如只需刷新每日持仓缓存，无需整轮重跑回测，可执行：
  - 在仓库根目录执行：`python web/tools/rebuild_daily_holdings_cache.py`
  - 在 `web/` 目录执行：`python tools/rebuild_daily_holdings_cache.py --name codex_focus_medium_frontier_ge2`
- 策略库缓存会校验 `config.ini`、本地 `strategy.py` 和关键回测参数；不匹配的旧缓存会在目录页标记为失效，不再参与排名和详情接口
- 主回测导出阶段会基于净值曲线生成 `market_state.json`，按 20 日基准趋势 / 波动切片，详情页和研究分析优先复用该缓存
- 生成市场状态切片时，终端会打印 `[MARKET_STATE]` 摘要，包含基准来源、波动切分阈值以及上涨 / 震荡 / 下跌样本日与收益
- 策略库现内置研究分析、导出与治理 API：
  - `GET /api/library/health`：查看配置、本地策略文件与缓存健康状态
  - `GET /api/library/export?format=csv|json`：导出策略目录与健康概览
  - `GET /api/library/<name>/analysis`：查看单策略样本质量、期间表现、交易画像、诊断标签与研究评分
  - `GET /api/library/<name>/report`：打开单策略 Markdown 报告；追加 `?format=json` 可返回 `{ content }`
- 策略库新增规范化 V2 分析 API，统一返回 `{ ok, data, error, meta }`：
  - `GET /api/v2/library/<name>/analysis`：返回含评分拆解与市场状态切片的研究分析
  - `GET /api/v2/library/<name>/market_states`：按基准 20 日趋势/波动切分上涨市、震荡市、下跌市与高低波动
  - `GET /api/v2/library/<name>/review`：按股票聚合持仓天数、市值、盈亏、交易次数、风控与仓位变更事件
  - `GET /api/v2/compare?names=a,b`：返回增强对比评分、相关性矩阵与等权组合曲线
- Vue 目录页已提供“策略库健康与导出”面板；详情页已提供“研究分析与报告”面板，且详情页可直接发起当前策略回测，任务完成后自动刷新详情缓存
- 如需检查策略库健康状态，可执行：
  - 在仓库根目录执行：`python web/tools/check_strategy_library_health.py`
  - 如需 CI 严格模式：`python web/tools/check_strategy_library_health.py --strict --json`
- 如需清理失效缓存，可先 dry-run，再显式删除：
  - 预览：`python web/tools/clean_invalid_library_cache.py`
  - 删除：`python web/tools/clean_invalid_library_cache.py --apply`

`daily_holdings.json` 当前已同时覆盖 slot-like 与 broker / slot_broker 通用导出口径，结构为：

- `dates`：可查看的交易日列表
- `holdings_by_date`：按日持仓明细
- `summary_by_date`：按日账户摘要（净值 / 资产 / 盈亏 / 持仓数等）

其中 `holdings_by_date[*]` 的字段为：

- `slot`：槽位标签；`broker` / `slot_broker` 组合账户统一显示为 `组合`
- `code` / `name`
- `dir`
- `close`
- `shares`
- `original_shares`
- `shares_scaled`
- `holding_value`
- `cost_price`
- `cost_value`
- `unrealized_pnl`
- `unrealized_pnl_pct`
- `nv`
- `utilization_rate`
- `effective_position_ratio`

说明：

- `shares` 表示当前页面展示的“有效持仓股数”；若 slot-like / slot_broker 持仓经过风控缩放，会按当前 `holding_value / close` 回填，避免详情页出现空值
- `original_shares` 表示风控缩放前的原始股数；未缩放时通常与 `shares` 相同
- `shares_scaled` 表示该行是否经过风控缩放；前端会在“有效股数”旁展示 `风控缩放` 标签
- 后续若在 Vue 详情页恢复“原始明细 / 按股票汇总 / 按槽位汇总”，必须沿用旧版已修正的聚合口径：
  - 股票汇总成本价 = 聚合后 `总成本 / 总股数`
  - 共享槽位仓位先按单行仓位拆分，再做股票汇总或槽位汇总
  - `broker / slot_broker` 单行仓位来自单行 `holding_value / asset`，不能把组合总仓位重复显示到每只股票

其中 `summary_by_date[*]` 的字段为：

- `net_value`
- `asset`
- `cash`
- `position_value`
- `cum_pnl`
- `daily_pnl`
- `realized_pnl`
- `unrealized_pnl`
- `daily_return`
- `holding_count`

前端展示说明：

- `summary_by_date.realized_pnl` 在专业模式摘要卡中显示为 `已卖出收益`
- 普通模式不会隐藏底层字段，只是默认折叠高阶信息，优先展示普通用户最关心的结果

`trades.json` 现同时承载两类账单 payload：

- `execution_records` / `execution_meta`：逐笔成交与风控成交
- `order_records` / `order_meta`：订单流水；当引擎产出 `portfolio_orders_df`（如 `broker` / `slot_broker`）时，详情页可切换到“订单流水”视图；若 `portfolio_orders_df.attrs["risk_orders_df"]` 存在，导出时也会一并合并，`order_meta.risk_count` 会统计风控订单数

其中订单流水当前会展示：

- `filled` / `skipped` / `rejected` 状态
- 对应 `reason`
- 委托股数、成交股数、价格、来源、价格类型与备注
- `source=risk` 的 synthetic risk orders（首版默认 `status=filled`，`reason` 优先取 `risk_reason`）

`config.ini` 至少需要：

```ini
[strategy]
module = strategy.py
```

`module` 必须是相对当前策略目录的 `.py` 文件（通常固定为 `strategy.py`）。Web 回测会在运行时解析为该目录下的绝对路径，但缓存和目录页仍记录本地逻辑模块名 `strategy.py`。

## `/api/library` 返回结构

接口现在返回 catalog 对象，而不是旧的纯数组：

```json
{
  "overview": {...},
  "filters": {
    "families": [...],
    "statuses": [...]
  },
  "items": [...]
}
```

其中 `items[*]` 会补齐：

- `title`
- `summary`
- `family` / `family_label`
- `status` / `status_label`
- `cache_status` / `cache_reason` / `cache_actual_start_time` / `cache_actual_end_time`
- `top_n`
- `portfolio_label`
- `tags`
- `source_file`
- `cum_return` / `max_drawdown` / `win_rate`

## 本地回归

当前目录下提供了一条不依赖真实策略库数据的本地测试：

```powershell
python -m pytest web/tests/test_strategy_library_catalog.py -q
python -m pytest web/tests/test_library_regressions.py -q
python -m pytest web/tests/test_log_service.py -q
```
