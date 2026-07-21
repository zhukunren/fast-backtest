# Web 策略库

`web/` 是主项目的策略库界面。前端以策略首页和回测详情页为主：
首页集中浏览、筛选和回测策略，详情页查看完整回测结果并执行单策略重跑或导出。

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
    web_cache/artifact_generations/v1-schema-v2/
      current.json
      .staging/<generation_id>/
      generations/<generation_id>/
        manifest.json
        READY.json
        cache/
          meta.json
          net_value.json
          market_state.json
          trades.json
          daily_holdings.json
          positions.json
          position_changes.json
```

`strategy.py` 是策略库内的权威源码。`config.ini` 应指向本目录策略文件或明确的 V1 策略模块。
缓存 reader 只接受 `current.json` 指向且通过 manifest、READY、schema、大小和 SHA-256
校验的 generation，不回退读取旧平面 `cache/`。失败回测也会原子发布仅含失败
`meta.json` 的 generation，从而隐藏过期成功结果。

缓存检查、回切和全量重建：

```powershell
python web/tools/manage_cache_generations.py list
python web/tools/manage_cache_generations.py inspect <strategy-name>
python web/tools/manage_cache_generations.py activate <strategy-name> <generation-id>
python web/tools/rebuild_cache_generations.py --archive-flat --report output/tools/web_cache_rebuild/final.json
python web/tools/check_strategy_library_health.py --strict --json
```

`archive-flat` 和 `--archive-flat` 只把旧 `cache/` 移到策略目录下的
`cache_archive/schema-v1/<archive-id>/`，不会把旧格式转换成新结果。

## 前端

Vue 3 前端位于 `web/frontend/`：

- `/`：策略列表、搜索、来源/状态筛选、排序、单策略与全部策略回测。
- `/strategy/<name>`：指标、净值、收益分析、持仓、成交明细、重跑和导出。
- `/admin`：上传策略、删除策略、启动行情更新和查看行情更新任务状态。

首页通过轻量区间弹窗发起回测，并在运行期间显示统一进度；管理后台提供本地策略库维护入口。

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
- `GET /api/library/<name>/detail`
- `GET /api/library/<name>/net_value`
- `GET /api/library/<name>/trades`
- `GET /api/library/<name>/holdings`
- `GET /api/library/<name>/position_changes`
- `GET /api/library/<name>/market_states`
- `GET /api/library/<name>/review`
- `GET /api/compare/enhanced?names=a,b`
- `POST /api/backtest/run`
- `GET /api/backtest/status`
- `POST /api/admin/strategies/upload`
- `DELETE /api/admin/strategies/<name>`
- `POST /api/admin/market_update/run`
- `GET /api/admin/market_update/status`

管理接口默认不包含登录鉴权，适用于本机或受信网络内的 Web 服务。

## 本地数据

- Web 日志默认写入 `web/data/logs/`。
- 前端构建产物在 `web/frontend/dist/`。
- 策略回测缓存写入各策略目录的 `web_cache/artifact_generations/`。
- 全量重建报告默认写入 `output/tools/web_cache_rebuild/`。
