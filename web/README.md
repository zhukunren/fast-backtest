# Web 策略库

`web/` 是主项目的策略库界面，并包含一个受限的本地维护台。索引浏览已作为正式前端接入后端：
首页以研究索引呈现策略，点击名称原位展开规则与净值；详情通过六个横向页签展示回测与研究证据。
原表格首页和侧栏详情布局已退役，旧候选调试入口不再提供。

## 启动

```powershell
python -m web
```

默认地址：

```text
http://127.0.0.1:5000
```

回测/维护进度、owner lease 和互斥记录持久化到本地 SQLite，默认数据库为
`web/data/task_state.sqlite3`。它用于审计、stale-owner 恢复和所有权检查；同机外部 WSGI worker
共享 `WEB_TASK_STATE_DB` 时由 SQLite 事务协调任务，但这不是策略沙箱。development 模式只允许
loopback，启用 threaded Flask 并固定 `use_reloader=False`；远程
部署必须显式设置 `WEB_SERVE_MODE=production`、关闭 debug，并由 Waitress 运行在可信 TLS 反向代理
之后。`WEB_THREADS` 默认 4，可配置为 1 至 64。

本地状态默认每 5 秒 heartbeat，120 秒未更新的 owner lease 会被标记为失败；可用
`WEB_TASK_HEARTBEAT_SEC` 和 `WEB_TASK_LEASE_TIMEOUT_SEC` 调整，heartbeat 必须小于 lease 的一半。
`POST /api/strategy-runs` 接受独立任务，返回该请求的 `progress.task_id`；按
`GET /api/strategy-runs/<task_id>` 查询，历史任务不会被其他用户的新任务覆盖。
任务队列默认最多容纳 8 个未结束请求、128 个策略目标，超限返回 429；同一策略已在队列
或运行中时返回 409。请求排队和执行期间均与维护操作互斥，多个本机 WSGI worker 必须共享
数据库及下述配置。`POST /api/strategy-runs/<task_id>/cancel` 使用与提交相同的敏感 API
授权，先禁止发布，终止所属进程，再结束任务和释放维护互斥。

SQLite 全局 worker 槽位默认最多允许 2 个独立进程；可用内存不足时减少启动数，未知内存
不启动。每个进程默认预留并限制为 2 GiB，另默认保留父进程 1 GiB；已有进程也按保守余量
计费。worker 在同一请求内复用基础配置、股票列表与有界 RuntimeHost 缓存，请求结束后
回收。每个策略仍先写 Web 导出数据，再由原有输出落盘和正式缓存流程发布 generation。

父子进程采用 `web/library_worker_contract.py` 的 version 1 类型合同；未知版本、非法字段、日期、资源预算
及错误 task/job/name 归属会被拒绝。worker 通过公开租约 binding 附着，使用
`run_library_strategy` / `publish_library_failure` 执行；队列面向 `LibraryWorkerHandle` Protocol。
协议、progressive Mypy 和定向测试说明见 `docs/validation/pydantic.md`。

部署参数：`WEB_BACKTEST_WORKERS`、`WEB_BACKTEST_QUEUE_CAPACITY`、
`WEB_BACKTEST_TARGET_CAPACITY`、`WEB_BACKTEST_WORKER_RESERVE_MB`、
`WEB_BACKTEST_PARENT_RESERVE_MB`（worker 与父进程预留均至少 512 MiB，降低前须测量峰值）、
`WEB_BACKTEST_TIMEOUT_SEC`（每策略默认 1800 秒，含首次 worker 启动）和
`WEB_BACKTEST_RESOURCE_WAIT_SEC`（有空槽但无足够内存时默认等待 120 秒）。
内部线程默认 1；外层 worker 上限设为 1 时，才允许显式设置
`WEB_BACKTEST_KERNEL_THREADS`。增加内部线程必须先确认固定输入的 exact 和端到端收益；
Python、BLAS 和 Numba 线程预算统一传入子进程。进程隔离用于运行状态及生命周期管理。
跨主机共享协调必须由部署层外部服务提供。不可信策略必须在部署层独立进程或容器中隔离文件系统、
网络、凭据和资源；可配置线程、SQLite、静态检查和 owner lease 都不是沙箱。

## 边界

- 主产品面提供策略研究、因子研究及鉴权后的 Codex 策略生产面板；维护台执行受限策略管理和固定本地运维任务。
- 只调用主项目 V1 session facade。
- 不提供通用命令/任意文件 API、生成终端、替代引擎接口或研究脚本入口；可信管理员上传
  的策略代码属于“维护台”章节单独披露的高权限执行边界。

## Codex 策略生产面板

打开 `/codex`，选择持仓组合方式和运行模式，使用服务端本机 Codex 账号生产 V1 日线策略。SDK 使用官方
[`openai-codex`](https://developers.openai.com/codex/sdk/)，安装到独立环境，避免改变主项目 Pydantic：

```powershell
python -m venv .local_tools/codex_sdk
.local_tools/codex_sdk/Scripts/python.exe -m pip install -r web/codex-sdk-requirements.txt
```

Linux 使用 `.local_tools/codex_sdk/bin/python`。可用 `WEB_CODEX_PYTHON` 指定独立解释器。
`WEB_CODEX_HOME` 默认 `.local_tools/codex_home`，只保存服务端账号凭据与 SDK 状态，不提交 Git。
面板的“登录 Codex”返回官方 OAuth 登录链接；需在服务器本机打开面板并点击“完成账号登录”，
完成后面板自动刷新账号和可用模型。账号凭据不传到 Web 客户端；远程用户不能发起账号替换。
SDK 使用发行包绑定的 CLI，不依赖 npm 全局 Codex，也不继承桌面客户端插件配置。

组合方式包括 `slot_broker`（默认）、`slot`、`broker`、`legacy`、`fixed_rebalance` 和 `target_weight`。
运行模式包括 `curve` 组合净值、`assess` 交易评估和 `single` 单股调试；能力接口依据注册表禁用不兼容搭配。
四种信号组合使用固定 J×I 槽位；动态目标仓位不使用槽位，选择目标总仓位、最多持仓和调仓频率，
保持收盘后决策、下一交易日开盘执行与 T+1 的现有合同。固定组合只支持净值模式，填写股票代码、
权重（合计 100%，不自动归一化）和每天/周初/月初频率；直接回测一次，无需 SDK 账号。
固定组合的说明来源为 `user_fixed_allocation`，由服务器按用户配置生成。
单股模式使用独立 `build_single_signals` 接口和指定 .SH/.SZ 股票，不选择组合引擎。
固定组合与单股的显式股票也会在回测 worker 中校验本机股票目录，拒绝不存在、无名称、ST 或北交所股票。

填入策略要求、模型、日期、适用的组合参数、绩效目标和最多迭代次数。绩效目标在界面使用百分数，
API 使用小数；净值模式至少设置一个目标，交易评估只接受胜率目标。单股只验证运行有效性，产出有限正净值后
标记“单股验证通过”，不宣告组合达标。模型任务轮数限制为 1-20。源码以同一
`strategy_library/generated/web_<task>.py` 迭代，真实回测产物在 `output/codex_web_runs/<task>/iteration_XX/`。
SDK 在只读工作目录中返回结构化源码/说明，后端执行静态筛查和固定条件的 canonical
`tools/codex_strategy.py backtest`，读取 `summary.json` 作为下一轮反馈；不由模型宣告收益或达标。
生成提示词包含公共 API、框架能力地图和完整 wiring 参考。合格摘要必须完成且包含有效审计与合同证据，
回测日期、实际 `execution_contract` 与适用的组合参数须与任务一致；缺失证据、布尔指标或越界回撤/胜率不能达标。SDK 通信响应限制为 4 MiB，
发送失败、超时、取消或协议错误会关闭所属进程。
达标立即停止，无效回测和未达标任务不能安装。所选模式、引擎与参数在所有迭代中固定，启用费用、排除 ST 和北交所；
行情、股票池前缀、offset 和其他执行条件沿用服务器配置。

后台当前一次运行一个生产任务，与 Web 回测及维护共享 SQLite 全局互斥。每轮 Codex 最多 600 秒，
回测沿用 `WEB_BACKTEST_TIMEOUT_SEC`；SDK 和回测分别受 worker RSS 限制，启动前预留两者预算及父进程内存，固定配置只预留回测 worker。
取消会清理所属进程树后释放互斥；服务崩溃后租约失效禁止旧任务继续发布。
“安装到策略库”仅适用于达标的组合净值任务，复用维护台包校验，将源码、所选配置和绑定源码 hash 的说明装入独立 Web 策略目录。
交易评估和单股调试可查看/下载源码与配置；现有目录按组合净值运行，因此不安装这两种模式。
“回测并导出缓存”调用现有 Web 回测队列，仍先导出本轮 Web 数据，再从策略库输出发布正式缓存。

全部 `/api/codex/*` 继承敏感 API 的 loopback/token、浏览器 Origin 和 `no-store` 规则：
`GET /status`、`POST /login`、`GET /capabilities`、`GET/POST /runs`、`GET /runs/<task_id>`、
`POST /runs/<task_id>/cancel`、`GET /runs/<task_id>/source`、`POST /runs/<task_id>/install`。
当前授权单位是共享 `WEB_ADMIN_TOKEN`，任务历史由获授权用户共同查看。源码执行与可信管理员上传相同，
静态筛查和 worker 进程不构成恶意 Python 沙箱；向不可信公众开放需先部署 OS/容器级代码执行隔离和用户权限。

统一因子运行时已在 `web/shared/` 和 `web/domains/factors/` 提供独立 factor schema、catalog/detail/compare、
健康检查和 generation；`server.py` 注册只读 `/api/factors` 及 `/factors` 页面入口。详情中的
`/api/factors/<name>/ic`、`/layers`、`/exposures` 支持可选 `generation` 查询参数；衰减结果在 detail/
compare payload 的 `horizon_decay` 内。因子目录的 `config.ini`
由 `factor_runtime.config` 统一解析，固定 RunContract 的配置 canonical hash；配置或源码声明漂移会使当前
generation 变为 stale/Invalid。因子运行、管理 activate 和 `/api/factor-runs` 当前仍拒绝请求，示例因子仅作为
definition-only 示例发布，不得解读为绩效结论。canonical `/api/strategies`、策略页面和策略 cache release 保持独立；
正式前端统一由 `web/frontend/index.html` 构建，开发和部署使用同一套路由。

当前示例因子为 `m5`：计算 5 个交易日收盘动量，股票池前缀限定为 `300`、`301`、`688`，即创业板与科创板。
配置合同更新后的当前 generation 为 `m5-example-v5`，明确标记为 `Diagnostic`；没有真实行情评价结果时
不得解读为绩效结论。

## 策略目录

```text
web/strategy_library/
  strategy_name/
    config.ini
    strategy.py
    strategy_description.json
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

28 个目录都独立拥有 `config.ini` 和 `strategy.py`，其中 27 个是信号策略，1 个是动态目标仓位参考策略；`strategy.module = strategy.py`。源码 hash、
详情描述、缓存身份、健康检查和实际执行都由同一个 resolver 绑定到目录内源码；源码变化后必须同步
更新 `strategy_description.json.source.sha256`，否则描述验证 fail closed。dotted
`strategy_library.*` module、目录外路径和路径穿越会被拒绝。后台上传策略沿用同一目录所有权合同，
覆盖、重命名和可恢复删除不会修改根 `strategy_library/`。

动态 reference 是目录内独立实现，cache identity 只绑定本地源码、配置和动态执行约束。它只接受
`portfolio.engine=target_weight`、`curve`、收盘决策/下一官方交易日开盘执行与 T+1；详情页的
`daily_holdings.json` 以版本化 `dynamic_portfolio` 额外呈现目标、实际仓位、现金、偏离和订单受阻原因，
而 `holdings_by_date` 仍只表示实际持仓。它不是通用动态策略编辑器，也不开放 assess、风险覆盖或日终量参与率。

缓存 reader 只接受 `current.json` 指向且通过 manifest、READY、schema、大小和 SHA-256
校验的 generation，不回退读取旧平面 `cache/`。失败回测也会原子发布仅含失败
`meta.json` 的 generation，从而隐藏上一轮成功结果；Web 不会因为当前源码或配置变化判定成功结果过期。

缓存检查、回切和全量重建：

```powershell
python web/tools/manage_cache_generations.py list
python web/tools/manage_cache_generations.py inspect <strategy-name>
python web/tools/manage_cache_generations.py activate <strategy-name> <generation-id>
python web/tools/rebuild_cache_generations.py --report output/tools/web_cache_rebuild/final.json
python web/tools/check_strategy_library_health.py --strict --json
```

## 前端

Vue 3 前端位于 `web/frontend/`：

- `/` 或 `/strategies`：策略研究索引、原位规则与净值预览、持仓分类边栏、搜索筛选、分页、指标表切换、目录导出、对比选择与回测。
- `/strategies/<name>`：绩效表现、持仓复盘、持仓快照、交易账本、策略规则和研究诊断六个页签；支持回测区间设置与报告、持仓和账本导出。
- `/strategies/compare?names=a,b`：2-4 个策略的净值、超额、收益热力图、相关性和核心指标对比。
- `/admin`：受限策略安装/可恢复删除、使用 TuShare 更新 Panel、版本检查和 GitHub fast-forward 更新。

首页和详情页通过区间弹窗发起回测，并跟踪服务端返回的任务标识；提交失败可在弹窗内重试，结果完成后刷新。
勾选 2-4 个策略后可进入独立对比页，也可在对比页直接打开“选择策略”。索引默认每页 8 条，可切换 16/32 条或“全部指标”视图；
搜索、分类、排序、页码和视图保留在 URL 中，从详情返回可恢复。展开索引后可用 J/K 切换策略、空格加入对比、Esc 收起。
详情按需加载各页签的数据，并保留已访问页签的表格状态。工作台继续支持明暗主题和手机布局。

详情页签与当前位置在滚动时固定显示，可用“回到本页顶部”返回当前分区；左右方向键、Home/End 可切换页签。
手机端六个页签以两行显示，全部入口直接可见；持仓日期工具栏随内容自然排布，避免预留整块空白。
研究诊断的市场适应性、回撤与交易分布，以及持仓页当日成交和规则页指标公式默认收起，按需展开。
原有子锚点链接继续有效，会打开相应页签和折叠面板；更换策略时恢复默认展开状态。
普通研究页面用“回测结果可用／不可用”等状态说明替代缓存术语。详情、任务中心、回测提交、目录预览与
历史研究中的工程错误只显示用户可理解的摘要；原始路径、manifest、SHA-256、schema 与租约信息需点击
“技术详情（排查用）”后查看。回测失败和重试入口仍可见，原始服务端错误与结果校验规则保持不变。

首页以紧凑概况、搜索和策略列表为主；风格、持仓、状态、来源与区间筛选集中在“筛选”中，
已选条件始终显示为可单独移除的标签，收起筛选不清空条件，URL 恢复规则不变。“研究聚焦”默认显示在策略索引右侧，
可直接左右切换策略、查看净值和打开完整档案。对比栏只保留已选策略操作，“回测全部”统一放在页头回测菜单。
手机和平板勾选策略后，紧凑对比栏固定在底部；已选名称可横向查看，清空后收起。

功能区统一使用索引原型的开放式阅读版式，不再加载旧工作台卡片样式。绩效页优先显示累计收益、年化收益、
最大回撤三项指标及简短解释；Sharpe、Calmar、胜率、交易次数与年化波动收在“更多指标与说明”中。
指标数值、缺失值和计算口径不变。绩效页保留轻量图表工具栏，
净值图默认突出策略本身，“基准”和“超额”可分别开关，切换曲线或坐标保留当前缩放区间。
“查看日期”模式下悬停预览净值，点击固定日期并同步持仓焦点；方向键逐日定位，Esc 解除固定。
净值图采用交易软件的直接框选交互：默认左键拖动绘制矩形，拖动时预览统计，松开后保留选区和统计卡片；
再次拖动重新框选，右键或 Esc 清除，双击复位。单击定位日期，Ctrl + 滚轮围绕鼠标位置缩放。
统计包含起止日期、区间收益、最大回撤、首末净值、最高／最低净值、振幅和上涨／下跌／持平天数，支持放大选区。
振幅为最高净值除以最低净值减一；涨跌天数按相邻净值点计数。矩形左右边界确定统计日期，统计使用两端之间的完整净值序列。
“框选统计”工具还支持点击两个端点；“日期范围”可输入日期，并提供“当前视野”“最近20日”等精确调整操作。
收益按首日净值至末日净值计算，非交易日取输入日期范围内的实际交易日；至少需要两个净值点。
鼠标／触屏框选使用指针捕获，移出图面松开仍可完成选择；窄屏将统计卡片放在图下，全屏保留统计与清除入口。
首页“研究聚焦”按风险调整排序展示可用策略，左右箭头循环切换；净值大图加载完整日期和净值，
可悬停、点击或滑动日期条查看单日净值，也支持直接拖动框选统计。焦点在切换区时左右键切换策略，
焦点在图面或日期条时逐日查看，右键或 Esc 清除框选。
最近信号使用统一的买入／卖出卡片，分别呈现日期、股票名称与代码；原始数据与收益计算口径不变。
净值工具栏的“历史情景”提供 2015 杠杆牛转熊、2016 熔断、2018 贸易摩擦下行、2021 抱团股调整、
2024 微盘流动性冲击五个固定区间。选择后复用区间分析和图表缩放；显示完整／部分覆盖，无至少两个
净值点时禁用。详情切换到完整曲线后选择情景，收益和回撤均从区间内首个净值点计算，未额外模拟成交冲击。

绩效页图表下方的“回测历史”按需加载已保存的成功结果，默认比较当前与另一历史版本。可选择两个版本，
按共同日期归一化净值，并重新计算区间收益、负值最大回撤及 Sharpe（252 日、无风险利率 0）；日期序列
不一致时暂不比较 Sharpe。面板展示公开研究配置差异、源码变化及数据身份缺失／变化提示，不能据此单独
认定参数优化有效。失败或校验不通过的结果不参与比较；只有一次可用回测时显示说明。历史查看仅只读访问，
不会切换 `current`，也不会为旧结果补写数据身份或源码快照。

持仓快照、持仓历史、逐笔成交和订单表中的股票代码可打开右侧“个股交易复盘”抽屉。默认显示定位日前
6 个月及后 30 天，可切换 3 个月／1 年或输入最长十年的区间。K 线和成交量来自当前本地 Panel；B/S
标记仅来自表格所属 generation 的实际成交，不把订单或信号当作成交。标记放在当日 K 线上下方，悬停
与下表给出逐笔成交价、股数及来源；不假设当前行情与旧回测同版，不以标记纵坐标表达成交价。
缺行情时显示空态，成交仍保留；读取失败可重试。抽屉支持 Esc、焦点回到触发按钮及窄屏全宽显示。

规则页直接展示买入／卖出双栏及可展开的指标说明。账本以“逐笔成交／订单流水”切换完整记录，搜索、列显隐和导出直接可用。
持仓页将日期与导出集中在表头，其余账户指标和高级分析按需展开。原先的全局“展示／研究”模式切换已退役。

尚未回测或结果不可用的已登记策略，`GET /api/strategies/<name>/detail` 返回 `view: "definition"`，
包含经过既有描述校验的 `catalog_entry` 和 `strategy_description`，`result` 为空、绩效标量为空。
前端直接打开策略规则，不请求不存在的净值、持仓和成交产物；不存在的策略仍返回 404。
这不改变 generation 校验或旧缓存拒绝规则，不把策略定义当作成功回测。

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

“更新数据”只调用 `tools/update_panel_online.py --mode auto`：已有 Panel 时按
`max_trade_date` 之后的交易日调用 TuShare `daily(trade_date=...)` 增量合并，首次构建时使用
`pro_bar` 全量生成新的 `stock_daily.parquet`、`stock_daily.manifest.json` 及本地 sidecar；不执行
MySQL 更新脚本。维护操作需要 `TUSHARE_TOKEN`，TuShare 请求带最小间隔和指数退避重试，Panel 发布完成后
Web 回测只读取本地 Panel。

策略上传只接受 `.py` 或 `.zip`，并执行路径、文件数/大小、静态源码风险筛查和策略合同校验；覆盖与
删除会把旧目录移到 `web/data/admin/deleted_strategies/`。该筛查不是沙箱：上传的 Python 必须来自
可信管理员，策略运行时拥有 Web 服务进程可访问的文件、网络和凭据权限。`WEB_ADMIN_TOKEN` 因而等价
于代码执行凭据，不得用于接收或试跑不可信第三方代码。需要不可信代码支持时，必须在独立进程或容器
中隔离文件系统、网络、凭据和资源，本项目当前不提供该能力。

其他维护 API 与回测任务互斥，只调用服务端固定白名单中的脚本和 Git 命令。除可信策略安装这一明确
边界外，维护面不提供通用 shell 或任意文件 API。管理 API，以及策略 config 读取、cache 删除、日志读写、
run-event 读取、回测启动和回测状态 API，共用同一授权边界且响应 `Cache-Control: no-store`：默认只允许
loopback 绑定和 loopback 调用；只要配置了 token，
这些敏感接口都必须提供该 token。未配置 token 时，绑定地址、调用方地址和请求 `Host` 必须同时为
loopback；因此本机反向代理若要对外服务也必须配置 token。`WEB_HOST` 对外绑定但未配置 token 时，
敏感接口会 fail closed。
单个 `.py` 会在服务器端生成对应 `config.ini`；安装成功后立即出现在 `/` 的策略目录和
`/admin` 的服务器策略列表中。远程维护必须通过 TLS 终止的可信反向代理或受控 VPN 访问，并使用
密码学随机生成的高熵 token；推荐让内置服务继续只监听 loopback：

服务器策略列表支持重命名。重命名会校验新的策略标识和显示标题，移动完整策略目录并保留其中的
`web_cache`、运行记录和其他本地结果；目标标识已存在或维护任务正在运行时会拒绝操作。管理员也可以
只提交新标识，保留现有显示标题。

```powershell
$env:WEB_ADMIN_TOKEN="<secret>"
$env:WEB_HOST="127.0.0.1"
$env:WEB_SERVE_MODE="production"
$env:WEB_PUBLIC_ORIGIN="https://backtest.example.com"
python -m web
```

反向代理必须只把 HTTPS 请求转发到该 loopback 监听端，限制请求速率/上传大小，保护访问日志，并且
不得信任来自公网客户端的转发头。`WEB_PUBLIC_ORIGIN` 必须是反向代理对浏览器公开的单一 HTTPS origin；
服务只使用该显式值校验同源请求，不使用 `Forwarded` 或 `X-Forwarded-*` 推导授权来源。production 模式会
拒绝 `WEB_DEBUG=1`、非 HTTPS 的公开 origin 和少于 32 字符的 token，
并让 Waitress 清除不可信代理头；绝不能通过明文 HTTP 发送 token。远程客户端在
`X-Web-Admin-Token` 请求头中提供该值；主前端会复用 `/admin` 当前会话保存的 token。浏览器敏感请求
只接受同源 `Origin`，或 `WEB_CORS_ORIGINS` 中逐项列出的可信来源；通配符不授予敏感接口权限。无
`Origin` 的 CLI 和 Flask test client 保持兼容。版本更新要求 GitHub remote、clean
worktree、非 detached branch、无分叉，并且只执行 fast-forward；更新完成后可能需要重启服务。

主 Vue 前端复用 `/admin` 当前会话保存的 session token；敏感请求继续通过统一的
`X-Web-Admin-Token` 头授权。图表依赖由 Vite 构建并随前端产物提供，不加载外部 CDN 脚本。

## API

常用接口：

- `GET /api/strategies/<name>/generations`：按运行时间倒序列举验证后的历史摘要与当前指针；不公开连接或凭据信息。
- `GET /api/strategies/<name>/generations/<generation_id>`：固定版本的公开研究配置和净值；旧版本不存在或校验失败返回 404，不回退 current。
- `GET /api/strategies/<name>/generations/<generation_id>/stocks/<symbol>?start=YYYY-MM-DD&end=YYYY-MM-DD`：固定版本成交与当前本地日 K，股票代码限定六位及 `.SZ/.SH/.BJ`，区间最长 3660 天；无效请求 400，版本不可用 404，行情读取失败 503。
- 成交完整记录和持仓历史响应附带 `generation_id`，供穿透查看固定所属结果；不改写磁盘产物。

- `GET /api/strategies`
- `GET /api/strategies/<name>/detail`
- `GET /api/strategies/<name>/net_value`
- `GET /api/strategies/<name>/trades/summary`（详情页首屏摘要；仅返回列、计数、最近信号和有限预览）
- `GET /api/strategies/<name>/trades/records`（按需加载完整交易记录）
- `GET /api/strategies/<name>/holdings/summary`（详情页首屏摘要；仅返回日期、日摘要和最新有效持仓日预览）
- `GET /api/strategies/<name>/holdings/history`（按需加载完整持仓历史）
- `GET /api/strategies/<name>/market_states`
- `GET /api/strategies/<name>/review`
- `GET /api/strategies/compare/enhanced?names=a,b`
- `POST /api/strategy-runs`
- `GET /api/strategy-runs/<task_id>`
- `GET /api/admin/status`
- `GET /api/admin/task/status`
- `POST /api/admin/strategies/upload`
- `PATCH /api/admin/strategies/<name>`（JSON：`{"name":"new_name","title":"新标题"}`）
- `DELETE /api/admin/strategies/<name>`
- `POST /api/admin/data-update/run`
- `POST /api/admin/version-update/run`

旧 `/api/library*`、`/api/compare/enhanced`、`/api/backtest/run` 和 `/api/backtest/status` 不做重定向或
双注册，统一返回 404。前端只轮询提交响应或 session 中已知的策略 task id。

对比、运行状态和维护接口由主前端直接使用。维护面不开放通用命令或任意文件 API；可信管理员上传的
策略代码属于上文明确披露的代码执行边界。

## 本地数据

- Web 运维日志默认写入 `output/logs/web/`，可用 `WEB_LOG_DIR` 覆盖；单次回测日志随 run 保存在
  `<run-output>/run_meta/`（默认 `output/pipeline/run_meta/`），不参与运维日志保留期清理。
- 前端构建产物在 `web/frontend/dist/`。
- 策略回测缓存写入各策略目录的 `web_cache/artifact_generations/`。
- 全量重建报告默认写入 `output/tools/web_cache_rebuild/`。
