# Web 策略库

`web/` 提供一个面向策略目录的 Flask 面板，用于浏览、回测和对比策略。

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
    trades.json
    daily_holdings.json
```

其中 `strategy.py` 是当前策略模块源码的本地镜像，便于在策略库目录内直接查看与归档。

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
- 支持查看“按日持仓历史表”，并按日期 / 槽位 / 方向 / 股票代码 / 名称搜索筛选
- 支持将当前焦点日持仓导出为 CSV / Excel
- 若净值曲线最后一个交易日本身已空仓，详情页会优先回落到最近一个“仍有持仓”的交易日，避免“当日持仓”面板一打开就始终为空
- 当日空仓会明确显示为空仓，而不是“无数据”
- 若 `daily_holdings.json` 缓存缺失或结构无效，详情页会明确提示“请重新回测生成新版持仓缓存”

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
module = strategies.builtin.breakout_20
```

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
```
