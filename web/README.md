# Web 策略库

`web/` 是主项目的策略库界面，用于浏览、回测和对比策略。

## 启动

```powershell
python -m web
```

默认地址：

```text
http://127.0.0.1:5000
```

## 边界

- 只服务策略库。
- 只调用主项目 V1 session facade。
- 不提供生成终端、生成服务、替代引擎接口或研究脚本入口。

## 策略目录

```text
web/strategy_library/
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

`strategy.py` 是策略库内的权威源码。`config.ini` 应指向本目录策略文件或明确的 V1 策略模块。

## 前端

Vue 3 前端位于 `web/frontend/`：

```powershell
cd web/frontend
npm install
npm run dev
```

生产构建：

```powershell
cd web/frontend
npm run build
```

Flask 开发代理：

```powershell
$env:WEB_VUE_DEV_SERVER="http://127.0.0.1:5173"
python -m web
```

## API

常用接口：

- `GET /api/library`
- `GET /api/library/<name>`
- `GET /api/library/<name>/net_value`
- `GET /api/library/<name>/trades`
- `GET /api/library/<name>/daily_holdings`
- `GET /api/library/<name>/market_states`
- `GET /api/library/<name>/review`
- `GET /api/compare/enhanced?names=a,b`
- `POST /api/backtest/run`
- `GET /api/backtest/status`

## 本地数据

- Web 日志默认写入 `web/data/logs/`。
- 前端构建产物在 `web/frontend/dist/`。
- 策略回测缓存写入各策略目录的 `cache/`。
