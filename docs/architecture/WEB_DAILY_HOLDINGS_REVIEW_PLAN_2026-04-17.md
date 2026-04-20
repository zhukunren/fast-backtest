# Web 每日持仓回看实施方案（2026-04-17）

## 1. 背景

当前 Web 策略库详情页已经具备：

- 净值曲线展示
- 逐笔成交 / 订单流水展示
- 十字光标、区间框选、区间回撤统计

但仍缺少“某一交易日组合/槽位到底持有哪些股票”的直观回看能力。用户在看净值波动时，无法直接回答：

- 当日持仓有哪些股票
- 这些股票分别来自哪个槽位 / 是否属于 broker 组合
- 当日收盘价、持仓市值、仓位比例分别是多少

这会削弱净值图、交易记录与仓位语义之间的联动。

## 2. 现状审查

### 2.1 已具备的后端基础

- `web/exporter.py` 已有 `build_daily_holdings_payload(artifacts)`，能从 slot-like `return_date_with_returns_dict` 构建 `daily_holdings.json`
- `web/library.py` 已会把策略库缓存写出 `daily_holdings.json`
- `web/server.py` 已暴露 `/api/library/<name>/holdings`

### 2.2 当前缺口

- 详情页前端 `web/static/library.js` 当前未请求 `/api/library/<name>/holdings`
- 详情页也没有“每日持仓回看”面板
- `build_daily_holdings_payload()` 当前字段较少，仅有：
  - `slot`
  - `code`
  - `dir`
  - `close`
  - `nv`
- 通用 `export_run()` 目前不会把 `daily_holdings.json` 写到 `web/data/<run_id>/`
- `broker` 路径虽然在 `backtest/broker/runner.py` 内维护了 `daily_position_snapshots`，但尚未挂到结果对象上给 Web 复用

## 3. 目标

本轮把“每日持仓回看”分三阶段落地：

### Phase 1：策略库详情页基础版

- 详情页新增“每日持仓回看”面板
- 前端请求 `/api/library/<name>/holdings`
- 面板默认显示当前焦点日期（跟随净值图十字光标）
- 支持上一日 / 下一日切换
- 当日空仓时明确显示“当日空仓”

### Phase 2：持仓字段扩充

- 扩充 `daily_holdings.json` 字段，至少覆盖：
  - `slot`
  - `code`
  - `name`
  - `dir`
  - `close`
  - `shares`
  - `holding_value`
  - `nv`
  - `utilization_rate`
  - `effective_position_ratio`
- slot-like 路径优先从日级 processed frame 提取这些字段
- 字段缺失时保留 `null`，不因某条路径缺字段而中断导出

### Phase 3：broker / 通用 Web 导出补齐

- `broker` 路径把 `daily_position_snapshots` 挂到结果链路
- `build_daily_holdings_payload()` 支持从 broker 日快照构建按日持仓
- `export_run()` 把 `daily_holdings.json` 写到 `web/data/<run_id>/`
- `web/data_reader.py` 增加与通用导出对齐的读取 helper

## 4. 设计口径

### 4.1 slot-like 口径

- 单条记录代表某个槽位在某个交易日收盘后的有效持仓
- `slot` 使用 `1-1` / `2-1` 等标签
- `holding_value` 优先按已有绝对持仓市值列输出；缺失时回退 `close * shares`
- 若存在风控后的 `effective_position_ratio`，前端优先显示该值作为“有效仓位”

### 4.2 broker 口径

- 单条记录代表 broker 组合在某个交易日收盘后持有的一只股票
- `slot` 固定显示为 `组合`
- `shares` / `holding_value` 直接来自 `daily_position_snapshots`
- `utilization_rate` / `effective_position_ratio` 取当日组合级净值行字段，并按行重复到持仓明细中，便于前端展示

### 4.3 UI 交互口径

- 净值图十字光标移动时，同步刷新“每日持仓回看”面板
- 点击净值图后仍保持当前焦点日期
- “上一日 / 下一日”基于净值曲线日期序列，而不是只基于有持仓的日期序列
- 若某日不在 `daily_holdings.json` 中，视为当日空仓，而不是“无数据”

## 5. 验证计划

至少补齐以下测试：

- `tests/test_web_exporter.py`
  - slot-like `daily_holdings.json` 写出
  - broker `daily_holdings.json` 写出
- `web/tests/test_library_regressions.py`
  - 每日持仓 payload 字段缺失时的兼容性
  - 策略库缓存继续写出 `daily_holdings.json`
- `web/tests/test_strategy_library_catalog.py`
  - 静态前端资源包含每日持仓回看入口文案 / API 调用

## 6. 实施记录

### Round 1：方案落地

- 状态：completed
- 日期：2026-04-17
- 完成内容：
  - 审查 Web 策略库、导出链路与 broker 日快照能力
  - 明确三阶段落地范围、字段口径与交互语义
- 待执行：
  - Phase 1/2 前端 + slot-like 字段扩充
  - Phase 3 broker / 通用导出补齐

### Round 2：策略库详情页接入 + slot-like 字段扩充

- 状态：completed
- 日期：2026-04-17
- 完成内容：
  - `web/static/library.js` 详情页新增“每日持仓回看”面板，并接入 `/api/library/<name>/holdings`
  - 面板默认跟随净值图十字光标刷新，并支持上一日 / 下一日切换
  - `web/exporter.py` 的 slot-like `daily_holdings` payload 扩充为：
    - `slot`
    - `code`
    - `name`
    - `dir`
    - `close`
    - `shares`
    - `holding_value`
    - `nv`
    - `utilization_rate`
    - `effective_position_ratio`
  - `web/library.py` 的兼容导出 `_export_daily_holdings()` 同步到新字段口径
- 验证：
  - `python -m pytest tests\\test_web_exporter.py web\\tests\\test_library_regressions.py web\\tests\\test_strategy_library_catalog.py -q`
  - 结果：`35 passed`
- 待执行：
  - Phase 3 broker 快照复用与通用 `web/data/<run_id>/daily_holdings.json` 写出

### Round 3：broker 快照复用 + 通用导出补齐

- 状态：completed
- 日期：2026-04-17
- 完成内容：
  - `backtest/broker/runner.py` 将 `daily_position_snapshots` 挂到 `merged_df.attrs`
  - `web/exporter.py` 新增 broker 日持仓 payload fallback，并让 `export_run()` 同步写出 `web/data/<run_id>/daily_holdings.json`
  - `web/data_reader.py` 增加 `get_strategy_daily_holdings()`，与通用 Web 导出保持一致
  - 补充 `tests/test_web_data_reader.py`，覆盖 Web 导出 `daily_holdings.json` 的读取链路
- 验证：
  - `python -m pytest ..\\tests\\test_web_exporter.py ..\\tests\\test_web_data_reader.py tests\\test_library_regressions.py tests\\test_strategy_library_catalog.py -q`
  - 结果：`40 passed`
  - `python -m pytest ..\\tests\\test_documentation_contracts.py -q`
  - 结果：`3 passed`

### Round 4：历史表 + 搜索筛选 + 焦点日导出

- 状态：completed
- 日期：2026-04-17
- 完成内容：
  - `web/static/library.js` 在“每日持仓回看”面板下新增“按日持仓历史表”
  - 历史表支持按日期 / 槽位 / 方向 / 股票代码 / 名称搜索筛选
  - 详情页新增“导出 CSV / 导出 Excel”按钮，导出当前焦点日持仓
  - `web/templates/index.html` 补充历史表与筛选控件样式
  - `web/tests/test_strategy_library_catalog.py` 补充静态资源断言，覆盖历史表与导出按钮入口
- 验证：
  - `python -m pytest ..\\tests\\test_web_exporter.py ..\\tests\\test_web_data_reader.py tests\\test_library_regressions.py tests\\test_strategy_library_catalog.py -q`
  - 结果：`40 passed`
  - `python -m pytest ..\\tests\\test_documentation_contracts.py -q`
  - 结果：`3 passed`

### Round 5：券商式日级账户摘要 + 指定日期查看

- 状态：completed
- 日期：2026-04-17
- 完成内容：
  - `web/exporter.py` 的 `daily_holdings.json` 从纯按日持仓映射扩展为：
    - `dates`
    - `holdings_by_date`
    - `summary_by_date`
  - `summary_by_date` 增加券商式日级账户摘要字段：
    - `net_value`
    - `asset`
    - `cash`
    - `position_value`
    - `cum_pnl`
    - `daily_pnl`
    - `daily_return`
    - `holding_count`
  - `web/static/library.js` 在详情页新增“账户摘要”卡片区与日期下拉，支持直接指定日期查看净值 / 资产 / 盈亏 / 持仓
  - 前端继续兼容旧版纯 `{"YYYY-MM-DD": [...]}` 缓存结构，避免老缓存直接失效
  - `web/library.py` 的兼容导出 `_export_daily_holdings()` 同步切到新 payload 口径
- 验证：
  - `node -e "new Function(require('fs').readFileSync('static/library.js','utf8'))"`
  - `python -m pytest ..\\tests\\test_web_exporter.py ..\\tests\\test_web_data_reader.py tests\\test_library_regressions.py tests\\test_strategy_library_catalog.py -q`
  - 结果：`40 passed`
  - `python -m pytest ..\\tests\\test_documentation_contracts.py -q`
  - 结果：`3 passed`

### Round 6：成本价 + 浮动盈亏 + 已实现盈亏

- 状态：completed
- 日期：2026-04-17
- 完成内容：
  - `web/exporter.py` 的 `holdings_by_date[*]` 新增：
    - `cost_price`
    - `cost_value`
    - `unrealized_pnl`
    - `unrealized_pnl_pct`
  - `web/exporter.py` 的 `summary_by_date[*]` 新增：
    - `realized_pnl`
    - `unrealized_pnl`
  - 成本与已实现盈亏口径改为：
    - `broker` / `slot_broker` 优先基于 `portfolio_fills_df` + `risk_fills_df` 重建持仓成本与累计已实现盈亏
    - slot-like 无 fills 时回退使用日级 processed frame 中的 `buy_price` 近似成本价
    - 前端继续兼容旧缓存；若仅有旧版持仓明细而没有 `summary_by_date`，则至少可按行聚合浮动盈亏
  - `web/static/library.js` 的账户摘要、当前焦点日持仓表、按日持仓历史表与 CSV / Excel 导出同步展示：
    - 成本价
    - 成本市值
    - 浮动盈亏
    - 浮动盈亏比
    - 已实现盈亏
  - 修正增强阶段对 `shares` 的回填逻辑：当行级持仓是按风险比例缩放后的暴露时，不再把原始股数错误回填到展示层
- 验证：
  - `node -e "new Function(require('fs').readFileSync('web/static/library.js','utf8'))"`
  - `python -m pytest tests\\test_web_exporter.py tests\\test_web_data_reader.py web\\tests\\test_library_regressions.py web\\tests\\test_strategy_library_catalog.py -q`
  - 结果：`41 passed`
  - `python -m pytest tests\\test_documentation_contracts.py -q`
  - 结果：`3 passed`

### Round 7：当日成交 / 调仓摘要 + 股票/槽位汇总视图

- 状态：completed
- 日期：2026-04-17
- 完成内容：
  - `web/static/library.js` 在“每日持仓回看”面板中新增“当日成交 / 调仓摘要”区块：
    - 基于已有 `trades.json.execution_records` 按焦点日过滤
    - 展示记录数、买入记录、卖出记录、风控/调仓记录、净资金变动、交易成本
    - 下方附同日逐笔成交 / 调仓表，便于与总账单对照
  - `web/static/library.js` 为“当日持仓”新增三种视图切换：
    - `原始明细`
    - `按股票汇总`
    - `按槽位汇总`
  - 聚合口径约定：
    - 股票汇总按 `code` 聚合，展示涉及组合、合计仓位、成本/市值/浮盈
    - 槽位汇总按 `slot` 聚合，展示持仓只数、股票列表、净值、合计仓位
    - 当前焦点日 CSV / Excel 导出改为跟随当前视图，文件名追加 `detail / stock / slot` 后缀
  - `web/templates/index.html` 补充当日成交摘要表的样式与说明展示
- 验证：
  - `node -e "new Function(require('fs').readFileSync('web/static/library.js','utf8'))"`
  - `python -m pytest tests\\test_web_exporter.py tests\\test_web_data_reader.py web\\tests\\test_library_regressions.py web\\tests\\test_strategy_library_catalog.py -q`
  - 结果：`41 passed`

### Round 8：旧缓存默认焦点日空值修复

- 状态：completed
- 日期：2026-04-17
- 完成内容：
  - 定位到空值根因：当前策略库中的 `daily_holdings.json` 仍大多是旧版 `{"YYYY-MM-DD": [...]}` 缓存，只覆盖“有持仓的日期”；详情页初始焦点日却总落在净值曲线最后一天，导致页面一打开就显示空仓/空值
  - `web/static/library.js` 新增 `resolveInitialHoldingsFocusDate()`：
    - 当当前焦点日不在持仓缓存日期中时，自动回落到最近一个有持仓数据的交易日
    - 若该日期也在净值曲线中，则同步把十字光标移动到该交易日，保证图表与持仓面板一致
  - `setDetailRange()` 不再强制把十字光标重置到净值曲线最后一天，改为优先保持当前焦点日，避免切换近20日 / 近60日 / 全区间后又重新掉回空值
  - `web/README.md` 补充旧缓存兼容下的默认焦点日语义说明
- 验证：
  - `node -e "new Function(require('fs').readFileSync('web/static/library.js','utf8'))"`
  - `python -m pytest tests\\test_web_exporter.py tests\\test_web_data_reader.py web\\tests\\test_library_regressions.py web\\tests\\test_strategy_library_catalog.py -q`
  - 结果：`41 passed`

### Round 9：十字光标摘要卡移除后的持仓联动修复

- 状态：completed
- 日期：2026-04-17
- 完成内容：
  - 定位到“每日持仓回看始终在加载状态”的真实根因：
    - 之前按需求移除了净值图的游标摘要卡 DOM（`crosshair-stats`）
    - 但 `updateCrosshairStats()` 仍然先检查这些 DOM 是否存在，再决定是否调用 `syncDailyHoldingsToIndex()`
    - 结果是：游标卡 DOM 不存在时函数直接 `return`，每日持仓面板永远收不到焦点日同步，因此一直停留在初始加载态
  - 修复方式：
    - 在 `web/static/library.js` 中把 `syncDailyHoldingsToIndex(safeIndex)` 前移到 DOM 缺失判断之前
    - 让“净值图 -> 焦点日 -> 每日持仓回看”的联动不再依赖已移除的游标卡组件
  - 实测策略 `codex_focus_medium_frontier_ge2` 页面已能正常显示焦点日 `2025-12-25` 的持仓表，不再停留在加载状态
- 验证：
  - `node -e "new Function(require('fs').readFileSync('web/static/library.js','utf8'))"`
  - `python -m pytest tests\\test_web_exporter.py tests\\test_web_data_reader.py web\\tests\\test_library_regressions.py web\\tests\\test_strategy_library_catalog.py tests\\test_documentation_contracts.py -q`
  - 结果：`44 passed`

### Round 10：旧缓存自动重建 + 摘要卡错误归零修复

- 状态：completed
- 日期：2026-04-17
- 完成内容：
  - 定位到剩余 BUG 的根因：
    - 很多策略目录里的 `cache/daily_holdings.json` 仍是旧版纯 `{date: rows}` 结构，只保留 `slot/code/dir/close/nv`
    - 缺少 `holding_value / cost_price / cost_value / unrealized_pnl / effective_position_ratio / summary_by_date`
    - 前端 `getDailyHoldingSummaryForDate()` 在旧缓存下会把缺失字段直接聚合成 `0`，导致账户摘要卡误显示为 0
  - `web/library.py`
    - 新增旧缓存兼容重建链路：当 `daily_holdings.json` 仍是旧结构时，优先结合
      - `cache/positions.json`
      - `net_value_unique_date/merged_net_value_with_sum.csv`
      - `net_value_unique_date/portfolio_fills.csv`
      自动重建新版 `daily_holdings` payload
    - 重建口径改为“日终持仓 + 日级账户摘要”：
      - 持仓明细来自 `positions.json` 的正仓位记录
      - 股数 / 成本 / 浮盈来自 `portfolio_fills.csv` 成本快照
      - 资产 / 现金 / 持仓市值 / 日收益来自 `merged_net_value_with_sum.csv`
    - 成功重建后会回写新版 `cache/daily_holdings.json`，避免后续重复走旧缓存
  - `web/exporter.py`
    - broker-style 日快照现支持从单条 position item 读取 `slot / direction / net_value / utilization_rate / effective_position_ratio / holding_value`
    - 持仓成本回填逻辑新增“按 code 唯一匹配” fallback，兼容历史 `portfolio_fills.csv` 没有 `slot_id` 的 legacy 缓存
  - `web/static/library.js`
    - 修正旧缓存 fallback：当行里根本没有 `holding_value` / `unrealized_pnl` 时，不再把摘要卡聚合为 `0`
    - 无法重建的字段保持 `null`，避免继续误导用户
- 验证：
  - `node -e "new Function(require('fs').readFileSync('static/library.js','utf8'))"`
  - `python -m pytest tests\\test_library_regressions.py tests\\test_strategy_library_catalog.py ..\\tests\\test_web_exporter.py ..\\tests\\test_web_data_reader.py ..\\tests\\test_documentation_contracts.py -q`
  - 结果：`45 passed`

### Round 11：取消旧版兼容 + 初始焦点日收口

- 状态：completed
- 日期：2026-04-17
  - 完成内容：
    - 按最新口径收口“每日持仓回看”：
      - 不再兼容旧版 `daily_holdings.json` 根级 `{date: rows}` 结构
      - `web/library.py` / `web/data_reader.py` 仅接受新版 `dates + holdings_by_date + summary_by_date` payload；旧结构直接视为无效
      - 删除旧缓存自动重建与前端按旧结构聚合摘要的兼容分支，避免继续引入歧义
  - 保留并加强当前真实问题修复：
    - 当净值曲线最后一个交易日已经空仓时，详情页初始化会优先回落到最近一个仍有持仓的交易日
    - 避免“当日持仓”面板一打开就始终为空
  - 回归测试同步切换到新口径：
      - 删除旧缓存自动重建测试
      - 新增“旧 payload / 缺失 dates 字段直接拒绝”的回归测试
- 验证：
  - `node -e "new Function(require('fs').readFileSync('static/library.js','utf8'))"`
  - `python -m pytest tests\\test_library_regressions.py tests\\test_strategy_library_catalog.py ..\\tests\\test_web_exporter.py ..\\tests\\test_web_data_reader.py ..\\tests\\test_documentation_contracts.py -q`
  - 结果：`45 passed`

### Round 12：修复策略库持仓导出失败 + 过滤零持仓过渡行

- 状态：completed
- 日期：2026-04-17
- 完成内容：
  - 修复 `slot_like` 每日持仓导出失败：
    - `web/exporter.py` 在拼接槽位日级 frame 前清空 `DataFrame.attrs`
    - 避免 pandas 在 `pd.concat(...)` 时比较 `slot_fills_df` / `slot_orders_df` 这类嵌套 `DataFrame attrs`，触发
      `Can only compare identically-labeled (both index and columns) DataFrame objects`
  - 修复“当日持仓始终为空/定位不准”的另一根因：
    - 持仓 payload 不再把 `shares=0` 且 `holding_value=0` 的买入/卖出过渡行当作“当日持仓”
    - 这样最终空仓日不会再被误判成“仍有持仓”，详情页会自动回落到最后一个真实有持仓的交易日
  - 重新刷新策略库缓存：
    - `bulk_0215_rsi_reclaim` 已重新回测并生成新版 `daily_holdings.json`
    - `/api/library/bulk_0215_rsi_reclaim/holdings` 已恢复返回 200
- 回归：
  - 新增 `tests/test_web_exporter.py` 回归：
    - 覆盖“frame attrs 含 DataFrame 时仍可正常导出”
    - 覆盖“零持仓过渡行不会进入 holdings_by_date”
- 验证：
  - `python -m pytest tests\\test_web_exporter.py tests\\test_web_data_reader.py web\\tests\\test_library_regressions.py web\\tests\\test_strategy_library_catalog.py tests\\test_documentation_contracts.py -q`
  - 结果：`49 passed`
  - API 抽查：
    - `bulk_0215_rsi_reclaim`：最后一个真实非空持仓日已回落到 `2026-03-20`
    - `codex_focus_medium_frontier_ge2`：最后一个真实非空持仓日为 `2025-12-24`

### Round 13：批量刷新策略库缓存 + 前端明确提示重回测

- 状态：completed
- 日期：2026-04-17
- 完成内容：
  - 批量刷新当前策略库持仓缓存：
    - 对 `web/strategy_library/` 下现有策略执行统一回测刷新
    - 当前目录内的 `bulk_0215_rsi_reclaim`、`codex_focus_medium_frontier_ge2` 均已生成/保留新版 `daily_holdings.json`
  - 前端详情页补充无效缓存提示：
    - `web/static/library.js` 新增 holdings 专用拉取 helper
    - 当 `/api/library/<name>/holdings` 返回 404 时，不再只显示“暂无每日持仓数据”
    - 改为明确提示：`每日持仓缓存缺失或无效，请重新回测该策略以生成新版持仓缓存。`
    - 同步作用到：
      - 每日持仓主说明
      - 账户摘要区域
      - 当日成交 / 调仓摘要区域
      - 当日持仓表
      - 按日持仓历史表
- 回归：
  - 更新 `web/tests/test_strategy_library_catalog.py` 静态断言，覆盖：
    - `fetchHoldingsPayload(name)`
    - 前端无效缓存提示文案
- 验证：
  - `python -m pytest tests\\test_web_exporter.py web\\tests\\test_library_regressions.py web\\tests\\test_strategy_library_catalog.py tests\\test_web_data_reader.py tests\\test_documentation_contracts.py -q`
  - 结果：`49 passed`
  - API 抽查：
    - `bulk_0215_rsi_reclaim`：`/api/library/bulk_0215_rsi_reclaim/holdings` 返回 `200`
    - `codex_focus_medium_frontier_ge2`：`/api/library/codex_focus_medium_frontier_ge2/holdings` 返回 `200`

### Round 14：修复风控缩放日期的股数空值

- 状态：completed
- 日期：2026-04-17
- 完成内容：
  - 修复 `daily_holdings.json` 在风控缩放日期 `shares` 为空的问题：
    - 之前当 `utilization_rate_raw != effective_position_ratio` 时，导出链路会主动清空原始股数，避免与缩放后的 `holding_value` 不一致
    - 现改为在写出持仓行时，用 `holding_value / close` 回填“有效持仓股数”，从而保持：
      - 页面股数字段不再空白
      - 股数与当前展示的持仓市值保持一致
  - 重新刷新受影响策略缓存：
    - `codex_focus_medium_frontier_ge2`
    - `bulk_0215_rsi_reclaim`
- 回归：
  - 更新 `tests/test_web_exporter.py`
    - 原有缩放场景断言改为校验回填后的股数
    - 新增风控缩放场景的股数回填测试
- 验证：
  - `python -m pytest tests\\test_web_exporter.py -q`
  - `python -m pytest tests\\test_web_exporter.py web\\tests\\test_library_regressions.py web\\tests\\test_strategy_library_catalog.py tests\\test_web_data_reader.py tests\\test_documentation_contracts.py -q`
  - 缓存抽查：
    - `web/strategy_library/codex_focus_medium_frontier_ge2/cache/daily_holdings.json` 中 `shares=None` 的日期已清零

### Round 15：拆分有效股数 / 原始股数并补风控缩放标签

- 状态：completed
- 日期：2026-04-17
- 完成内容：
  - `web/exporter.py`
    - `daily_holdings.json` 的持仓行新增：
      - `original_shares`
      - `shares_scaled`
    - `shares` 收口为前端展示用“有效持仓股数”
    - `original_shares` 收口为风控缩放前的原始股数
    - `shares_scaled` 表示该行是否经过风控缩放
    - slot-like / broker 两条导出链路均已同步写出这三个股数字段语义
  - `web/static/library.js`
    - 当前焦点日持仓表、按股票汇总、按槽位汇总、按日持仓历史表统一把“股数”拆分为：
      - `有效股数`
      - `原始股数`
    - 当 `shares_scaled=true` 时，在“有效股数”旁显示 `风控缩放` 标签
    - 当前焦点日 CSV / Excel 导出同步新增：
      - `有效股数`
      - `原始股数`
      - `股数说明`
  - 文档同步更新：
    - `web/README.md`
    - `README.md`
    - `docs/README.md`
    - `docs/architecture/README.md`
- 回归：
  - 更新 `tests/test_web_exporter.py`
  - 更新 `tests/test_web_data_reader.py`
  - 更新 `web/tests/test_library_regressions.py`
  - 更新 `web/tests/test_strategy_library_catalog.py`

### Round 16：缩放标签样式强化 + 股数标签判定一致性审查

- 状态：completed
- 日期：2026-04-17
- 审查结论：
  - 已重新抽查 `web/exporter.py`、`web/static/library.js`、`web/templates/index.html` 与当前策略库缓存
  - 策略库现有 `daily_holdings.json` 未发现以下异常：
    - `shares_scaled=true` 但 `shares/original_shares` 缺失
    - `shares_scaled=false` 但 `shares != original_shares`
    - `shares_scaled=true` 但 `shares == original_shares`
  - 发现一个前端展示层一致性问题：
    - 导出时的 `股数说明` 已通过 `holdingSharesScaled(row)` 同时支持“显式 flag + 股数差异”两种判定
    - 但表格里的 `风控缩放` 标签之前只依赖原始 `shares_scaled` 字段，判定口径不够统一
- 完成内容：
  - `web/static/library.js`
    - `renderHoldingSharesCell(...)` 改为统一走 `holdingSharesScaled(row)`，让页面标签与导出口径保持一致
  - `web/templates/index.html`
    - 为 `风控缩放` 增加专用样式 `.trade-tag.shares-scaled`
    - 新增 `.holding-shares-inline`，优化数字与标签的间距、换行与视觉层级
  - `web/tests/test_strategy_library_catalog.py`
    - 补充静态断言，覆盖新函数签名与专用样式类名

### Round 17：每日持仓摘要去重 + 策略库缓存安全加固

- 状态：completed
- 日期：2026-04-17
- 审查结论：
  - `slot_like` / `slot_broker` 的日级 processed frame 在换仓日会出现“同一槽位、同一交易日、多行过渡记录”
  - 旧实现按行累加 `equity/cash/position_value`，会把同一槽位当日权益重复累计到 `summary_by_date`
  - `web/library.py` 另有三个真实工程问题需要一并收口：
    - `_resolve_module_file()` 未限制模块路径，可被 `..`/斜杠/私有段污染
    - `get_progress()` 仅做浅拷贝，外部拿到的 `results` 快照会继续漂移
    - `_export_cache()` 多文件逐个直写，异常中断时可能留下半成品缓存
- 完成内容：
  - `web/exporter.py`
    - 新增 `_slot_like_terminal_rows(...)`
    - `summary_by_date` 聚合前先按“每槽位每日最后一行”收口，只让单个槽位在单个交易日计入一次账户摘要
    - 补充回归用例，覆盖“同日卖空过渡行 + 候补买入行”不会把 `asset/cash/position_value` 重复累加
  - `web/library.py`
    - `get_progress()` 改为返回深拷贝快照，避免前端/调用方读到会继续变化的 `results`
    - `_resolve_module_file()` 增加非法段、私有段、路径穿越与 root containment 校验
    - 新增 `_write_json_atomic(...)`，策略库缓存的 `meta/net_value/trades/daily_holdings/positions/position_changes` 全部切到原子替换写法
    - 后台批量回测写入 `results` 时同步复制结果对象，避免共享引用继续外泄
  - 回归测试：
    - `tests/test_web_exporter.py`
    - `web/tests/test_library_regressions.py`
    - 新增覆盖：
      - 日级摘要单槽位去重
      - 路径解析拒绝 traversal / 私有模块
    - 进度快照深拷贝隔离
    - 原子写入 helper 清理临时文件
    - `_export_cache()` 统一走原子写入 helper

### Round 18：普通/专业模式分层 + 降低普通用户认知负担

- 状态：completed
- 日期：2026-04-20
- 设计目标：
  - 普通用户打开详情页后，第一屏先回答 4 个问题：
    - 今天赚了还是亏了
    - 现在持有哪些股票
    - 哪些股票在赚钱/亏钱
    - 今天有没有买卖/调仓
  - 在不删掉专业能力的前提下，把高阶字段、历史表和导出降到 `专业模式`
- 完成内容：
  - `web/static/library.js`
    - 新增 `普通模式 / 专业模式` 切换，默认进入 `普通模式`
    - 默认持仓视图从 `原始明细` 改为 `按股票汇总`
    - 普通模式下：
      - 账户摘要精简为 4 张卡片：`总资产 / 今日盈亏 / 持仓盈亏 / 今日成交`
      - 当日持仓表精简为：`股票 / 当前股数 / 持仓市值 / 浮动盈亏 / 盈亏比例`
      - 自动隐藏导出按钮、成交/调仓摘要区、按日历史表和专业视图切换按钮
    - 专业模式下保留原有完整能力：
      - 完整账户摘要
      - 成交 / 调仓摘要
      - 原始明细 / 按股票汇总 / 按槽位汇总
      - 历史表与导出
    - 股票名旁新增该股即时盈亏标签：`盈利 / 亏损 / 持平`
    - `按股票汇总` 默认按浮动盈亏从低到高排序，让亏损股更容易被优先发现
    - 专业模式摘要卡中的 `realized_pnl` 展示文案收口为 `已卖出收益`
  - `web/templates/index.html`
    - 新增普通模式精简摘要所需样式
    - 新增股票名 + 盈亏标签的列表/行内样式
  - 文档同步：
    - `web/README.md`
    - `docs/README.md`
    - `docs/architecture/README.md`
- 验证：
  - `node -e "new Function(require('fs').readFileSync('static/library.js','utf8'))"`
  - `python -m pytest web\\tests\\test_strategy_library_catalog.py -q`
  - `python -m pytest tests\\test_documentation_contracts.py -q`

### Round 19：每日持仓回看补当日交易记录 + 风控加减仓并入买卖统计

- 状态：completed
- 日期：2026-04-20
- 完成内容：
  - `web/static/library.js`
    - `每日持仓回看` 中的当日交易记录区在普通模式下不再隐藏，保证默认就能看到“今天到底买了什么、卖了什么”
    - 新增 `normalizeHoldingsTradeDirection(...)` 与 `holdingsTradeDirectionLabel(...)`
    - 风控 `减仓` 统一按 `卖出` 计入当日统计，并在表格中显示为 `卖出（风控减仓）`
    - 风控 `加仓 / 恢复` 统一按 `买入` 计入当日统计，并在表格中显示为 `买入（风控加仓）` / `买入（风控恢复）`
    - 普通模式摘要卡里的 `今日成交` 文案同步收口为 `今日交易`
  - 文档同步：
    - `web/README.md`
- 验证：
  - `node -e "new Function(require('fs').readFileSync('static/library.js','utf8'))"`
  - `python -m pytest web\\tests\\test_strategy_library_catalog.py -q`
