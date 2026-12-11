# Web 策略库

`web/` 提供策略库、策略对比、因子研究、策略生产和受限管理台。研究总览 `/` 展示最近回测快照、全库结果分布、我的关注和风格分布。
策略目录 `/strategies` 支持卡片和指标表，可按风格筛选、原位预览或打开有独立目录的策略档案。导航与首页数据说明见[前端使用说明](frontend/README.md#工作台导航与首页)。


## 研究操作连续性

- 策略生产将未提交的要求与参数保存在当前浏览器，返回后可恢复草稿；输入新内容会更新草稿，成功提交后清除。已有任务运行时仍可编辑下一份草稿，提交继续受单任务限制。
- AI 助手按策略和会话保存未发送的问题。桌面（1100px 起）使用可调宽度的并排面板，手机保留模态抽屉；向上阅读时不自动滚动，收到更新后可点击“有新内容”。回复支持安全的 Markdown、表格、代码与复制；原始 HTML 不执行。
- 净值图框选区间、日期与个股交易可以带入问题，用户点击发送后才提交。回复中的日期与完整股票代码支持定位；诊断回测可按需读取摘要，诊断产物与原回测保持独立。
- 顶部“研究任务中心”统一展示回测、生产、AI 分析和已有缓存导出任务。当前浏览器标签页保存任务标识，切换页面和刷新后继续跟踪；完成后显示站内通知和结果入口。同步断开时显示状态待确认，不把断网判成完成；AI 的时长表示本浏览器已跟踪时间。
- 研究任务卡片区分排队、等待资源、运行、目标达成、未达目标、失败与取消，显示最后成功同步的日期和时间；断网保留上次同步时间，历史记录缺少时间时不补造。任务抽屉支持 Esc 关闭、Tab 焦点循环，关闭后返回原按钮；打开期间背景不响应操作。
- 策略目录可关注策略、切换“我的关注”，并命名保存筛选与视图；对比页可命名保存策略组合。同名记录更新原记录，支持删除；这些偏好只保存在当前浏览器，不跨设备同步。
- 目录工具栏分为搜索/筛选/关注/保存与排序/视图两层；保存筛选按需展开，Esc 或点击外部可关闭。桌面预览侧栏可收起并保留选中策略，拖动分隔条或使用左右键调整宽度，Home/End 调至当前最窄/最宽；浏览器记住宽度和收起状态。预览同时显示收益、最大回撤和区间，1000px 及以下使用条目内预览。
- 对比页“统一区间并回测”预填共同覆盖区间，要求用户确认起止日期，再为所有所选策略提交同一区间。其他配置沿用各自设置；占用冲突会保留表单并提示，不把其他任务当作本次提交。成功完成后刷新对比结果，离开页面后可从任务中心返回。

草稿和研究偏好不保存访问令牌；浏览器存储不可用时显示提示，当前页面仍可操作。关注与保存的筛选/对比组合在本次打开期间跨页面保留，刷新或关闭后可能丢失。
AI 提问与保存筛选/对比组合兼容普通 HTTP 访问；发送失败后可重试同一问题。任务中心忽略已经被新状态替代的旧响应，避免已完成任务退回运行中、已移除记录重新出现或上一轮分析覆盖新一轮进度。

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
生产启动默认要求 `WEB_ADMIN_TOKEN` 至少 32 字符；专用开发部署可通过
`WEB_ADMIN_TOKEN_MIN_LENGTH` 显式指定正整数长度下限。令牌始终不能为空，修改配置后需重启服务。
可配置独立 `WEB_ACCESS_TOKEN` 用于策略生产、回测和操作日志，使用 `X-Web-Access-Token` 请求头；
它不能授权 `/api/admin/*`。管理员仍可通过 `X-Web-Admin-Token` 访问所有敏感接口。
配置访问令牌后，生产启动默认要求至少 32 字符，可通过 `WEB_ACCESS_TOKEN_MIN_LENGTH` 显式调整。
未配置独立访问令牌时沿用管理令牌授权。

本地状态默认每 5 秒 heartbeat，120 秒未更新的 owner lease 会被标记为失败；可用
`WEB_TASK_HEARTBEAT_SEC` 和 `WEB_TASK_LEASE_TIMEOUT_SEC` 调整，heartbeat 必须小于 lease 的一半。
`POST /api/strategy-runs` 接受独立任务，返回该请求的 `progress.task_id`；按
`GET /api/strategy-runs/<task_id>` 查询，历史任务不会被其他用户的新任务覆盖。
任务队列默认最多容纳 8 个未结束请求、128 个策略目标，超限返回 429；同一策略已在队列
或运行中时返回 409。请求排队和执行期间均与维护操作互斥，多个本机 WSGI worker 必须共享
数据库及下述配置。`POST /api/strategy-runs/<task_id>/cancel` 使用与提交相同的敏感 API
授权，先禁止发布，终止所属进程，再结束任务和释放维护互斥。
终态提交与取消请求由 SQLite 写事务排序。回收进程后，任务保存 `completed`、`failed` 或 `cancelled`，
并将活动 worker 数清零。交易日自动回测共用这一结束流程。

策略库的 SQLite 全局 worker 槽位默认允许 1 个独立进程，每进程预算为 6 GiB，另保留父进程
1 GiB；部署环境仍可显式调整并发和预算。Windows 能测得 commit 余量时，同时要求每槽
1 GiB 物理启动余量（不超过该槽预算）和完整的 worker commit 预算，再加父进程预留；
因此默认启动需要至少 2 GiB 可用物理内存和 7 GiB 可提交内存。commit 是 RAM/页面文件的
可提交额度，不是虚拟地址空间，也不直接使用页面文件的剩余磁盘空间。commit 不可测时回到
完整物理预算准入，物理内存未知时不启动。已有槽位的余量也保守计费。

父进程同时监测进程树 RSS 与 Windows 私有 commit，已换出内存仍受 6 GiB 硬上限约束，
Windows 的进程历史峰值也纳入检查；系统物理余量低于 256 MiB 或 commit 低于父进程预留
持续 5 秒时终止该 worker。每项结果的 `worker.memory` 保存限额、当前用量与峰值；排队进度的
`memory_admission` 保存可用量和所需量，准入超时也带这些数值。worker 在同一请求内复用
基础配置、股票列表与有界 RuntimeHost 缓存，每策略结束收集 session/context 循环引用，
请求结束回收进程和全部资源。每个策略仍先写 Web 导出数据，再由原有输出落盘和正式缓存
流程发布 generation。Codex 生产任务保留原来的默认资源配置，策略库默认值由
`WebWorkerSettings.for_library()` 解析。

父子进程采用 `web/library/worker_contract.py` 的 version 1 类型合同；未知版本、非法字段、日期、资源预算
及错误 task/job/name 归属会被拒绝。worker 通过公开租约 binding 附着，使用
`run_library_strategy` / `publish_library_failure` 执行；队列面向 `LibraryWorkerHandle` Protocol。
协议、progressive Mypy 和定向测试说明见 `docs/validation/pydantic.md`。

普通 worker 的内部协议为 schema 2，父进程分配固定 worker 标识；容器归属不依赖 Python 启动器
与解释器是否共享 PID。容器启动前登记到同一任务数据库，父 EOF 先撤销发布资格，再回收所属单元；
强制退出后的父进程清理与下次准入恢复都只操作该 job 的容器。未确认清理时保留 pending 标记，
维护和后续准入保持关闭，不能按普通进程已经退出就释放隔离资源。

部署参数：`WEB_BACKTEST_WORKERS`、`WEB_BACKTEST_QUEUE_CAPACITY`、
`WEB_BACKTEST_TARGET_CAPACITY`、`WEB_BACKTEST_WORKER_RESERVE_MB`、
`WEB_BACKTEST_PARENT_RESERVE_MB`（worker 与父进程预留均至少 512 MiB，降低前须测量峰值）、
`WEB_BACKTEST_TIMEOUT_SEC`（每策略默认 1800 秒，含首次 worker 启动）和
`WEB_BACKTEST_RESOURCE_WAIT_SEC`（有空槽但无足够内存时默认等待 120 秒）。
`WEB_BACKTEST_MAX_JOBS_PER_WORKER` 必须为正整数：普通部署默认每个进程最多运行 32 个策略，
启用 swap 准入时默认 1 个。达到上限后先退出整个 worker，再释放槽位并重新检查内存准入，
使操作系统回收进程持有的物理内存和 swap；单次回测的完整读取与预读设置保持原样。
worker 自身每秒检查任务 owner、取消和租约过期，检查不续约；父进程停止轮询时也会终止所属
进程树。每个策略结束后还会回收不可达的会话循环引用。

低内存 Linux 宿主机可显式设置 `WEB_BACKTEST_SWAP_BUDGET_MB`（默认 0，保持只按物理内存准入）。
启用后，批量回测全局最多 1 个 worker，策略生产会话和回测也使用相同准入检查；原有独立 RSS
上限、父进程预留、超限修复和超时继续有效。swap 准入额度受配置上限、宿主机剩余 swap 和当前
cgroup 及全部父 cgroup 的剩余 swap 额度共同限制，再保留 `WEB_BACKTEST_SWAP_RESERVE_MB`
（默认 1024，至少 512 MiB）。启动前的可用物理内存及 cgroup 内存余量必须达到
`WEB_BACKTEST_MIN_AVAILABLE_MB`（默认 1024，至少 512 MiB）；宿主机或 cgroup 的 memory PSI
`full avg10` 达到 10% 时停止启动新 worker。cgroup v2、swap 或压力信息不可读取时继续等待。
额度只用于准入，不提高策略或会话 RSS 上限；运行中的进程仍由原有 RSS 保护和部署层 cgroup 限制约束。

约 4 GiB RAM 的部署可使用下面的准入配置，保持已测量的 worker、会话和父进程预算：

```bash
WEB_BACKTEST_WORKERS=1
WEB_BACKTEST_KERNEL_THREADS=1
WEB_BACKTEST_SWAP_BUDGET_MB=1536
WEB_BACKTEST_MIN_AVAILABLE_MB=1024
WEB_BACKTEST_SWAP_RESERVE_MB=1024
```

宿主机 swap 可扩至约 8 GiB；新增独立 swap 文件并写入 `/etc/fstab`，保留正在使用的原 swap。
systemd 服务还需有足够的 `MemorySwapMax`，额度须包含策略和 Web 父进程：例如实测单策略接近
3 GiB swap 时，可在 8 GiB 宿主机 swap 内给服务设置 4 GiB 上限。宿主机扩容不会自动提高服务额度。
`MemoryHigh` 应低于物理内存硬限制，尽早触发换页；当前低内存部署使用 1536 MiB，
`MemoryMax` 保持 3 GiB，worker RSS 保护保持 1664 MiB。具体值需按实际部署测量。
配置变更后重启 Web 服务，新建或恢复任务生效。磁盘换页可能增加耗时；swap 扩容及准入测试不代表
真实全量回测的内存或性能验收通过，低于保护底线时仍会排队。

策略生产在任务文件和初始提示中提供实际回测 RSS 预算，并建议保留 20% 余量；建议值不是额外门禁。
`backtest_memory_limit` 返回 `memory_repair`，包含真实峰值、采样阶段及保持金融语义的修复步骤。
代理先减少同一策略的复制和中间列，再继续绩效迭代。相同源码、相同预算的重复提交不会启动 worker，
结果保留 `retry_skipped`、原始失败轮次和复用的诊断；页面分别显示“内存超限”“重复已跳过”。
此流程不自动提高预算、不关闭保护，也不改变日期、股票池、精度或交易规则。

策略服务的 `WEB_CODEX_BIN` 为可选配置，支持 PATH 中的命令名（如 `codex`）、绝对或相对路径、
`~`、环境变量及外层成对引号；路径中的空格会保留，相对路径在 Web 进程启动 worker 前转为绝对路径。
未设置或仅为空白时，先查找 PATH 中的 `codex`，再查找 `~/.local/bin/codex`，均未找到则由 SDK
使用默认查找。显式配置不存在或不可执行时会在启动 worker 前报错，并显示配置值及修复提示。
遇到“WEB_CODEX_BIN 指定的策略服务可执行文件不存在”时，在启动 Web 的同一环境核对配置：
Linux/macOS 可用 `command -v codex`，PowerShell 可用 `Get-Command codex`。
将 `WEB_CODEX_BIN` 改为有效路径或命令名；如需恢复自动查找，Linux/macOS 执行
`unset WEB_CODEX_BIN`，PowerShell 执行 `Remove-Item Env:WEB_CODEX_BIN -ErrorAction SilentlyContinue`。
如果由 systemd、容器或持久环境变量提供配置，还需修改对应的配置来源。修改后重启 Web 服务再连接。
回合失败会保留 SDK 提供的公开错误及状态；例如 `model_not_found` 会显示实际模型和账号不兼容原因，
不再仅显示 `turn did not complete`。请改用当前账号可用的模型；恢复任务仍沿用原请求模型，
需要更换模型时可复用固定条件新建任务。SDK 内部重试成功不会被先前的临时错误判为失败。

Codex 项目会话另由 `WEB_CODEX_WORKER_RESERVE_MB` 控制（默认 512 MiB，至少 256 MiB），覆盖
SDK、Codex 及所有诊断子进程；它不是上述回测预算。可按宿主机余量提高，例如 1536 MiB。
任务文件和提示提供两个独立预算；允许在预算内只读加载多年全市场行情开展完整诊断。
超限时可按股票或日期分批覆盖全量，保持诊断范围；不强制缩短年份或抽样股票。
读取前先投影列并下推日期和股票池过滤，避免整表转换 pandas 后才筛选；Arrow 扫描限制预读和并行解码。
按股票或 row group 顺序计算后释放行情，保留滚动历史、批次边界和完整当日排名母体，
不把全部原始批次放进列表再合并。恢复任务会通过提示和 `.codex-task/task.json` 的 `resume_feedback`
提供上次错误、会话峰值和当时上限，要求先改诊断计算方式再继续，避免原样重跑超限命令。
会话超限仍停止并清理进程树；已完成的回测和当前工作区保留，页面可恢复同一任务。
正式回测与项目会话串行运行：任务命令将源码快照保存到宿主机请求日志，返回
`submitted=true`、`yield_turn=true`，仅表示提交确认。Codex 立即结束当前回合；宿主机释放
SDK、Codex 和诊断子进程后再启动正式回测，完成后恢复同一线程并提供真实反馈。
提交后的工作区修改不影响已接受快照，每回合只接受一个待执行请求。恢复任务会刷新提交命令，
并优先执行此前保存的请求；宿主机按 `request_id` 检查已提交结果，避免中断恢复时重复回测。
资源准入仍检查可用内存和父进程余量；内存不足或未知时显示“等待内存”，在任务总时长内
持续排队，不启动 worker，也不消耗有效回测或工程修复次数。取消或超时保留待执行请求，恢复后继续。
项目任务的排队不使用通用批量队列的 120 秒资源等待失败窗口，任务总时长限制继续生效。
完整绩效评估走任务回测命令，诊断中的未来收益标签不进入策略信号。
最近一次会话启动的采样峰值与上限保存在 `agent_memory_usage`，会话超限错误包含实测值；
未采到进程时峰值为 0，不代表会话实际零占用。修改部署环境或提交协议后需重启 Web 服务，新建或恢复任务生效。

内部线程默认 1；外层 worker 上限设为 1 时，才允许显式设置
`WEB_BACKTEST_KERNEL_THREADS`。增加内部线程必须先确认固定输入的 exact 和端到端收益；
Python、BLAS 和 Numba 线程预算统一传入子进程。进程隔离用于运行状态及生命周期管理。
跨主机共享协调必须由部署层外部服务提供。不可信策略必须在部署层独立进程或容器中隔离文件系统、
网络、凭据和资源；可配置线程、SQLite、静态检查和 owner lease 都不是沙箱。

## 回测待命进程

在 Web 服务启动环境中设置 WEB_CODEX_BACKTEST_STANDBY=1，可为隔离回测准备一个待命平台进程。待命阶段导入框架和依赖。任务通过正常准入后才派发给已就绪进程，每个进程只处理一项任务。内存不足、预热失败或进程尚未就绪时走按需启动。memory_usage.json 中的 worker_startup 记录本次使用 standby 或 cold。底层候选沙箱仍按本次任务创建。

## AI 助手

在策略详情页点击右下角悬浮的“AI 助手”，可以询问择时条件、某日未成交原因、回撤来源，或要求分析信号、
编写诊断工具、生成图表和重新回测。会话首次提问时固定当前策略源码与页面的回测 generation，
后续问题恢复同一个 Codex 原生线程；新回测发布后旧会话继续使用原版本，新建分析才切换到页面当前结果。
无历史结果时明确使用当前策略定义。源码与历史版本的 SHA 无法验证一致时，仍可分析历史记录，
但当前源码只说明当前定义，诊断重跑被拒绝。

入口固定在视口右下角，滚动页面时始终可见，手机端保留文字并适配屏幕安全区；点击后打开侧边对话面板。

助手保留 Codex 的代码阅读、原生命令和临时脚本能力，不限定为一组业务查询工具。提示词将讨论范围
限定在当前策略及相关回测；权限由独立 SDK 会话的 `workspace-write`、`deny_all` 和唯一可写的
`analysis/` 目录执行。项目源码、冻结的策略与历史证据、诊断结果及其他会话不进入可写根。
命令网络关闭，避免通过本机服务间接修改项目；需要行情访问的正式重跑由后端受控 worker 执行。
独立 Codex home 只复用认证及模型提供商设置，不继承宿主机插件、MCP、hooks、skills 或写权限配置。
沙箱不可用时工具执行失败，不降级到完整文件权限；`WEB_CODEX_SANDBOX=systemd` 不改变助手的这项约束。

正式诊断回测通过当前分析目录的 `request_backtest.py` 提交，可选 `--start YYYYMMDD --end YYYYMMDD`。
后端只接受日期，策略源码、其他条件和输出目录均由冻结上下文确定；客户端不能指定其他策略、代码或路径。
提交后先释放 Codex 进程，使用原 Web resident worker 在会话独立的策略目录运行，再恢复同一线程提供真实反馈。
重跑保留冻结的金融配置、可选行情字段和数据快照选择，连接凭据仍由服务环境提供。
佣金、最低佣金、印花税、滑点及组合分组规则随会话冻结；历史未记录的字段使用创建会话时的配置。
旧会话若未保存完整的执行配置，会提示新建分析，不使用之后修改的服务配置补跑。
历史 PIT 选择从记录配置和快照身份恢复，并固定到对应 manifest；明确指定版本时不受 current 指针切换影响。
快照缺失或身份无法验证时仍可分析已有证据，但拒绝诊断重跑；执行前再次校验快照内容。
每轮提问最多三次诊断回测、总时限 1800 秒，复用既有任务互斥、内存准入、进程树 RSS 上限、worker 租约及取消机制。
诊断使用当前框架与可用行情，不声明精确复现历史；没有逐条件证据时不能把“未成交”直接解释为“没有信号”。

连接沿用现有 Codex 服务安装与账号配置。远程访问使用 `WEB_ACCESS_TOKEN` 或管理令牌，接口验证同源并设置
`no-store`。会话另绑定浏览器的 HttpOnly/SameSite Cookie 和访问凭据，同一共享令牌的不同浏览器不能通过
会话编号访问彼此对话；这不等于多租户数据隔离，现有共享访问令牌也不是按客户划分的策略授权。
原生命令的读取范围仍由 Codex 沙箱决定，提示词范围不构成跨客户数据访问的强隔离。
面向独立租户部署时，应使用各租户独立的应用身份及运行环境。

`WEB_STRATEGY_ASSISTANT_ROOT` 可指定持久化目录，默认 `~/.local/share/fast-backtest/strategy-assistant`，
应由服务账号私有持有。目录下每个会话包含只读上下文、可写分析目录、独立诊断运行和 Codex 状态；
对话保存在现有 `WEB_TASK_STATE_DB` 的独立表中。单会话最多 100 条消息、历史文本 96000 字符，
问题最多 12000 字符、冻结缓存总量最多 64 MiB，每个浏览器身份最多创建 100 个会话；超限明确拒绝。
历史会话与认证状态需要持久化备份和管理员定期清理，不由输出 GC 自动删除。

页面显示回复进度、支持停止分析、恢复历史会话和下载分析文件。关闭面板会保留后台任务，重新打开可继续查看；
Web 重启或任务租约失效时，将未完成的回答标为中断，用户重新提问后恢复原线程。
分析文件下载需要相同身份，HTML/SVG 等以附件下载，不在页面执行。中断前已提交的诊断请求不在后续问题中自动重跑。
诊断结束后，文件列表中的 `runs/<请求编号>/summary.json` 可直接展开摘要，净值、成交和持仓等结果也可下载。
该入口只开放后端生成的摘要与公开结果，不开放运行配置、源码、worker 日志或包含内部配置的 `meta.json`。

## 边界

前端开发依赖的安全约束固定 Vite 8.1.6、Vitest / coverage-v8 4.1.12 与 Happy DOM 21.0.4。
安装与 CI 继续使用已提交的 `package-lock.json`；单元和全源码两套覆盖率门槛及零漏洞政策保持。

- 主产品面提供策略研究、因子研究及鉴权后的 Codex 策略生产面板；维护台执行受限策略管理和固定本地运维任务。
- 回测适配器先应用一次配置覆盖，再由同一配置完成信任检查并构造 `SessionRequest`，
  调用主项目 `run_backtest_session(request, ...)`。隔离 descriptor 的会话存活到调用返回，
  退出时仍复核源码；预加载策略只从 descriptor 取得。
- 默认 native 入口不提供通用命令/任意文件 API、生成终端或替代引擎接口；显式 project 部署与策略助手在独立工作区执行诊断。可信管理员上传
  的策略代码属于“维护台”章节单独披露的高权限执行边界。

## Codex 策略生产面板

打开 `/codex`，选择持仓组合方式和运行模式，使用服务端本机 Codex 账号生产 V1 日线策略。SDK 使用官方
[`openai-codex`](https://developers.openai.com/codex/sdk/)，安装到独立环境，避免改变主项目 Pydantic：

```powershell
python -m venv .local_tools/codex_sdk
.local_tools/codex_sdk/Scripts/python.exe -m pip install -r web/codex-sdk-requirements.txt
```

Linux 使用 `.local_tools/codex_sdk/bin/python`。可用 `WEB_CODEX_PYTHON` 指定独立解释器。
`WEB_CODEX_HOME` 默认仓库外的本地缓存 `jshs/codex-account/sdk-0.160.0`，只保存服务端账号凭据与 SDK 状态，不提交 Git。
首次使用只迁移旧 `.local_tools/codex_home/auth.json`，不恢复旧配置、插件、技能、指令或会话；显式配置账号目录必须位于仓库外。
面板的“登录 Codex”返回官方 OAuth 登录链接；需在服务器本机打开面板并点击“完成账号登录”，
完成后面板自动刷新账号和可用模型。账号凭据不传到 Web 客户端；远程用户不能发起账号替换。
native 模式使用 SDK 发行包绑定的 CLI 和独立账号目录。project 模式保留服务器的 `WEB_CODEX_BIN`、`WEB_CODEX_HOME` 与受限任务工作区；两者的部署设置见本页“主线与服务器部署模式”。

组合方式包括 `slot_broker`（默认）、`slot`、`broker`、`legacy`、`fixed_rebalance` 和 `target_weight`。
点击组合方式旁的“查看说明”打开动画弹窗，默认展示当前选择；可播放、暂停、逐步查看或拖动进度，
比较六种方式的资金分配、换仓、目标与实际持仓。独立槽位方式（`slot_broker`、`slot`）展示每日 TopN
进入槽位、次日开盘买入、信号日收盘卖出和“跌停，无法卖出”；槽位面积随资产涨跌，卖出现金留在原槽位。
这两种方式使用真实股票代码与示意行情、信号和资金；所有示例均独立于本次回测条件。
点击“使用此组合方式”才将预览选择带回表单；不兼容当前运行模式的组合仅可查看，单股模式不显示该入口。
运行模式包括 `curve` 组合净值、`assess` 交易评估和 `single` 单股调试；能力接口依据注册表禁用不兼容搭配。
四种信号组合使用固定 J×I 槽位；动态目标仓位不使用槽位，选择目标总仓位、最多持仓和调仓频率，
保持收盘后决策、下一交易日开盘执行与 T+1 的现有合同。固定组合只支持净值模式，填写股票代码、
权重（合计 100%，不自动归一化）和每天/周初/月初频率；直接回测一次，无需 SDK 账号。
固定组合的说明来源为 `user_fixed_allocation`，由服务器按用户配置生成。
单股模式使用独立 `build_single_signals` 接口和指定 .SH/.SZ 股票，不选择组合引擎。
固定组合与单股的显式股票也会在回测 worker 中校验本机股票目录，拒绝不存在、无名称、ST 或北交所股票。

填入策略要求、模型、日期、适用的组合参数、绩效目标和最多迭代次数。绩效目标在界面使用百分数，
API 使用小数；净值模式至少设置一个目标，交易评估只接受胜率目标。单股只验证运行有效性，产出有限正净值后
标记“单股验证通过”，不宣告组合达标。模型任务轮数限制为 1-20。新任务在仓库外的同一候选文件持续迭代，
回测产物进入仓库外 `codex-artifacts` 命名空间；仓库内旧路径只用于读取历史证据。
默认结构化生成与内部原生工具研究都使用独立 SDK 工作目录，后端执行静态筛查、隔离计算和固定条件的 canonical
作者回测链，读取真实摘要作为下一轮反馈；不由模型宣告收益或达标。

普通生成与原生研究通过公开合同 `strategy_design`，与本地及 companion plugin 技能统一按假设和实际
输入选择指标、横截面处理、市场状态与择时。完整能力目录保留，不预设方法组合或搜索顺序；空骨架默认
值不表达偏好，市场状态不必转成统一买入开关。带公式示例只按需用于接线，不注入必读的组合策略。
选择及适用替代的理由写入现有说明；`timing_selection` 保留模式与未知输入限制。固定条件、同策略迭代、
首次有效达标即停，不额外要求对照回测或候选池。

公开合同 `custom_cross_section` 明确自定义 feature 入口及边界：声明 `feature_scope="cross_section"`，
用 DataFrame helper 或 `compute_features(PanelView)` 返回自有对齐列，六种内置变换不是公式白名单。
作者须明确样本资格掩码、缺失值和分母、因果性、阶段所有权、图依赖与资源预算；无需额外 market specs
或 passthrough。`single/fixed_rebalance` 不支持该入口，合同保留未知输入状态，不改变固定引擎或迭代流程。
生成提示词使用显式公开作者合同、全部注册能力的业务目录、字段说明与中性公共例子，不读取完整 wiring 或内部源码。
模型反馈与用户历史通过字段投影，原始摘要、异常栈、内部路径、SDK thread ID 和执行 owner 不直接返回。
合格摘要必须完成且包含有效审计与合同证据，
回测日期、实际 `execution_contract` 与适用的组合参数须与任务一致；缺失证据、布尔指标或越界回撤/胜率不能达标。SDK 通信响应限制为 4 MiB，
发送失败、超时、取消或协议错误会关闭所属进程。
达标立即停止，无效回测和未达标任务不能保存为合格产物。所选模式、引擎与参数在所有迭代中固定，启用费用、排除 ST 和北交所；
行情、股票池前缀、offset 和其他执行条件沿用服务器配置。

后台当前一次运行一个生产任务，与 Web 回测及维护共享 SQLite 全局互斥。原生研究总窗口最多 600 秒，结构化生成每轮调用最多 600 秒，
回测沿用 `WEB_BACKTEST_TIMEOUT_SEC`；SDK 和回测分别受 worker RSS 限制，启动前预留两者预算及父进程内存，固定配置只预留回测 worker。
取消会清理所属进程树后释放互斥；服务崩溃后租约失效禁止旧任务继续发布。
“保存策略”仅适用于达标的组合净值任务，新隔离产物保存到个人策略库。原生研究在确认清理后自动保存，
页面恢复保存状态并提供“重跑已保存策略”，按本人产物引用走隔离回测，不需要模型再次生成。
自动保存与手动保存通过同一用户存储锁保持幂等；继续研究保留策略 ID，以原 revision 为条件发布新版本，旧版本不改写。
交易评估和单股调试可查看/下载运行配置，不提供源码下载，也不保存为组合策略。旧的可信安装记录仍可打开策略详情和“回测并导出缓存”。
新个人产物的普通目录、批量、缓存与导出全链尚待 P5/P7 验收，不能把个人产物 ID 当作可信策略名。

模型研究阶段可提交最多 6000 字符的补充要求；页面提示已提交，不把排队当作已应用。
完成后可继续原会话，服务器保留日期、模式、引擎、预算规则及绩效目标等固定条件。
原生组合达标任务须先完成保存才能继续，防止自动保存与下一轮研究发生版本竞争；保存失败可重试。
浏览器仅接收能否追问/继续的业务标志，不接收 SDK 会话 ID。切换访问令牌会清空旧结果并忽略旧身份的延迟响应。

全部 `/api/codex/*` 继承敏感 API 的 loopback/token、浏览器 Origin 和 `no-store` 规则：
`GET /status`、`POST /login`、`GET /capabilities`、`GET/POST /runs`、`GET /runs/<task_id>`、
`POST /runs/<task_id>/cancel`、`GET /runs/<task_id>/source`、`POST /runs/<task_id>/install`、
`POST /runs/<task_id>/message`、`POST /runs/<task_id>/continue`，以及 `/strategies` 下的本人产物查询、下载与重跑。
管理权限仍使用 `WEB_ADMIN_TOKEN`。Codex 可另用 `Authorization: Bearer ...` 验证普通用户，
用户身份由绝对路径 `WEB_CODEX_USERS_FILE` 指向的配置提供：顶层为 `version=1` 与 `users` 数组，
每个用户只有 `id` 和 64 位小写十六进制 `token_sha256`；实际高熵 token 留在用户手中，不提交到 Git。
重复身份/摘要、未知字段或损坏配置拒绝访问；每次请求重新检查。普通用户只能查询、取消和读取本人已登记任务，
不能发起服务器账号登录或访问维护 API。当前普通用户创建/重跑仍关闭；已归属且真实达标的隔离任务可保存到独立个人产物库。
多用户模式必须配置管理 token，匿名 loopback 也不获得管理权限。

管理员内部隔离预览与后续完整改造见
[P0–P7 执行计划](../docs/architecture/CODEX_WEB_STRATEGY_ISOLATION_EXECUTION_PLAN_2026-10-12.md)。
在仓库根目录构建 `docker build -f strategies/isolation/Dockerfile -t jshs-strategy-sandbox:20261030 .`，再从 `docker image inspect` 取得不可变
镜像 ID，显式配置 `WEB_CODEX_SANDBOX_IMAGE=sha256:<64 hex>`。新 Codex 任务统一使用隔离后端，不回到 trusted_operator。
构建上下文由同目录 `Dockerfile.dockerignore` 排除数据、凭据、输出和私有引擎；镜像仅复制 Dockerfile 明列的公开计算模块。
本地与容器共用批次类型、PanelView、DataFrame helper、参数和信号校验实现。升级后需重建镜像并更新固定镜像 ID。
SDK 工作目录、所有新任务候选与持久产物位于仓库外；旧任务证据仍可按原权限读取。
容器无主机挂载、无外网、非 root、只读根文件系统并受硬资源上限限制；禁用 Docker 日志持久化。
协议 v2 使用最多 1 MiB 的帧传输完整数组，并按解码存储累计预算；发送阻塞仍受取消/超时控制。
启动预留 SDK、可信回测 worker、容器与父进程预算。取消及父进程 EOF 会清理所属容器；不能确认清理时拒绝后续任务。
已接基础图、single、固定配置、逐日目标权重及高级数据消费者；完整金融与正式规模验收见执行计划。
native 隔离结果保存到个人产物库；`/api/codex/strategies` 提供本人列表、详情和内部重跑入口。显式 project 部署保留服务器任务的策略包安装，安装仍使用上传校验；安装后的运行仍受部署清单或隔离端口约束，不自动扩大可信源码范围。
现有 Web 执行入口按 `config/strategy-deployment.json` 的路径/哈希选择可信部署，其余合法用户源码走隔离端口。
部署方需要迁移可信策略目录时，可配置绝对路径 `WEB_STRATEGY_DEPLOYMENT_MANIFEST` 指向自有登记文件，
沿用 `version: 1` 与 `trusted_sources` 的逐项 `path`/`sha256` 合同。仓库外路径必须已登记且字节哈希匹配；
改源后拒绝执行，不能用此配置接收用户上传或让模型登记自身策略。登记文件只能由部署方管理。
传统管理员流程仍按可信上传边界运行；向普通用户发布须完成高级能力、保存后重跑和正式验收。

默认 native 模式使用 SDK 原生工具研究，保留现有 SDK 与配套 CLI；原结构化生成循环和研究模式开关已退役。
固定配置与已保存策略重跑只执行一次确定性回测。三种任务由 `codex_service.execute_run` 统一管理资源清理、
取消、终态和保存；普通用户入口及模型认证边界仍按现有验收状态控制。实验和回测快速返回作业编号，
由后端异步执行；固定条件、预算、幂等、取消与真实达标判断仍由后端控制。真实达标的组合净值策略在清理后自动保存，
交易评估和单股调试只提供结果与运行配置。原生会话仅恢复同一用户、同一工具合同的历史；原结构化生成历史不能直接恢复为原生会话。
当前托管认证尚待验收：本机操作者 OAuth 只用于本机技术验证，不作为商业或多用户托管服务上线依据。
`WEB_CODEX_DEPLOYMENT_MODE` 默认为 `local`；显式设置 `hosted` 或未知模式时，目前拒绝启动模型任务，
不能通过额外“已批准”开关自行放行。固定配置不调用模型，不受模型认证限制。
当前目标是少量团队成员共用 Web 入口和本机 Codex 运行时，成员仍使用独立 principal，不共用管理员 token。
团队内部部署保留 Python SDK；当前登录为个人 Plus/Pro，Business/Enterprise 的 Codex access token 不属于当前可用配置。
凭据适用范围、当前 SDK 兼容性和真实授权链须完成执行计划 P7.6/P7-G4；个人 OAuth 不能仅因使用者都是同事而自动通过。
商业/托管部署仍须采用适用的 API 认证或获准的 Sign in with ChatGPT 路径。
浏览器不得直连 App Server；内部使用 stdio，宿主代码执行保持关闭。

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

所有策略源码保存在项目根的 `strategy_library/`。每个可见 Web 名称有一份发布配置，引用 CLI 使用的同一个 Python 模块。下面是一个已有条目。

```text
strategy_library/
  generated/distinct100_board_spread.py
  published/assess_20261123_001/
    config.ini
    strategy.py
    strategy_description.json
    web_cache/artifact_generations/v1-schema-v2/
```

```ini
[strategy]
module = strategy.py
```

发布目录维护名称、说明和回测参数，配置可绑定包内源码或 `strategy_library/{builtin,custom,generated,validated}/` 的共享模块。描述的 `source.file` 使用包内相对路径或共享模块的仓库相对路径，`source.sha256` 绑定实际源码字节。旧迁移记录的 `source.original_file` 标明原生成模块。目录审计要求经过字节核对的迁移副本使用该共享绑定，原发布名和旧 CLI 别名继续解析到配置绑定的源码。

管理员上传仍接收自包含 ZIP。若四个源码分组中已有字节相同的模块，上传会直接绑定它；同名不同源码会报告冲突。全新上传的代码和配置一起安装到 `published/<名称>/`，CLI 也可显式选择这个包。重命名或删除共享模块的发布条目只作用于该发布目录；个人策略产物继续遵守原用户权限。Web 进程内执行仍要求部署清单中路径和源码哈希同时匹配。

**已有服务器升级。** Git 更新会安装新的共享源码和发布配置。停止 Web、批量回测与日更进程，在仓库根目录预检旧库中的本地缓存、来源记录和额外安装包，确认后执行迁移，再启动服务。

```powershell
python -m web.tools.migrate_strategy_library
python -m web.tools.migrate_strategy_library --apply
python tools/audit_web_strategy_drift.py --current-catalog
```

迁移按原名称移动本地文件，发现目的地冲突时在搬运前报出路径。中断后可重跑。自行设置 `WEB_STRATEGY_DEPLOYMENT_MANIFEST` 的部署需把已登记的旧路径映射到发布配置指向的模块，保留原登记的哈希。

策略库回测固定使用 `curve`。策略可在源码中声明实际账户净值和回撤上限，遵循收盘决策、下一官方交易日开盘执行与 T+1。
详情页的 `daily_holdings.json` 通过 `dynamic_portfolio` 呈现目标、实际仓位、现金、偏离和订单受阻原因，
`holdings_by_date` 记录实际持仓。严格开盘执行要求 `enable_volume_limit=0`。策略配置与报告字段见
[目标权重风控合同](../strategies/templates/reference/target_weight.md#实际账户-navdd-风控)。

缓存 reader 只接受 `current.json` 指向且通过 manifest、READY、schema、大小和 SHA-256
校验的 generation，不回退读取旧平面 `cache/`。失败回测也会原子发布仅含失败
`meta.json` 的 generation，从而隐藏上一轮成功结果；Web 不会因为当前源码或配置变化判定成功结果过期。
激活发布在 `current.json` 中一次提交代指针和本次尝试记录。`latest_attempt.json` 用于记录未激活的尝试，
或在摘除当前指针前保留最近尝试。有当前指针时，激活尝试直接从其 `latest_attempt` 字段读取。
Web 图表的基准和超额净值随代发布到 `benchmark.json`，日期与该代 `net_value.json` 对齐。旧代继续展示已保存的曲线。
目录、详情、健康检查和管理命令以同一次激活读取当前代和最近尝试。一次详情请求共用该代的元数据、净值和目录条目。
清理执行、回切与发布共用策略目录锁。回测失败后的兜底清理只作用于该任务记录的激活，保留随后回切的结果。
回测缓存发布后的租约续期写入失败会记录告警，已提交的成功结果继续作为当前代。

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
- `/factors`、`/factors/<name>`、`/factors/compare?names=a,b`：因子只读目录、研究证据与 2-4 个因子对比。
- `/strategy-production`：策略生产、新建任务、历史记录、已结束记录删除与缓存导出任务跟踪；兼容旧 `/codex` 链接，页面加载后自动转为新地址并保留查询参数。
- `/admin`：受限策略安装/可恢复删除、使用 TuShare 更新 Panel、版本检查和 GitHub fast-forward 更新。

策略生产页默认打开“新建策略”，历史与正在运行的记录需从左侧主动选择，轮询不会自动切到旧任务。
最多回测次数默认 20 次、允许 1–40 次，前后端同步校验；project 按有效回测计数，native 按提交回测计数，页面按实际模式显示。固定权重组合只回测 1 次。
结果页保留回测、日志和运行配置，不提供策略代码查看与下载。受鉴权的
`GET /api/codex/runs/<task_id>/config` 只返回运行配置；原 `/source` 接口已移除。
运行模式与组合方式收在默认折叠的高级设置中；组合方式只提供“独立槽位”“固定权重再平衡”“动态目标权重”，持仓规则教学演示使用相同名称。
内部配置与 API 仍使用 `slot_broker`、`fixed_rebalance`、`target_weight`；命令行引擎支持范围不受页面选择限制。
页面将账号连接与执行状态表述为策略服务登录和服务状态，提交任务仍须通过实际服务认证。

策略目录和详情页通过区间弹窗发起回测，并跟踪服务端返回的任务标识。已打开的详情页固定首次读取的回测结果，净值、延迟加载的持仓与成交、复盘以及报告均使用这次结果。新回测完成时页面会提示，点击“更多 → 刷新数据”或刷新浏览器后才切换到最新结果。已清理的版本提示刷新。
详情响应的 `cache_generation_id` 可作为 `?generation=...` 传给策略结果与报告接口。省略参数时读取当前版本，指定的版本不可用时返回 HTTP 409。
勾选 2-4 个策略后可进入独立对比页，也可在对比页直接打开“选择策略”。索引默认每页 8 条，可切换 16/32 条或“全部指标”视图；
搜索、分类、排序、页码和视图保留在 URL 中，从详情返回可恢复。展开索引后可用 J/K 切换策略、空格加入对比、Esc 收起。
详情按需加载各页签的数据，并保留已访问页签的表格状态。工作台继续支持明暗主题和手机布局。
索引与指标表都提供舒适／紧凑密度切换。详情以“重新回测”为主要操作，结果信息与刷新收在“更多”中，
图表工具栏支持日期定位、基准／超额开关和区间交互。对比页在同一请求中读取各策略选定版本的曲线和评分。
评分失败时曲线和热力图仍可查看，“重试评分”沿用页面已打开的各个版本。桌面摘要随已选策略数量安排列数。

桌面档案目录在滚动时保持可用，方向键及 Home/End 可切换分区，点击“页首”返回档案封面。
手机端通过档案目录选择六个分区。持仓日期工具栏随内容自然排布，避免预留整块空白。
研究诊断的市场适应性、回撤与交易分布，以及持仓页当日成交和规则页指标公式默认收起，按需展开。
原有子锚点链接继续有效，会打开相应页签和折叠面板；更换策略时恢复默认展开状态。
普通研究页面用“回测结果可用／不可用”等状态说明替代缓存术语。详情、任务中心、回测提交、目录预览与
历史研究中的工程错误只显示用户可理解的摘要；原始路径、manifest、SHA-256、schema 与租约信息需点击
“技术详情（排查用）”后查看。回测失败和重试入口仍可见，原始服务端错误与结果校验规则保持不变。

策略目录以搜索、策略卡片和指标表为主。风格、持仓、状态、来源与区间筛选集中在“筛选”中，
已选条件始终显示为可单独移除的标签，收起筛选不清空条件，URL 恢复规则不变。“研究聚焦”在策略索引右侧，
未选择时显示筛选概况，点击名称后展示对应策略；可左右切换策略、查看净值和打开完整档案。
对比栏只保留已选策略操作，“回测全部”统一放在页头回测菜单。
手机和平板勾选策略后，紧凑对比栏固定在底部；已选名称可横向查看，清空后收起。

因子状态、过期原因和处理建议使用中文；缺失指标显示“未生成”，零值不视为缺失。详情先说明结果可用性和
静态股票池限制，合同、有效性与历史版本集中到“研究记录”，保留原有页签深链接。对比页可原位选择因子，
无选择或目录数量不足时显示操作指引；仅在研究合同可比时展示共享日期轴的 RankIC 图与统一颜色幅度的衰减热图。
全局面包屑显示实际所在页面，详情加载后使用真实策略／因子标题。逐页视觉验证范围见
[前端说明](frontend/README.md#页面阅读与视觉验证)。

功能区统一使用索引原型的开放式阅读版式，不再加载旧工作台卡片样式。绩效页优先显示累计收益、年化收益、
最大回撤三项指标及简短解释；Sharpe、Calmar、胜率、交易次数与年化波动收在“更多指标与说明”中。
目录与详情共用全周期年化收益。以初始净值 1 为基准，取截至该次回测实际结束日的最后净值，按
`期末净值 ** (250 / 实际净值点数) - 1` 折算。少于两个点时显示缺失。历史缓存使用同一算法。
绩效页保留轻量图表工具栏，
净值图默认突出策略本身，“基准”和“超额”可分别开关，切换曲线或坐标保留当前缩放区间。
“查看日期”模式下悬停预览净值，点击固定日期并同步持仓焦点；方向键逐日定位，Esc 解除固定。
绩效图十字光标同时显示策略当日涨跌幅、当日持仓股票的名称/代码及浮动盈亏金额、比例。日涨跌使用完整净值序列的相邻交易日计算，切换显示区间不会重置首个可见日期的涨跌；全周期首日按初始净值 1 计算。
持仓盈亏表示截至该日尚未平仓头寸的浮动盈亏，同一股票跨槽位合并金额，比例按合计成本计算。空仓、未提供数据、加载失败和部分盈亏字段缺失分别处理，缺失值不补零。首次查看时加载一次完整持仓历史并复用；失败可点击“重试持仓”，结果版本不一致时提示刷新。
净值图采用交易软件的直接框选交互：默认左键拖动绘制矩形，拖动时预览统计，松开后保留选区和统计卡片；
再次拖动重新框选，右键或 Esc 清除，双击复位。单击定位日期，Ctrl + 滚轮围绕鼠标位置缩放。
统计包含起止日期、区间收益、最大回撤、首末净值、最高／最低净值、振幅和上涨／下跌／持平天数，支持放大选区。
振幅为最高净值除以最低净值减一；涨跌天数按相邻净值点计数。矩形左右边界确定统计日期，统计使用两端之间的完整净值序列。
“框选统计”工具还支持点击两个端点；“日期范围”可输入日期，并提供“当前视野”“最近20日”等精确调整操作。
摘要、框选和日期区间使用相同的收益与最大回撤口径。区间从回测首日开始且提供了初始净值时，以初始净值为基准。其他区间以所选首日净值为基准。日期选择至少需要两个净值点，非交易日取输入范围内的实际交易日。
鼠标／触屏框选使用指针捕获，移出图面松开仍可完成选择；窄屏将统计卡片放在图下，全屏保留统计与清除入口。
目录的“研究聚焦”侧栏可按需展开，点击名称或“预览第一条”后展示对应策略；左右箭头按当前筛选与排序循环切换。
有可用回测结果时，净值大图加载完整日期和净值，
可悬停、点击或滑动日期条查看单日净值，也支持直接拖动框选统计。焦点在切换区时左右键切换策略，
焦点在图面或日期条时逐日查看，右键或 Esc 清除框选。
最近信号使用统一的买入／卖出卡片，分别呈现日期、股票名称与代码；原始数据与收益计算口径不变。
净值工具栏的“历史情景”提供 2015 杠杆牛转熊、2016 熔断、2018 贸易摩擦下行、2021 抱团股调整、
2024 微盘流动性冲击五个固定区间。选择后复用区间分析和图表缩放；显示完整／部分覆盖，无至少两个
净值点时禁用。详情切换到完整曲线后选择情景，收益和回撤均从区间内首个净值点计算，未额外模拟成交冲击。

每次成功重跑都会发布本轮的净值、成交与持仓，即使参数、行情和策略与上次相同。策略详情的图表、成交、持仓和报告跟随打开详情时的版本。刷新详情会读取最新版本。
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

生产构建先在临时目录完成类型检查与资源校验，最后原子切换 manifest；失败时继续服务
当前版本，并保留旧哈希资源供已打开的页面使用。不要手动清空在线 `dist`。
Nginx 的独立静态副本必须配置缺失资源回源 Flask，避免入口更新后静态目录仍是旧版；
部署片段与回归命令见 [前端发布说明](frontend/README.md#验证与构建)。

Flask 开发代理：

```powershell
$env:WEB_VUE_DEV_SERVER="http://127.0.0.1:5173"
python -m web
```

## 交易日自动更新

Linux 宿主机使用 `web/systemd/fast-backtest-daily-refresh.timer`，在 **Asia/Shanghai 每日 20:00**
唤起 `python -m web.daily_refresh`。执行前从 TuShare 查询当日 SSE 交易所日历，休市跳过；
日历不可用或响应不完整则失败重试，不把未知日期当作休市。定时器使用 `Persistent=true`，停机期间
错过触发后会补触发一次；目标为最近已到北京时间 20:00 的日期，凌晨补触发不会读取未收盘的当天。
目标日期为休市日时跳过，不补跑更早的历史批次；同日已完成或休市的任务不会重复执行。

执行顺序：取得现有 Web 维护互斥，调用正式增量更新命令（`--verify`，下载并发 2），确认已发布
manifest 最新日期达到目标日，再枚举全部已安装策略并依名称排序，逐个回测。已更新到目标日的
Panel 不重复合并。回测保留当前 generation 的起点；新策略采用自身配置起点。结束日推进到目标
交易日，其他交易参数和完整预读保持原样。回测仍通过正式队列和 generation 发布；固定一个
worker、每个进程只运行一个策略，先清理进程再释放槽位。Web 页面可查询原有行情更新和回测进度。

默认终止和重试边界：

- 行情更新连续 10 分钟无输出/进展，或总耗时达到 1 小时，终止本次更新。
- 单策略最多 15 分钟；有空槽但内存不足最多等待 10 分钟。批量协调连续 17 分钟无进展，
  或整批达到 4 小时，终止所属进程树。
- 已有 Web 任务占用互斥时最多等待 30 分钟；不会终止其他请求的进程。
- 每阶段最多尝试 3 次，失败后先清理所属进程树、回收槽位，再等待 60 秒、120 秒重试。
  回测只重试失败或未完成的策略；手动取消后不自动重试。行情最终失败不会启动回测。
- systemd 对整个服务保留 12 小时硬上限，`KillMode=control-group` 清理全部所属进程。
  OOM/信号/服务超时导致异常退出时，120 秒后重新启动，24 小时最多启动 3 次；普通最终失败不会
  触发额外整批重跑。异常恢复只复用日期、源码和配置未变化策略的已记录成功结果。

部署示例针对当前 `ubuntu` 用户及其项目目录；其他宿主机先调整 unit 中路径和用户，
并复用 Web 的行情路径、任务 SQLite、TuShare 凭据及内存环境配置。凭据文件由宿主机管理。
服务模板允许 3 GiB RAM、4 GiB swap，保留 1536 MiB `MemoryHigh` 与独立 worker RSS/准入保护。

```bash
# 只读核对目标日期、全部策略窗口及超时，不请求网络、不启动任务
.venv/bin/python -m web.daily_refresh --date 20261016 --plan

sudo install -m 0644 web/systemd/fast-backtest-daily-refresh.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now fast-backtest-daily-refresh.timer
systemctl list-timers fast-backtest-daily-refresh.timer
journalctl -u fast-backtest-daily-refresh.service -n 100 --no-pager
cat output/daily-refresh/latest.json
```

每日状态及各阶段错误尾部写入 `output/daily-refresh/YYYYMMDD/status.json`；`latest.json` 为最近任务。
SQLite 保留正式回测 task_id 与逐策略结果，单实例文件锁避免重复启动；任务日志进入 journal。
可用 `sudo systemctl stop fast-backtest-daily-refresh.service` 停止当前运行，
`sudo systemctl disable --now fast-backtest-daily-refresh.timer` 停用后续调度。

## 维护台

“更新数据”调用 `tools/update_panel_online.py --mode auto`，逐交易日从 TuShare `daily` 采集全市场行情，
并获取原始扩展字段。已有可用 Panel 时增量默认复核最近 5 个开放交易日；首次构建使用配置的交易日起点。
输出沿用当前 `panel.path` 的 Parquet、manifest 和两个 CSV sidecar，使用同一在线采集器。
维护需要显式 `TUSHARE_TOKEN`；请求带限流和重试，日常回测继续消费本地文件。

接口响应断点位于行情旁的隐藏暂存目录；full 重跑可复用有效历史响应，incremental 会重取选中日期。
全量通过共享写缓冲追加较大的分桶段；增量只排序本次数据，旧历史单遍读取后有序归并。
不将全部日期一次性装入内存，CLI 的 `--merge-buffer-mb` 默认写缓冲为 64 MiB。
`--verify` 额外复读候选文件，输入、键、行序和 OHLCV 检查在构建过程中保留。
`--dry-run` 仅输出计划，不请求供应商、不发布数据，也不创建下载断点。
发布失败会恢复旧行情文件。强制中断留下恢复记录时，下一次实际更新会先处理该记录。
详细模式、字段、断点和发布恢复见 [工具说明](../tools/README.md#panel-重建与更新)。

“更新数据”面板提供控制台形式的实时日志，逐行打印阶段、已完成交易日、本日与累计行情条数、
完成数量/总数、百分比、耗时和重试；失败原因也保留在控制台。输出由更新程序立即刷新，页面每 2 秒读取
最近日志并自动跟随；向上滚动查看时暂停跟随。并发下载每完成一个交易日即打印，不等待更早的慢请求。
面板同时显示本地已保存的最新行情日期，结束后自动刷新日期。直接运行脚本同样打印日志，`--quiet` 隐藏普通进度。
更新目标遵循 `[panel].path` / `PRICE_PANEL_PATH`；试运行只输出计划，不改写最新行情日期。
没有可读取的本地行情元数据时显示“暂无可用行情日期”，失败详情保留在任务记录中。

“行情异常”显示最近一次采集发现的 OHLC 关系异常总数、日期、股票代码、原始开高低收与原因，
每页 20 条，支持翻页和刷新。采集中自动更新，完成或失败后仍保留；CLI 采集生成的报告也可在此查看。
完整明细来自行情旁的 `.anomalies.csv`，轮询只读取小型 JSON 摘要，不扫描 Panel；
`GET /api/admin/data-anomalies?offset=0&limit=20` 沿用管理授权，每页上限 100，不接受客户端文件路径。
新采集任务开始后切换为该任务报告，过期的明细响应不覆盖新任务。

策略上传只接受包含完整策略包的 `.zip`，并执行路径、文件数/大小、静态源码风险筛查和策略合同校验；覆盖与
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
完整 ZIP 包安装成功后出现在 `/` 的策略目录和 `/admin` 的服务器策略列表中；单个 `.py` 上传不受支持。远程维护必须通过 TLS 终止的可信反向代理或受控 VPN 访问，并使用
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
`X-Web-Admin-Token` 请求头中提供管理令牌；普通策略服务可使用独立访问令牌。浏览器敏感请求
只接受同源 `Origin`，或 `WEB_CORS_ORIGINS` 中逐项列出的可信来源；通配符不授予敏感接口权限。无
`Origin` 的 CLI 和 Flask test client 保持兼容。版本更新要求 GitHub remote、clean
worktree、非 detached branch、无分叉，并且只执行 fast-forward；更新完成后可能需要重启服务。

主 Vue 前端分别保存访问令牌和管理令牌；策略服务优先发送 `X-Web-Access-Token`，未保存访问令牌时
可使用当前会话管理令牌。后台只发送 `X-Web-Admin-Token`，访问令牌不会覆盖管理令牌。
图表依赖由 Vite 构建并随前端产物提供，不加载外部 CDN 脚本。

### 版本更新后自动重启

直接通过 `python -m web` 启动并由 systemd 托管的单进程服务，可以安装以下 drop-in：

```bash
sudo install -D -m 0644 web/systemd/fast-backtest-web-auto-restart.conf \
  /etc/systemd/system/fast-backtest-web.service.d/70-auto-restart.conf
sudo systemctl daemon-reload
sudo systemctl restart fast-backtest-web.service
```

配置设置 `WEB_GITHUB_UPDATE_AUTO_RESTART=1` 和 `Restart=always`。进程必须同时具备 systemd 的
`INVOCATION_ID`，且 `SYSTEMD_EXEC_PID` 与当前 PID 一致；未启用、直接命令行启动、Windows 或 fork
出来的 WSGI worker 保留手动重启方式，不会自行退出。

只有成功快进且 HEAD 实际改变时才安排重启。更新结果及维护任务先持久化，再向当前主进程发送
SIGTERM，由 systemd 拉起新版本。重启等待期间继续允许读取状态，新的写请求返回 503 与
`Retry-After: 3`；失败、无更新、取消、丢失租约或结果未成功保存时不自动重启。管理后台会说明当前
部署采用自动还是手动重启，自动重启期间页面可能短暂断开，恢复后刷新即可。

自动重启只负责让已写入的代码生效，依赖安装和前端构建仍按生产部署流程准备。
### 本地主机发布

本地使用 `python tools/publish_strategy.py --strategy-dir <目录>` 调用现有上传接口；
`--backtest --wait` 可继续提交回测并查询同一 task id。工具支持离线预检、显式覆盖和 JSON 报告，
详见 [发布工具](../tools/README.md#本地策略发布到服务器)。
服务器使用 `WEB_ADMIN_TOKEN` 验证 `X-Web-Admin-Token`；上传包、静态检查、回测队列及互斥规则保持不变。
上传不会自动登记可信源码，服务器须配置好现有隔离执行端口或由部署方维护可信清单。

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
- `GET /api/strategies/compare/enhanced?names=a,b` 返回共同收益交易日、等权净值、相关矩阵和评分。加 `view=page` 一起取得按策略名索引的 `curves`、`generations`、增强结果 `comparison` 和可为空的 `score_error`。两种视图均可按名称顺序重复传入 `generation` 固定各自版本，例如 `generation=run-a&generation=run-b`。空值选择当前版本。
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


横截面框架计算统一使用 `cross_section_specs`：`rank` 按需输出名次、百分位及有效样本数，
聚合、标准化和 OLS/WLS 中性化使用同一份样本合同，并编译为现有 FeatureGraph 日期节点。
`CrossSectionSampleSpec` 与 `cross_section_sample_mask` 公开给自定义公式复用；所有参数与默认口径
见 `strategies/templates/CAPABILITY_WIRING.md`。旧声明入口已删除，存量策略显式迁移原数学参数。
可选 `--panel-debug-stock <代码>` 在完整 panel 计算后导出指定股票特征与信号，Web 提供相同查看入口；
计算股票池和绩效目标保持固定。不会增加必做实验、候选池或改变首次有效达标即停。

## 主线与服务器部署模式

策略生产默认 `WEB_CODEX_EXECUTION_MODE=native`。保留原服务器项目会话与 systemd 诊断能力时显式设置 `WEB_CODEX_EXECUTION_MODE=project`，并沿用现有会话内存、worker 与 swap 保护配置。两种模式的次数默认 20、上限 40；project 按有效回测计数并另计工程修复预算。源码接口不提供 Web 下载，运行配置仍可查看。

Web 维护台与 CLI 完整下载均按交易日使用 `daily`，`--full-source daily` 保留为现有维护命令的参数。新增字段、接口断点和低内存合并由更新脚本直接处理；输出仍为现有 `panel.path` 的 Parquet 文件和配套 CSV。详细用法见 `tools/README.md`。
