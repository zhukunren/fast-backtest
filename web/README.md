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
