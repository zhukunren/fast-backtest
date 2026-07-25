# Web 策略库

`web/` 是主项目的策略库界面，并包含一个受限的本地维护台。前端以策略首页和回测详情页为主：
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

- 主产品面只服务策略库；维护台只执行受限策略管理和固定本地运维任务。
- 只调用主项目 V1 session facade。
- 不提供任意命令/文件写入、生成终端、生成服务、替代引擎接口或研究脚本入口。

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

`web/strategy_publication_manifest.json` 管理的 7 个 `strategy.py` 是根 `strategy_library` canonical
source 的发布快照，不是独立权威源码；5 个 Web-only 策略和后台上传策略仍由 Web 侧拥有。
`config.ini` 应指向本目录策略文件或明确的 V1 策略模块。不要手工双改 managed snapshot，使用：

```powershell
python tools/publish_web_strategy_snapshots.py
python tools/publish_web_strategy_snapshots.py --check
```

发布器只写 manifest 声明项，预检全部 source/config/path 后再替换；失败会回滚已替换文件。
full gate 固定执行只读 `--check`，源码、快照、配置或 manifest hash 漂移都会失败。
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

- `/`：策略列表、搜索、来源/状态筛选、排序、策略对比选择、单策略与批量回测。
- `/strategy/<name>`：指标、净值、收益分析、持仓、成交明细、重跑和导出。
- `/compare?names=a,b`：2-4 个策略的净值、超额、收益热力图、相关性和核心指标对比。
- `/admin`：受限策略安装/可恢复删除、固定行情/panel 更新、版本检查和 GitHub fast-forward 更新。

首页通过轻量区间弹窗发起回测，并在运行期间显示统一进度；勾选 2-4 个策略后可进入独立对比页。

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

## 维护台

策略上传只接受 `.py` 或 `.zip`，并执行路径、文件数/大小、源码安全和策略合同校验；覆盖与
删除会把旧目录移到 `web/data/admin/deleted_strategies/`。其他维护 API 与回测任务互斥，只调用
服务端固定白名单中的脚本和 Git 命令。未配置 token 时仅接受 loopback 请求；需要远程访问时设置：

单个 `.py` 会在服务器端生成对应 `config.ini`；安装成功后立即出现在 `/` 的策略目录和
`/admin` 的服务器策略列表中。

```powershell
$env:WEB_ADMIN_TOKEN="<secret>"
python -m web
```

远程客户端在 `X-Web-Admin-Token` 请求头中提供该值。版本更新要求 GitHub remote、clean
worktree、非 detached branch、无分叉，并且只执行 fast-forward；更新完成后可能需要重启服务。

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
- `GET /api/admin/status`
- `GET /api/admin/task/status`
- `POST /api/admin/strategies/upload`
- `DELETE /api/admin/strategies/<name>`
- `POST /api/admin/data-update/run`
- `POST /api/admin/version-update/run`

对比、运行状态和维护接口由主前端直接使用。维护面不开放任意命令或未校验文件写入。

## 本地数据

- Web 日志默认写入 `web/data/logs/`。
- 前端构建产物在 `web/frontend/dist/`。
- 策略回测缓存写入各策略目录的 `web_cache/artifact_generations/`。
- 全量重建报告默认写入 `output/tools/web_cache_rebuild/`。
