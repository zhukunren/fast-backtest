# Web 任务、结果与产物发布

## Codex 任务

Web `/codex` 策略生产由 `web/domains/codex/routes.py`、`codex_service.py` 与独立 SDK worker 所有。
默认 native 模式通过原生工具研究。`codex_service.execute_run` 为两种模式提供同一个固定组合执行入口，
统一校验候选、执行一次回测并写入反馈和产物。已保存候选复用同一入口，项目模式在开始回测前执行内存准入。
两种模式使用 `codex_run_state.finalize` 检查取消与租约，
项目模式的结束活动与终态在同一事务中提交。后端固定条件、预算和 canonical 回测反馈，长实验和回测由后台作业执行。
`web/domains/codex/requests/request_contract.py` 管理固定请求、引擎选择与配置覆盖，`web/domains/codex/requests/contract.py` 管理候选内容、提示与回测反馈。
原生研究与项目会话的 SDK 桥共用 `web/domains/codex/execution/process_transport.py` 的响应边界、内存监测、超时与进程关闭，
各桥处理自己的控制消息和进度事件。
生成与回测/维护共享 SQLite 互斥和租约。新任务始终隔离，合格组合策略保存到仓库外个人产物库；
Codex 历史任务使用只读接口，保存候选经过隔离产物合同。

`strategies/isolation/` 在 Linux 容器内加载和计算候选，
主机代理通过数据协议调用原会话与交易引擎；绑定容器会话的计划与不可信节点不进入跨请求缓存。
父进程及 EOF 回调清理所属容器，资源无法确认清理时阻止新任务。预览候选位于仓库外且不能安装进可信库。

实际编译图在隔离回测前执行行为探针，未来引用、列覆写和非法信号/排序值使该轮无效。
新任务候选、产物和账号目录均移出仓库；容器归属与待清理标记持久化，租约失效后确认回收才接新任务。

任务读取、归属检查、产物路径、取消和终态由 `web/domains/codex/sessions/run_state.py` 管理。
删除任务、解除对话关联和绑定已有任务使用 `SQLiteTaskStore` 的记录接口，在各自的写事务中更新任务与对话。
提交和研究控制器各自接收所需的执行回调和资源设置。页面消费个人产物响应、隔离重跑与追问/继续接口，
只展示业务能力标志。个人产物写入有进程锁，继续研究以原 revision 为条件更新同一策略；达标自动保存未完成时不能继续。
当前选择为少量团队成员使用本机 Codex、个人 Plus/Pro 登录；成员权限与任务归属仍独立。
托管认证尚未实施验收，hosted/未知部署模式拒绝模型任务；本机操作者 OAuth 不作为托管上线依据。

## 回测结果

`run_prepared_backtest()` 返回 schema version 2 的 `RunResult`：

- `identity/request/diagnostics/timings_sec/provenance/duration_sec` 是 run 级事实；
- `CurvePayload` 持有 decision artifacts、equity curve、metrics 和 execution；
- `AssessPayload` 持有 summary、decision artifacts 和 execution；
- `SinglePayload` 持有单票 frame；
- `VectorizedExecutionArtifacts` 显式持有 src/trading/processed frames、交易段、风控和成本表；
- `LedgerExecutionArtifacts` 显式持有 orders、fills、risk orders/fills、rejections、daily state 和
  position snapshots；`backtest.result.contracts.merge_ledger_rejections` 统一合并普通未成交订单和
  shadow rejection，`portfolio_rejections.csv` 是其独立审计投影。
- `RebalanceExecutionArtifacts` 显式持有权益、订单、成交、日状态和持仓。

读侧按 payload/execution 类型收窄后读取字段。运行结果不再使用可选容器、反射 accessor 或
`DataFrame.attrs` 传递账本事实。

## Web 服务与后台任务

`web/execution.py` 调用 session facade，只接受 `RunResult`。`web/exporter.py` 从显式
payload/execution 生成净值、交易、订单、持仓和 market-state JSON。CSV 输出由
`backtest.reporting.write_run_result_outputs()` 统一投影，并返回本次实际写入的精确路径集合。

每日持仓投影由 `web/exports/holdings.py` 保留稳定入口并负责 execution 分派；内部
`web/holdings/common.py`、`slot_like.py`、`broker.py` 和 `target_weight.py` 分别拥有共享规范化/账户汇总、
slot/legacy processed-frame、ledger snapshot/fill，以及动态目标/实际账户投影。动态 payload 以
`portfolio_mode=target_weight` 和版本化 `dynamic_portfolio` 将目标、实际仓位、现金、偏离与拒单原因分开，
不把目标表伪装成持仓表。实现模块保持单向依赖，
不通过包级 compatibility re-export 暴露内部 helper。

命令行大批量执行由 `tools/_support/strategies/strategy_batch_runner.py` 持有有限 worker 进程；
`strategy_batch_ledger.py` 以任务行为单位持久化源码身份、状态和结果，schema-v2 checkpoint 只投影计数。
`strategy_batch_worker.py` 从父进程管道接收冻结配置，每项通过既有 `prepare_backtest` / `run_prepared_backtest`
执行独立策略与账户；不注入跨策略特征缓存。`data/batch_panel_inputs.py` 显式拥有只读行情映射及租约，
经 `BacktestContext.market_inputs` 进入原 panel 准备边界，复用既有 `PanelHotStore`，标准配置仍为 parquet。
无 PIT/声明式附加数据的输入可直接复用封存行情与目录注解；需要逐项对齐时复制原始输入，再走既有对齐与封存流程。
映射留存受字节/数量预算约束，磁盘默认最多 16 种输入视图，额外形状仍通过 canonical Parquet reader 执行。
这些资源只覆盖受信本地批量任务，不能替代 Web 任意代码隔离或改变作者公式所有权。

策略库元数据与运行时边界分别由以下 owner 管理：`web/library/metadata_contract.py` 负责本地源码
identity、目录边界和描述 manifest 的 schema/hash 校验；`web/library/metadata.py` 保留目录级 facade，
`web/library/runtime.py` 保留单策略执行、缓存 identity、日期预检和失败状态发布。
批量提交统一进入 `web.library.queue_runtime.submit_library_backtest`。Web 查询和取消按 SQLite 队列的 task id 定位，
维护互斥响应直接从同一个队列读取活跃任务。

Web API 使用 `web/tasks/backtest_queue.py` 在同一 SQLite task store 中持久化独立 task id、有限队列和
跨本机 WSGI 进程的 worker 槽位；排队及运行请求均与维护任务互斥。同一策略不能重复入队。
过期任务由 `SQLiteTaskStore` 在准入和槽位事务中核对。队列通过 `SharedProgressState.start_task`
注册排队租约，并在同一事务内检查维护互斥、容量和策略去重。等待重启期间阻止新请求入队。
`web/library/queue_runtime.py` 调度 `web/library/worker_process.py` 的独立子进程，并按请求输入顺序
提交结果；`web/library/worker.py` 在同一请求内复用基础配置、股票列表和一个有界 RuntimeHost。
进程消息由 `web/library/worker_contract.py` 的 version 1 setup/job/shutdown/result 合同拥有，编码和接收
均校验版本、字段、日期、预算及有限数值；重复 JSON 键和非有限 JSON 常量被拒绝。子进程拒绝 task 不匹配
及重放 job，父进程验证结果的 task/job/name 后才消费文件。队列通过 `LibraryWorkerHandle` /
`LibraryWorkerFactory` Protocol 调度；worker 通过 `TaskLease.worker_binding()` 与
`SharedProgressState.attach_worker()` 传递所有权，使用公开的 `run_library_strategy` / `publish_library_failure`
执行和发布失败。状态存储通过 `task_store` 暴露，租约导出和重新附着都检查当前 owner。
Codex 和回测队列共用 task store 的取消事务。事务核对 task id 和调用方权限，保留原心跳时间，包括
时间戳只保存在 SQLite 列中的旧记录。回测队列在事务内先将已过期的任务记为执行失败，再处理活跃任务的取消。
业务通过 state 读取任务，预算、幂等与终态更新通过 `TaskLease.mutate()` 进入已有 owner 事务。
Web 请求和交易日自动回测在所属进程结束后共用 `WebBacktestQueue.finish()`。该入口通过
`TaskLease.finalize()` 在同一写事务内检查租约、读取取消标记、保存终态及清零活动 worker 数。
后台进度由显式任务租约写入。Codex 保存或安装后的元数据更新在同一事务内核对已结束的任务 ID。
Codex 正式回测与实验通过 `web/domains/codex/execution/worker_process.py` 启动同一种 worker。父端统一结束进程树和关闭管道。
具名沙箱先登记再启动，进程启动或写诊断报告失败也会确认回收。策略生产、追问和诊断共用内存等待与取消检查。
追问的 FIFO/序列与队列上限仍由业务回调判定，存储 owner 执行原子的行更新；隔离恢复先按原顺序
删除具名容器，再在事务内核对 owner 与名称并清除 pending 标志，冲突不提交空事务。
每次策略执行仍使用新的 session/context，worker 不跨请求复用，每项结束收集循环引用。
策略库默认 1 个 worker、6 GiB 进程预算，内部线程为 1；只有外层上限为 1 时才接受显式内部线程配置。
`web/tasks/worker_memory.py` 读取 Windows 可提交额度；准入同时保留物理启动余量与完整 commit 预算，
未知 commit 回到完整物理预算。父进程监测进程树 RSS、私有 commit、Windows 历史峰值和持续系统压力，
结果中的 `worker.memory` 记录用量与峰值。内存未知或预算不足时不启动新进程，
超时和取消均清理所属进程树，清理完成后释放槽位及维护互斥。配置与 API 见 `web/README.md`。

策略分析助手的模型会话身份、诊断结果和回复状态由 `web.assistant.store` 写入。
各项写入使用 `TaskLease.read_owned` 在同一事务检查租约时效与所有权，并核对在途任务和取消状态。
请求编号在 `reserve_turn` 的写入事务内复核。请求已登记时返回已有会话，只有成功登记新请求才启动模型。
诊断下载使用已登记在回复中的结果。请求去重清单负责调度。
每轮 SDK 桥在处理诊断回测前关闭，任务退出统一释放持有的租约。

两段导出保留：`execute_web_backtest()` 先调用 `export_run()` 写本轮 Web 数据，随后
`_run_single()` 在有效 task lease 内保存策略 CSV 并发布正式 immutable generation。
取消请求与 publication 的 owner 检查在 SQLite 事务内排序；过期或已取消 owner 不能更新正式缓存。
每次成功回测从本轮 `RunResult` 生成净值、成交、持仓、基准及结果摘要，校验完成后激活这一代。
策略、参数与行情身份和上次相同时也发布本轮计算值。历史版本按原 generation ID 读取，继续校验其 manifest 和产物哈希。
激活发布和只记录尝试共用暂存、校验与安装。目录、详情、健康检查和缓存管理通过
`web.cache.generation.read_web_cache_state()` 绑定同一次激活的当前代与最近尝试。管理检查复核磁盘上的
manifest 与产物。激活时尝试记录随 `current.json` 原子提交，独立尝试文件用于未激活记录和摘除指针时保留历史。
失败发布的兜底清理在策略目录锁内比对代次、manifest 哈希与激活 ID，同一代重新激活也能保护新指针。
这些 owner 不复制 catalog/detail/health 或 schema-v2 缓存语义，也不提供不可信策略沙箱。

策略库洞察实现位于 `web/insights/`：`metrics.py` 负责派生指标，
`strategy_analysis.py` 负责策略/市场态分析和增强比较，`holding_review.py` 负责持仓交易复盘，
`health.py` 负责源码与缓存健康状态。四个模块由 `server.py`、任务 owner 和报表入口按职责直接
调用；生产包不存在聚合 `web.library` facade，也不通过 compatibility re-export 暴露第二套实现。

Web catalog、详情、缓存身份、健康检查和执行均使用发布配置声明的源码。仓库策略引用统一库模块，上传包可声明包内相对路径。发布和部署执行信任是两个不同的决定。运行时按条目的配置和源码
进入对应的统一执行路径。活动 Web 产品源码不定义或调用 `_add_features()`、
`_add_market_source_features()`，不暴露逐股批量信号函数，也没有信号阶段特征回退。

## 维护与发布

维护路由直接调用 `web/operations/data.py` 和 `web/operations/repository.py`，
分别执行固定的数据/panel 任务与 GitHub fast-forward 更新，
`web/strategies/admin_service.py` 负责校验、安装、覆盖归档和可恢复删除策略，
`web/operations/common.py` 保存共享任务原语。`web/http/security.py` 为 admin、策略 config、cache 删除、
日志、run-event、回测启动和状态 API 提供同一授权并禁止缓存
边界：默认要求 loopback 绑定、loopback 调用与 loopback 请求 Host，对外绑定或经反向代理对外服务
必须配置 `WEB_ADMIN_TOKEN`。TLS 反代用 `WEB_PUBLIC_ORIGIN` 显式声明公开同源，授权不信任代理转发头；
浏览器敏感请求还可来自 `WEB_CORS_ORIGINS` 显式 allowlist。Vue 会话 token 保存在 session storage；
前端 bundle 与 CSP 合同由构建门禁锁定。该边界不提供通用命令或任意文件 API。
策略上传的 AST/合同检查只是可信管理员代码的静态风险筛查，不是沙箱；上传策略执行时继承 Web
服务进程的文件、网络和凭据权限，因此 token 等价于代码执行凭据。远程维护要求 TLS 或受控 VPN/
可信反向代理、高熵 token、限速和受保护审计日志；不可信代码执行不在当前产品边界内。

回测/维护进度、owner lease 和互斥记录由 `web.tasks.progress` 持久化到本地 SQLite；
队列调度器与独立 worker 只通过
`TaskLease` 写状态，策略状态读取必须携带提交时返回的 task id，不存在无 task id 的全局进度 API。
该存储服务本地审计、stale-owner 恢复和写入所有权检查，
不把线程并发解释为策略隔离。development 限制 loopback，启用 threaded Flask 并固定
`use_reloader=False`；production 拒绝 debug、短 token 和 dev frontend，使用 Waitress，线程数由
`WEB_THREADS` 控制（默认 4、范围 1 至 64），并清除不可信代理头。同机外部 WSGI worker 共享
`WEB_TASK_STATE_DB` 时由 SQLite owner lease 和事务互斥协调；跨主机协调以及不可信策略的文件、网络、
凭据和资源隔离只能由部署层独立进程、容器或外部服务提供。SQLite、静态检查、线程池和 owner lease
均不是策略沙箱。

Codex 项目任务使用提交后结束回合的串行回测协议：宿主机保存源码快照并确认提交，
释放项目会话进程树后执行固定条件回测，再恢复同一线程提供反馈。待执行请求及已提交结果
保存在不可由项目代理写入的宿主机日志中，通过 `request_id` 去重；恢复先处理待执行请求。
内存未知或不足时在任务总时长内排队，保留源码快照且不消耗策略修复次数。
项目会话和正式回测各自的进程树内存上限、准入余量及取消/租约保护继续生效。

V1 后端 writer 在写入点返回包含 physical path、stable relative path、catalog key 和 required 的
`ArtifactSource`。`ArtifactSpec` 冻结 owner、schema、writer/reader、generation rule、media type、
受限 exact/template path rule 和 cardinality；路径只正向验证显式 key，不再决定语义。生产
`src/app/`、reporting/runtime 和 Web 主链不调用路径反推 adapter。

写盘产物继续使用 `v1-schema-v2` release 隔离目录：先写 `.staging/<run_id>`，校验
key/path/cardinality/catalog/schema/size/hash，写入 `manifest.json` 与 `READY.json`，再 rename
为 immutable `generations/<run_id>`，最后原子替换 `current.json`。reader 会同时验证
manifest/READY/current 身份、协议版本和文件 hash；旧 READY generation 可用显式管理命令回切。
`activate` 只证明既有 generation 的 reader/writer、hash 和 current 指针原语；它不切换旧代码、依赖、
配置或 schema，也不是完整 release rollback。完整回滚证据属于独立的发布流程。
本轮没有改变 manifest shape、`GENERATION_PROTOCOL_VERSION=1` 或 `RELEASE_ID=v1-schema-v2`。

工具显式调用 `project_run_result_artifacts(defer_publish=False, ...)` 在 reporting 完成后发布
`scope=run_result_only`；application session 延迟到
run metadata、compiled plan、research audit、robustness 和 artifact manifest 全部完成，再发布
`scope=session_complete`。协议失败时 session fail closed，旧 current 不变。完成后仍会追加的
`run_log`/`run_events` 是 `external_append_only`，不进入 immutable generation。

Web strategy cache 已在每个 `strategy_library/published/<name>/web_cache/` 下切换到同一
`v1-schema-v2` generation 协议。成功、无信号和失败结果都原子发布；reader 固定一次逻辑读取的
generation，只读取 manifest 登记文件并拒绝旧平面 cache fallback。当前产品运行的 `failed` 或
`config_failed` generation 会替换 current 指针并遮蔽同配置旧成功 cache，catalog/curve 不再把旧成功
显示为本次成功。
