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
  cache/
    meta.json
    net_value.json
    trades.json
    daily_holdings.json
```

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
```
