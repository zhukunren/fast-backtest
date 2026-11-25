# JSHS 急速回测系统

高性能 A 股日线回测系统，专注策略原型开发、批量回测和可复现研究。

开启涨跌停检查时，行情默认需要真实执行日 `pre_close`；已有的 `up_limit/down_limit` 由框架
自动读取。普通日真实边界与默认关闭的研究缓冲分别处理，旧 OHLCV 数据包不会静默冒充完整参考价输入。
配置和期末持仓估值语义见[项目手册](docs/handbook.md)。

2026-11-16 新旧版本对照实验的五份达标产物已分别加入 `strategy_library/generated/ab_*_20261116.py`
和独立的 Web owner；原始来源、历史指标和当前复核结果统一保存在对应 Web 目录的 `provenance.json`，日期与收益口径不混用。

Complete daily A-share backtesting workspace for strategy prototyping, batch
backtests, Web strategy-library review, and reproducible full-source delivery.
The supported source surface: the complete V1 workspace. Generate its
curated public candidate with `python tools\export_full_repo.py --clean`.

当前版本论文研究与复算入口见 [论文工作线](docs/paper_submission/current_q2/README.md)。
大修稿的配对调度、成本敏感性和审稿包复算见 [修订说明](docs/paper_submission/current_q2/revision_response.md)。
完整标签口径审计与语义一致的新候选复验命令见 [研究工作线](docs/paper_submission/current_q2/README.md#标签口径审计与独立候选复验)。
最新 [28 页主稿](output/pdf/current_q2_manuscript.pdf) 已整合独立复验、全局/区块选择对照及成本分解；
[投稿准备包](output/pdf/current_q2_presubmission_package_20261107.zip) 包含源码与统计复算材料。授权文件待作者补充，完整价格账本保留在本地。
该工作线使用新冻结的候选与实验记录，历史 SoftwareX 测量不作为当前论文结果。

Web 模型策略默认使用原生工具研究，固定配置和已保存候选执行单次回测；达标隔离产物进入个人策略库。
本地与隔离作者共用类型、公式 helper 和信号校验。标准行情配置只支持 `panel.source=parquet`；
运行计划、工具登记和实验能力边界见 [当前架构](docs/architecture/CURRENT_ARCHITECTURE.md)。

## 核心特性

**策略开发**
- Codex 驱动的策略生成工作流，支持规则策略的快速迭代
- 策略覆盖完整市场 panel、单股和固定配置；Web catalog 独立拥有各策略源码与配置，职责见 [机器清单](config/module_inventory.json)，当前数量和模式分布由 `python tools/audit_module_inventory.py` 统计
- 面板原生执行：完整市场数据作为对齐数组处理，最小化开销
- 两种作者模式：规则/因子公式（分组 DataFrame）和专家数组路径

标准模板和 scaffold 的 panel hooks 可直接进入正式回测，加载器负责生成策略自有计划。
各策略独立包含指标、公式和辅助函数；特征结果禁止跨策略复用，详见 [策略 API](strategies/templates/CONTRACT.md)。
大批量独立策略使用 `tools/multi_strategy_backtest.py`。常驻 worker 共享只读行情基础列并按需补齐额外字段。
多 worker 批次可利用相同输入与策略源码的历史计时优先启动长任务。结果增量保存到 SQLite 和摘要 CSV，
`--resume` 支持中断恢复。命令和资源预算见
[多策略并行](docs/parallelization.md#多策略并行)。独立策略批跑和 Strategy Lab 都可通过
`--market-cache-dir` 共享同一版本的只读行情视图，并从批次进度记录读取阶段计时。
直接运行时会在 `output/tools/multi_strategy/batch_<run_id>/` 新建批次，启动时打印实际目录；
续跑请用 `--output-dir <该批次目录> --resume` 指定账本。
策略生产仅限确定性规则，不训练或运行机器学习预测器、分类器或拟合评分器；预训练、在线拟合、
嵌入学习得到的树/权重均不能替代规则策略。Codex/LLM 用于编写和解释规则。

**回测引擎**
- 六种内置引擎预设：legacy、slot、slot_broker、broker、fixed_rebalance、target_weight
- 独立槽位组合净值回测支持 `portfolio.rebalance_on_reentry=1`：全空仓后重新入场前按总槽位数均分当前现金，默认关闭；配置与触发时点见[槽位资金均分](docs/configuration/README.md#全空仓后的槽位资金均分)。
- 三种运行模式：curve（净值曲线）、assess（交易评估）、single（单股测试）。主表胜率、控仓权重和 TopN 信号胜率见[交易评估统计口径](docs/handbook.md#交易评估统计口径)。
- Schema-v2 不可变结果：带原子发布的版本化 artifact generations
- A 股语义：T+1、涨跌停、停牌、成交量限制

支持成交量参与率的现金账户启用 `enable_volume_limit=1` 时，成交量缺失或非正值的当日可成交股数为零。
这一限制同时适用于策略订单与风控订单，独立于停牌检查。

TopN 仅使用信号时点数据，成交约束由执行层统一处理。旧的
`precheck_tradable_topn` / `PRECHECK_TRADABLE_TOPN` 配置已删除，使用前须移除。
普通组合回测启用 `exclude_st` 时，使用 panel 每个交易日的 `stock_name` 生成买入资格。
当日名称缺失或属于 ST 时停止新买入，保留行情供滚动指标、估值和卖出使用。批量回测复用同一行情窗口的资格列。
组合与槽位风控回补也检查成交日资格。启用资格检查后，引擎入口会拒绝缺少资格列的行情，回补买入报价也必须提供布尔资格。
显式配置 PIT 股票池时，按该快照记录的生效及可见时间计算资格。
具体边界见 [交易与数据合同](docs/handbook.md)。

可用 `[panel] price_adjustment = none/hfq` 选择不复权或后复权行情，默认 `none`。
`hfq` 在读取时使用 panel 中的当日 `adj_factor`，支持默认 `legacy` 和单股回测；
配置方法及现金股数账本限制见 [复权行情](docs/configuration/README.md#复权行情)。

持仓证券行情结束不会自动卖出或释放资金；缺行情估值保持证券身份。
legacy 的普通卖出与开盘重试同样遵守启用的跌停和无量约束；直接调用净值函数时须显式传入 `cfg`。
交易段中 `window_end_mark=True` 表示期末估值，此时 `卖出日` 为估值截止日，实际卖出以成交记录为准。

动态目标仓位正在按[重构计划](docs/architecture/DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md)实施。
`portfolio.engine=target_weight` 已接通标准 CLI 的 `curve` 与 `assess` 路径；Web 组合结果按
`curve` 展示：策略模块声明通用分配公式，框架在调仓日按实际账户计算绝对权重，于下一交易日开盘执行，并发布目标、
意图、成交、持仓与逐日账户产物。`assess` 从实际 fills 和窗口末实际持仓标记构建交易段摘要。Web 详情将目标与
实际仓位、现金、偏离和订单受阻原因分开显示。收盘决策、`next_open` + T+1 的 panel 策略可启用实际账户净值或回撤仓位上限。
配置开关、减仓和恢复买入的时点见[目标权重风控合同](strategies/templates/reference/target_weight.md#实际账户-navdd-风控)。
严格开盘成交不使用日终成交量，`enable_volume_limit=1` 会拒绝。`single`、择时/板块/持仓政策等未适配能力
仍明确拒绝，不能按完整动态组合支持宣传。

**Web 策略库**
- 策略工作台：搜索与列表优先，研究聚焦固定展示在索引右侧，筛选按需展开，已选条件可单独移除；支持表头排序、批量回测和手机浏览
- 策略库批量回测默认使用单 worker、6 GiB 预算；Windows 同时检查物理启动余量与可提交内存，每个策略保留 Web 导出与正式缓存发布两段流程，部署参数见 `web/README.md`
- 程序化批量提交统一使用 `web.library_queue_runtime.submit_library_backtest`；按返回的 task id 查询和取消任务。
- 详情页面：先看收益和回撤，更多指标附解释；支持可缩放/全屏净值图、持仓、成交明细，返回时保留目录筛选

- 研究体验：生产与 AI 问题草稿恢复、跨页面任务跟踪与站内完成通知、桌面并排 AI 分析、策略关注与保存筛选/对比组合，以及统一区间回测；详见 [Web 操作说明](web/README.md#研究操作连续性)。
- 策略库采用两层工具栏，预览侧栏支持调整宽度与收起；任务中心细分执行状态、显示最后同步时间，并支持完整键盘操作。
- Web 提问与保存筛选兼容普通 HTTP 访问；存储受限时关注与筛选仍在本次打开期间保留，任务中心避免旧响应覆盖新进度。
- 策略详情页右下角悬浮的“AI 助手”在滚动时保持可见，支持持续对话、自建诊断脚本、信号分析和原策略独立重跑；源码受沙箱保护，历史结果与新诊断结果分开保存，使用方式见 [Web 说明](web/README.md#ai-助手)。
- 策略生产：`/strategy-production` 默认打开“新建策略”，左侧按需切换生产记录；运行模式与组合方式收在高级设置，主工作区集中填写策略要求与生产设置；回测次数默认 20 次、上限 40 次，项目会话按有效回测计数；结果上方可展开固定条件并复用条件新建，逐轮结果、日志与运行配置按页签查看，不提供策略代码查看和下载；生成模型默认 GPT-5.6-Sol，Astra 灰色禁选
- 策略服务使用 `WEB_ACCESS_TOKEN` 访问令牌，后台使用 `WEB_ADMIN_TOKEN` 管理令牌；访问令牌不能执行后台管理操作，两种令牌在浏览器中分别保存。
- 策略服务的 `WEB_CODEX_BIN` 可填命令名或可执行文件路径；无效时修正或取消配置并重启 Web，排查步骤见 [Web 配置说明](web/README.md)。
- Web 组合方式统一为“独立槽位”“固定权重再平衡”“动态目标权重”，新建任务只提供这三种选择；页面使用策略服务状态与登录说明，提交任务仍需完成服务授权
- 内存超限时代理先优化同一策略的数据复制与中间列，再继续绩效迭代；逐轮结果区分“内存超限”和“重复已跳过”，日期、股票池与回测规则保持固定
- “Codex 项目会话超出内存限制”包含诊断子进程，由独立的 `WEB_CODEX_WORKER_RESERVE_MB` 控制；恢复会携带错误与实测峰值，先改为完整覆盖的分批诊断再继续；配置与恢复方式见 `web/README.md`
- 策略服务回合失败保留模型/账号不兼容等真实原因；更换模型可复用固定条件新建任务，见 `web/README.md`
- 项目会话生产提交回测后释放会话进程，回测结束恢复同一线程；内存不足时排队，待执行源码快照随任务保留，恢复不重复执行已提交结果
- Linux 低内存部署可显式启用有限 swap 准入，保留物理内存底线、cgroup 和换页压力保护，并限制为单 worker；默认每个策略完成后回收进程，worker 独立检查任务租约；配置见 `web/README.md`
- 策略工作台：搜索与列表优先，索引右侧默认显示筛选概况、选中后显示研究聚焦，筛选按需展开，已选条件可单独移除；支持表头排序、批量回测和手机浏览
- 批量回测采用受内存预算限制的独立 worker 进程；每个策略保留 Web 导出与正式缓存发布两段流程，部署参数见 `web/README.md`
- Linux 宿主机支持北京时间交易日 20:00 自动更新行情，完成后逐个刷新全部 Web 策略；超时清理、有限重试及 systemd 安装见 `web/README.md`“交易日自动更新”。
- 详情页面：先看收益和回撤，更多指标附解释；可缩放/全屏净值图的十字光标展示当日涨跌、持仓个股及浮动盈亏，支持持仓和成交明细，返回时保留目录筛选
- 详情阅读：固定页签和当前位置，长分析按需展开；工程错误以简明状态呈现，技术详情按需查看
- 策略对比：同时比较 2-4 个策略的净值、超额收益、相关性
- 维护后台：策略上传、数据刷新、版本更新（仅限可信管理员）

**数据与验证**

项目安装、CLI、Web 和数据维护均不再依赖 MySQL。行情使用 Parquet panel 与本地 CSV；
附加读取列配置为 `[panel] daily_fields`，环境变量为 `PRICE_PANEL_DAILY_FIELDS`。
原 `[mysql]` 配置与旧写库工具已移除；在线重建使用 `tools/update_panel_online.py --mode full`。
- 本地股票列表和交易日历 + Parquet panel；运行时指数行情由 AkShare 提供
- 不可变 panel 快照，带 SHA-256 完整性校验
- 完整质量门禁：75%+ 覆盖率、类型检查、前端单测、零漏洞审计
- 研究可复现性：冻结协议、审计轨迹、配对基准测试

## 快速开始

**安装依赖**

```powershell
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt -c constraints-ci.txt
```

NumPy 与 Numba 必须兼容，当前 CI 组合为 NumPy 2.4.6 / Numba 0.68.0 / llvmlite 0.50.0，
Python 3.12 也已验证 NumPy 2.5.3 与同一 Numba/llvmlite 组合。CI 保留 NumPy 2.4.6 以支持 Python 3.11。
`requirements.txt` 限制 NumPy `<2.6`、Numba `>=0.68,<0.69`，完整工作区同时安装 Matplotlib。
请在项目 `.venv` 中启动 CLI 和 Web；依赖更新后，已运行进程需要重启才能加载新原生后端。

2026-10-26 的安全约束更新固定 certifi 2026.10.19、filelock 4.2.1、Pillow 13.0.0 和
setuptools 84.1.0；构建环境与 CI 继续使用同一份 `constraints-ci.txt`，Python 最低版本保持 3.11。

Windows 的 MiniRacer 下限为 0.14.1，CI 锁定同版本；原有中文项目和虚拟环境路径可继续使用。
旧版 0.12.4 在中文路径下加载独立 V8 快照可能导致原生崩溃，修改终端编码不能解决。
激活项目虚拟环境后，可执行 `python -m pip install --upgrade mini-racer -c constraints-ci.txt` 更新。
新版采用内置快照，见 [上游架构说明](https://bpcreech.com/PyMiniRacer/architecture/)。

**配置**

```powershell
# 完整配置说明：config/config.example.ini
# 真实 Panel 快速覆盖：
Copy-Item config\config.quickstart.ini config\config.local.ini
```

**验证安装与本地价格 smoke**

```powershell
# token-free 本地价格冒烟测试，不需要数据库或外部行情文件
python tests\test_offline_smoke.py
```

**使用真实 Panel 运行 V1**

```powershell
# Panel 目录必须同时包含以下三个文件：
# stock_daily.parquet、stock_basic.csv、trade_calendar.csv
python main.py
```

单次大 Panel 回测可通过 `KERNEL_THREADS` 启用受控的 Feature DAG 并行波次。股票内时序节点按完整股票历史
并行，市场 rank/aggregate/横截面节点按完整日期截面并行，纯 signal 节点可按 row/date 并行；allocation、
broker、现金、持仓、风险和 NAV 仍保持交易日顺序。先用 `KERNEL_THREADS=1` 固定结果，再从 `2` 或 `4`
开始测量；更高线程数只有在内存足够且端到端确有收益时才建议使用。多策略批量由主进程直接管理独立策略子进程，详见
[`docs/parallelization.md`](docs/parallelization.md)。
外层 worker 会按可用内存自动收敛；`--workers -1` 不代表无条件启动全部逻辑核，可用
`OUTER_WORKER_MEMORY_RESERVE_MB` 覆盖单个子进程的内存预留。

**启动 Web**

```powershell
# Web 可启动；执行真实回测仍需要 Panel 数据包，指数择时需要 AkShare 网络或本地 fixture
python -m web
```

真实 Panel 的维护端构建、运行端 sidecar 和 AkShare 前置条件见
[`docs/full/data_onboarding.md`](docs/full/data_onboarding.md)。

## 策略开发工作流

本地主机开发、服务器运行时，可用 `python tools/publish_strategy.py` 一键校验和上传策略包，
可选提交回测、等待任务并输出策略页面与任务编号。离线预检使用 `--strategy-dir <目录> --dry-run`；
远程地址由 `BACKTEST_SERVER_URL` 提供，管理令牌通过 `WEB_ADMIN_TOKEN` 提供。
完整发布与继续查询示例见 [本地策略发布到服务器](tools/README.md#本地策略发布到服务器)。
服务器仍负责行情、依赖和执行准入，上传不会自动修改可信源码清单。

从 [策略作者入口](strategies/templates/README.md) 开始；接口规则、能力目录及按需参考均在同一目录。

`contract` 查询会返回任务简报、实际输入覆盖及本地回测命令模板，支持同时传入收益、回撤和胜率目标。
每次目标回测自动在输出目录保存完整源码快照，失败尝试也保留；摘要中的 `source_snapshot` 可恢复该轮
确切源码。运行期间源码改变会使结果无效。显式参数扫描沿用 Strategy Lab 的同源码特征复用入口。
该入口统一覆盖本地与 Web 的策略编写、固定条件回测和反馈迭代。
每项能力有独立参考模板；多能力组合与真实反馈迭代见[完整复杂闭环](strategies/templates/reference/complex_iteration.md)。
`contract` 与 `backtest` 共用 panel、执行覆盖及动态目标模式参数；普通运行首次有效达标后建议停止并保留。
显式自主 CLI 验收使用 `tools/authoring_capability_eval.py autonomous`，默认门禁不调用模型。
Windows 使用已配置的 elevated 沙箱执行自主验收；符号链接测试的进程特权处理见[测试环境](docs/TESTING.md#windows-测试环境)。
普通 Windows 进程遇到符号链接 `WinError 1314` 时，在经 UAC 授权的管理员进程中复跑原用例和相应门禁；本轮本地九项及四个完整测试文件已按此方式通过，详见[本地复验记录](docs/validation/ENGINE_COMPOSITION_CLOSEOUT_2026-11-17.md#windows-符号链接本地复验)。

**使用 Codex 创建策略**

Web 用户可在 `/strategy-production`（兼容 `/codex`）面板选择独立槽位、固定权重再平衡、动态目标权重，以及组合净值、交易评估或单股调试模式，
使用服务端本机 Codex 账号执行固定条件的真实回测迭代。固定权重组合直接回测用户配置，无需模型账号。
“持仓规则演示”展示当前三种组合方式的交互动画；独立槽位动画展示每日 TopN、买卖时点和资产面积变化，
可比较资金分配和换仓机制，再将兼容的选择带回表单。
独立 SDK 环境安装、账号登录、任务取消和达标保存方式见 [Web 使用说明](web/README.md#codex-策略生产面板)。
达标校验同时核对真实摘要的审计、合同、日期、组合槽位和有限绩效数值；缺失证据不能保存为合格策略。
新隔离任务保存到个人策略产物库；普通目录、批量、缓存与导出全链仍待执行计划验收。运维入口使用 `WEB_ADMIN_TOKEN`。

面向普通 Web 用户的源码保密、策略执行隔离与 Codex 能力保留方案见
[P0–P7 执行计划](docs/architecture/CODEX_WEB_STRATEGY_ISOLATION_EXECUTION_PLAN_2026-10-12.md)。
该计划状态为 `IMPLEMENTING / M1_BASIC_CLOSED_LOOP_PASS`；基础真实 SDK 与容器回测闭环已验证，
普通账号新建/重跑仍关闭，已有合格任务仅允许本人保存；高级能力与正式发布验收见执行计划的剩余任务。
P6 已接入保留 Python SDK 的原生工具与异步回测；页面支持保存、个人策略重跑、研究阶段补充要求和保持固定条件继续研究。
继续研究保存为同一策略的新版本；内部验证开关与剩余验收限制见 Web 使用说明。
当前目标为少量团队成员通过 Web 使用本机 Codex，各成员仍保留独立任务和策略归属。
模型认证按实际部署通过 P7 验收；本机操作者 OAuth 登录成功不能证明共享或托管部署已获支持。
可信策略迁移目录须由部署方登记路径与源码哈希，配置见 [Web 使用说明](web/README.md)。

本地策略编写与回测命令见 [默认工作流](strategies/templates/README.md#默认工作流)，
运行有效性、实际过滤计数及报告无关的基础反馈见 [反馈参考](strategies/templates/reference/feedback.md)，
参数量纲与圆整见 [参数参考](strategies/templates/reference/parameters.md)。

**运行 ESWA V4 实验协议**

ESWA 实验层复用 V1 回测主链，并额外冻结 protocol、预算、策略 DSL、目标函数、轨迹日志和 OOS claim：

```powershell
python tools\eswa_protocol_audit.py `
  --protocol docs\paper_submission\eswa_experiment_protocol_pilot.json
python tools\eswa_experiment_runner.py `
  --protocol docs\paper_submission\eswa_experiment_protocol_pilot.json `
  --output-dir output\tools\eswa_pilot_plan `
  --plan-only
```

pilot 协议只验证工程链路，不构成正式金融研究证据。formal 协议必须提供真实 PIT snapshot、完整
objectives、固定 LLM/operator metadata，并先通过 `tools\eswa_protocol_audit.py`。详细边界见
`docs\paper_submission\ESWA_EXECUTABLE_PROTOCOL.md`。

**因子研究候选入口**

因子 CLI 和 Web 只读工作区仍与策略执行隔离。因子目录的 `config.ini` 是 RunContract 的权威配置，
配置 canonical hash 会绑定运行身份；源码重复声明不一致时返回 `Invalid`。

可用 `templates` 和 `scaffold-template` 从八种模板生成源码与配套配置；`report` 读取完整
结果目录，按可比较合同与预测周期排名，并输出配对 Rank IC 统计诊断。具体命令见
[因子研究快速入门](docs/FACTOR_RESEARCH_QUICKSTART.md)。

```powershell
python tools\codex_factor.py check --module factor_library.generated.<name> --config <name>.config.ini
python tools\codex_factor.py evaluate --module factor_library.generated.<name> --config <name>.config.ini --panel <panel.csv-or-parquet> --calendar <trade_calendar.csv-or-parquet> --output output\factor_runs\<name>
python web\server.py
```

评价结果包括日度 IC、分层标签收益/单调性/成员更替、中性化暴露诊断和跨 horizon 保留率；这些均是
研究诊断，不是扣成本后的可执行组合净值。
因子 HTML 图表使用无界面画布导出内嵌 PNG，可在 CLI、Web 和 CI 中使用，无需安装 Tk 桌面组件。

M5 示例位于 `web/factor_library/m5/`，只使用静态股票池 `300/301/688`，当前结果仍是
`Diagnostic`，不能解释为真实绩效结论。

**完整策略能力参考**

[完整能力目录](strategies/templates/CAPABILITIES.md) 由注册表生成；任务合同返回短目录，详细参数按需查询。
[运行计划与 native](strategies/templates/reference/runtime.md) 仅在解释计划或性能优化时读取；
可运行 Python 参考的位置见作者入口的“代码文件角色”。

## Web 应用

**启动服务**

```powershell
python -m web
```

默认访问 `http://127.0.0.1:5000`

策略详情的 AI 助手支持下载诊断摘要、净值和成交结果；诊断沿用会话冻结的费用与组合配置，历史 PIT 快照无法验证时明确拒绝重跑。

正式前端采用索引浏览：点击策略名称原位展开规则与净值，通过六个详情页签查看研究证据；
支持分类筛选、分页、策略对比、目录导出和按日期区间发起回测。未回测策略也可阅读规则。
站点统一使用 Vue 3 前端，旧三套视觉设计原型与选择页已移除；持仓规则教学演示继续保留。
索引和指标表可切换舒适／紧凑密度；未选择策略时右侧显示筛选概况，选择后展示对应研究预览。
详情优先呈现主要图表与重新回测入口，对比页先看结论和曲线，再看指标与评分。
因子只读工作区用中文说明结果状态和静态股票池限制，缺失指标显示“未生成”；支持原位选择与可比结果的 RankIC、衰减图。
实际页面标题、返回导航、窄屏与亮暗主题的逐页验证见 [前端页面说明](web/frontend/README.md#页面阅读与视觉验证)。
页面沿用证券蓝，正文 13px、条目标题 14px、辅助信息 12px，并统一数字精度及间距；手机端策略与因子目录纵向排列，通过“更多指标”查看次要数据，回测、详情与评价操作保持可见。
手机端详情的次要净值操作收在“图表工具”中；策略对比用颜色和线型区分曲线，因子 IC 图提供日期与数值刻度，窄屏因子对比按条目显示指标名称。
选中后的研究聚焦支持按当前筛选与排序左右切换策略，有可用结果时可在大图逐日查看；净值图支持直接拖动框选、显示区间统计、右键／Esc 清除及放大选区，
并提供日期精确选择、悬停预览、单击固定日期和独立基准／超额开关。
全周期从回测首日选起时，区间收益和最大回撤计入首日相对初始净值的变化。后续区间从选中首日净值起算。
净值工具栏可一键选择历史极端行情区间；绩效页“回测历史”支持两次已保存结果的曲线、指标与配置差异比较。
点击账本或持仓表的股票代码，可在右侧抽屉查看日 K、成交量及该次回测的逐笔 B/S 成交标记。
原表格首页、侧栏详情及旧工作台卡片样式已退役。功能区采用开放式指标、图表与表格版式，
规则可直接双栏阅读，成交与订单在账本内切换；使用流程见 [Web 说明](web/README.md)。

策略生产页点击“回测并导出缓存”后，可查看任务阶段、耗时、策略完成计数和展开的执行详情。
离开页面后可在全局任务中心继续查看，同一标签页刷新后恢复查询原任务；完成、失败或取消后可重新导出。
单策略运行时显示不定进度，查询失败会明确提示并提供重试，使用与验证见
[策略生产面板说明](web/frontend/README.md#策略生产面板)。
已结束的生产记录可从历史列表或详情页确认删除；已安装策略、缓存和源码文件保留，运行中的记录需先取消并等待结束。
历史记录显示真实活动时间，多条记录按日期分组；窄屏指标自动换列，目标达标标签与收益涨跌颜色分别显示。
页面标题右侧的“持仓规则演示”可播放或逐步查看“独立槽位”“固定权重再平衡”和“动态目标权重”
的 SVG 教学动画，展示每日候选、持仓与现金变化。信号中的股票名称沿连线进入对应槽位，再展示买卖金额转移和成交反馈；
槽位和股票标签固定，色条表示金额，买入时现金逐渐转为股票，卖出时股票逐渐转为现金；
带箭头的连线在暂停和成交后保留，买入由现金指向股票，卖出反向；待买计划用虚线，受阻卖出以叉号停止。
虚线框表示待买计划，目标线与实际资产并列显示。可点击章节重看建仓、卖出受阻和补仓；长说明收在“详细规则”中，
展开时暂停播放。桌面与手机共用动画主画面，演示跟随亮暗主题，切换规则不改变回测配置；
演示日期以 `T`、`T+1`、`T+2` 等相对交易日表示；候选代码与评分可悬停或通过辅助技术查看。
独立槽位演示按两组逐日建仓：从 `T` 收盘的 Top4 候选取前两只，在 `T+1` 开盘只买入第一组；
从 `T+1` 收盘的新 Top4 候选取前两只，在 `T+2` 开盘才买入第二组；尚未建仓的槽位保留现金。
候选区并排保留前一交易日和当日列表，标出信号日、下一交易日开盘时间及实际买入槽位；开盘时不提前展示当日收盘信号。
卖出状态直接标在对应槽位，完整卖出信号列表收在“详细规则”中，跨日后的成交记录明确标为历史。
使用真实股票代码及示意信号、价格与交易。可访问 `/strategy-production?portfolio_demo=fixed_rebalance` 直接查看固定权重再平衡演示。
旧 `/codex` 地址及演示参数继续兼容，打开后自动转为新的页面地址。

管理后台 `/admin` 顶部汇总维护任务、最新行情日期、当前版本和版本状态，下面分别管理数据与版本更新。
服务器策略通过“上传策略”展开 ZIP 安装表单；更新控制台在运行或失败时展开，完成后可查看历史输出。
手机端每条服务器策略均显示重命名与删除按钮；没有维护记录时控制台以一行提示呈现。
亮暗主题、移动端布局、管理令牌及键盘操作见 [前端管理后台说明](web/frontend/README.md#管理后台)。
systemd 托管的单进程 Web 服务可启用更新后自动重启：成功快进且代码版本发生变化时，先保存更新结果，
再重启服务；部署设置见 [Web 运维说明](web/README.md#版本更新后自动重启)。

**生产部署**

```powershell
# 设置环境变量
$env:WEB_SERVE_MODE = "production"
$env:WEB_ADMIN_TOKEN = "your_high_entropy_token_here"  # 默认至少 32 字符
$env:WEB_PUBLIC_ORIGIN = "https://your-domain.com"     # 如果使用 TLS 反代
$env:WEB_THREADS = "8"                                  # 1-64，默认 4

python -m web
```

**安全注意事项**
- `WEB_ADMIN_TOKEN` 等同于代码执行凭据
- 上传的策略代码拥有 Web 进程的完整文件系统、网络和凭据权限
- 仅上传可信管理员的代码，静态检查不是沙箱
- 远程部署必须使用 TLS 或受控 VPN、高熵 token、限速和审计日志

**前端开发**

```powershell
cd web\frontend
npm ci
npm run dev          # 开发服务器
npm run test:unit    # 单元测试（90% statements, 80% branches）
npm run build        # 生产构建
```

生产构建在临时目录完成后原子切换入口，保留旧版资源；不要删除在线 `dist`。
Nginx 静态资源缺失时应回源 Flask，部署片段与发布回归见
[前端发布说明](web/frontend/README.md#验证与构建)。

## 本地验证

**变更感知规划器**

```powershell
python tools\verify_changed.py           # 输出最小验证计划
python tools\verify_changed.py --execute # 执行自动化 gates
```

槽位报价、任务租约与行情采集的源码改动会自动选中对应专项测试。可用 `--paths` 查看单个文件的回归范围。

本次常驻增量运行时重构按
[`Luna 可执行方案`](docs/architecture/V1_RESIDENT_RUNTIME_LUNA_EXECUTION_PLAN_2026-09-09.md) 的 L00–L21 推进：
先落代码，开发期只运行规划器和当前任务的精简验收，不默认 `--execute`；27 个 Web 策略结果 exact、逐项真实性能不下降，
重构完成后集中运行完整作者门禁和全量质量/发布验收。以下为日常及最终验收命令，临时节奏不降低金融或安全要求。

当前 L21 的代码已切换到 descriptor-owned shared plan、节点缓存和统一 `RuntimeHost`，本地 full/all
门禁（含全量 V1、coverage、type、frontend、release、perf/hotpath 和 TopN）已通过。正式 Web27
exact 与逐策略性能配对在 `_004` 中因可用内存不足仅完成部分样本，仍保留 `DEFERRED_RESOURCE` /
`NOT_MEASURED`，不能把本地
代码门禁或 quick smoke 结果当作外部正式验收完成。

**专项检查**

架构改动使用已有配对报告核验财务 exact、总耗时和内存，并检查阶段证据：

```powershell
python tools/rewrite_acceptance.py --baseline output/baseline.json --candidate output/candidate.json --paired-runs 15 --all-owners --require-architecture-evidence --json-out output/architecture_comparison.json
```

当前 Web 正式验收覆盖全部 29 个 owner（含动态目标仓位参考策略）。
`python -m tools.build_web27_protocol --freeze-repair-baseline --freeze-root <新冻结目录> --output-dir <新协议目录>`
冻结独立的修复前源码、候选源码、原配置、完整行情和指数输入；重放时使用
`rewrite_acceptance.py --web-protocol <协议> --baseline-root <基线快照> --candidate-root <候选快照> --cases cold warm --paired-runs 3 --all-owners --require-architecture-evidence --json-out <报告>`。
逐 owner/case 比较金融 exact、端到端/产品调用耗时、工作集和私有内存中位数，候选均须不大于基线。
有噪声的场景用 `--extend-case web:<owner>:<case>` 保留原始 3 对并补足 7 对；资源推迟记录单独保留，恢复后可用同一命令续跑。

用户于 2026-10-27 将本轮收口改为精简验收：使用相同冻结源码、输入、配置及日期，
运行 `python tools/rewrite_acceptance.py --web-protocol <协议> --baseline-root <基线快照> --candidate-root <候选快照> --final-returns-only --json-out <精简报告>`。
可重复添加 `--reuse-runs <已有配对样本目录>`，仅复用合同、源码、配置及金融产物完整性均核验通过的回测。
逐个比较全部 29 个策略的 `final_net_value - 1.0`，不舍入、不设容差；缺失或非有限值不能当作零。
该模式不采集性能样本，不运行预热与重复配对，不发布 Web 缓存；PASS 仅表示最终累计收益率一致。
本轮性能验收停止、策略生产继续暂停；正式发布的完整金融/性能门槛保持不变。

仅修复测量实现时，可用 `build_web27_protocol --reuse-contract <原完整协议> --output-dir <新目录>`
保留原工作负载和门槛、冻结新的观测器版本；原始测量记录继续保留。

报告新增阶段差值与 `architecture_decision`：ACCEPT 返回 0，BLOCK 返回 1，DEFER 返回 2。
新 Web 配对采集保留 profile 及导出/发布边界；缺测、旧报告和 quick 不构成完整架构验收。
阶段计时可能重叠，不能相加；规则见 `docs/architecture/CURRENT_ARCHITECTURE.md`。

```powershell
# 离线冒烟测试
python tests\test_offline_smoke.py

# Codex 能力门禁（修改模板/能力/工具时必需）
python tools\llm_authoring_gate.py

# 性能快速诊断
python tools\perf_smoke.py --quick
python tools\hotpath_smoke.py --quick

# 固定 TopN 切片
python tools\check_topn_slice.py --date 2025-05-16 --top 10

# Web owner contract regression
python -m pytest tests\test_web_strategy_panel_migration.py -q
```

**完整质量门禁**

```powershell
$fullGateSha = git rev-parse HEAD
python tools\full_quality_gate.py `
  --profile ci `
  --gate-set required `
  --include-web-build `
  --json-out "output/tools/full_quality_gate/local-ci-$fullGateSha.json"
```

push/PR 的产品 CI 只运行 `required` 集合。性能/hotpath 与外部验证合同属于
`additional` 集合，由定时或手工工作流运行；发布候选使用 `--gate-set all` 将两套报告合同合并到同一
commit-bound 证据中。

CI 中的 lint、格式和发布审计统一由完整门禁执行一次。维护性总量指标用于告警，改善不再要求
同步修改预算；单文件 1200 行和函数复杂度 30 的硬限继续执行。工作区数量由
`python tools/audit_module_inventory.py --json-out output/tools/module_inventory.json` 自动生成。

验证提速保留原检查结果和阈值：策略相似度先用上界筛选，候选配对仍精确比较；清单在同次审计中
复用工具入口扫描。公共源码导出批量读取 `HEAD` 的原始文件内容，公开版 CI 在导出的候选目录中
安装依赖并完成审计、离线与 Web 验证，见 [公开版验证](docs/full/public_release.md)。
候选包含声明的共享量化/因子运行包和通用因子模板；生成的私有因子不进入导出。

当前门槛：
- Python 测试：已记录的非外部套件结果见 `config/module_inventory.json` 的 `quality_sources.last_full_non_external_run`；当前测试文件数量见 inventory 审计报告的 `counts.tests`
- 覆盖率门槛：statement 84.70% / branch 70.30% / combined 81.05%，来源为 `config/coverage-groups-v1.json`
- 前端白名单：98.65% / 92.80%
- 前端全源：77.52% / 65.62% / 74.25% / 80.64%
- 零 npm 漏洞

## Panel 数据管理

**清空旧数据后重建（维护者）**

用户自行清空旧数据后，运行按交易日采集的更新脚本；输出沿用现有 Parquet 文件及
`stock_basic.csv`、`trade_calendar.csv` 和 manifest，无需更改运行端的 `panel.path`。

```powershell
$env:TUSHARE_TOKEN = "..."
python tools\update_panel_online.py --mode full `
  --start-date 20240101 --end-date 20251231 `
  --output data/panel_cache/stock_daily.parquet
```

所有股票价格均使用全市场 `daily` 接口，新增 `pre_close/adj_factor/stock_name/up_limit/down_limit`，
并获取原始资金流和流通/总股本；名称按有效期对齐，不使用最新主表名称填充历史。
成交量在导入边界由手转换为股；成交额保持千元，资金流保持万元，股本保持万股。

全量、增量和修复共用逐日请求与接口断点。全量使用有界 Arrow 缓冲追加较大的分桶段，减少小文件；
增量和修复只整理本次数据，旧 Panel 单遍顺序读取并有序归并，不再拆桶或重排旧历史。
`--workers` 控制并发，`--max-bucket-rows` 控制排序桶物化行数，`--merge-buffer-mb` 控制共享写缓冲，默认 64 MiB。
写缓冲预算不等于整个进程的内存上限，读取批次、排序桶及 Python/Arrow 自身仍占用内存。断点位于行情文件旁的隐藏
`.stock_daily.parquet.daily-staging` 目录；全量重跑复用有效历史响应，增量与修复重新请求所选日期。
增量默认复核最近 5 个交易日，供应商暂缺扩展值不会清空旧值。历史修复可使用
`--mode repair --fields adj_factor`；原资金流和股本的 `enrich-*` 别名继续支持。

Web 维护台继续调用此脚本更新原配置路径，进度与错误通过控制台及 `--progress-json` 返回。
发布中断后重跑同一更新命令，程序会在读取现有行情前处理上次的恢复记录。
详细流程见 [行情发布与恢复](tools/README.md#断点低内存与发布)。
`--dry-run` 只输出计划，不访问供应商；`--verify` 可选地复读写出结果。
供应商历史 OHLC 高低价关系异常告警并保留原值和行数，继续采集；字段、主键及必需数值检查保留。
维护台的“行情异常”显示异常总数、股票、日期、原始价格和原因，每页 20 条；最近一次采集记录在任务结束后保留。
CLI 采集也会生成同一份异常报告，可在 Web 面板查看。
交付阶段只执行合成数据定向检查，不在线验证真实行情或迁移旧数据。具体参数见
[`tools/README.md`](tools/README.md#panel-重建与更新)。

运行时路径覆盖顺序和指数 AkShare 网络前置条件见 [数据接入说明](docs/full/data_onboarding.md)。

**冻结快照**

```powershell
# 将可变 cache 冻结为不可变版本
python tools\manage_panel_snapshots.py freeze `
  --panel data/panel_cache/stock_daily.parquet `
  --snapshot-root data/panel_snapshots

# 检查快照
python tools\manage_panel_snapshots.py inspect --snapshot-root data/panel_snapshots

# 激活特定快照
python tools\manage_panel_snapshots.py activate `
  --snapshot-root data/panel_snapshots `
  --dataset-id <dataset-id>
```

Panel 身份由 `dataset_id`、`content_sha256`、`semantic_fingerprint`、`source_config_hash` 和规范 manifest hash 组成。只有 schema-v3 manifest 才支持稳定身份。

## Artifact 管理

**检查和回切 generations**

```powershell
# CLI 回测产物
python tools\manage_artifact_generations.py --output-root output list
python tools\manage_artifact_generations.py --output-root output inspect current
python tools\manage_artifact_generations.py --output-root output activate <generation-id>
python tools\manage_artifact_generations.py --output-root output prune --keep-last 3

# Web 策略缓存
python web\tools\manage_cache_generations.py prune --keep-last 3
```

所有产物发布流程：staging → 验证（manifest/READY/size/SHA-256）→ 原子 `current.json` 切换

## 固定配置回测

无需策略模块，直接回测固定权重组合：

```powershell
python tools\run_static_allocation_backtest.py `
  --symbol-type etf `
  --start 20240101 --end 20260702 `
  --weights '{"159919.SZ":0.30,"511010.SH":0.15,"511260.SH":0.40,"518880.SH":0.075,"510170.SH":0.075}'
```

或在 `config/config.local.ini` 中配置：

```ini
[portfolio]
engine = fixed_rebalance
allow_partial_fill = 1

[fixed_rebalance]
target_weights = {"159919.SZ":0.30,"511010.SH":0.15,"511260.SH":0.40,"518880.SH":0.075,"510170.SH":0.075}
symbol_type = etf
rebalance_frequency = month_start
```

然后运行 `python main.py`。固定调仓沿用组合的部分成交开关。资金不足以支付已定量买单及其费用时，设为 `1` 允许按可用资金缩量，设为 `0` 则拒绝该订单。

## 动态目标仓位回测

动态仓位由策略在每个调仓日根据实际账户生成绝对目标，不在 `[fixed_rebalance]` 填写静态权重。它只适用于目标
确实依赖现金、实际持仓或前次执行反馈的策略；静态权重使用 `fixed_rebalance`，普通选股使用信号型 TopN。
先查询能力、生成无信号/无槽位的 panel 策略，再用受保护的 `curve` 或 `assess` 合同运行：

```powershell
python tools\codex_strategy.py capabilities --runtime v1 --portfolio-engine target_weight --run-mode curve --id target_weight_decision --json
python tools\codex_strategy.py scaffold --name <name> --profile panel --capability target_weight_decision --runtime v1 --portfolio-engine target_weight --run-mode curve
python tools\codex_strategy.py backtest --module strategy_library.generated.target_weight_reference `
  --start-time 20250102 --end-time 20250331 `
  --target-weight-curve `
  --override portfolio.max_single_position_pct=0.3
python tools\codex_strategy.py backtest --module strategy_library.generated.target_weight_reference `
  --start-time 20250102 --end-time 20250331 `
  --target-weight-assess `
  --override portfolio.max_single_position_pct=0.3
```

该路径固定为收盘决策、下一官方交易日开盘成交和 T+1。两种模式都会发布 `portfolio_targets.csv`、
`portfolio_intents.csv`、`portfolio_fills.csv`、`portfolio_positions.csv`、`portfolio_daily_state.csv` 与
`target_weight_program.json`；目标不等同于实际持仓。`assess` 还从实际成交和窗口末实际标记写出
`trade_segments_summary.csv`。两种模式的风险配置都由已加载策略的 `STRATEGY_META["risk_control"]` 提供。
独立择时、板块过滤、策略声明的辅助数据与参考序列、`position_policy`、信号分组和日终成交量参与率仍受预检限制。
Web 策略库详情展示 `curve` 结果。配置和可核对的账户字段见[实际账户风控](strategies/templates/reference/target_weight.md#实际账户-navdd-风控)。

## 发布检查

完整 V1 工作区是唯一维护的实现和发布表面。

**导出公共候选**

```powershell
python tools\export_full_repo.py --clean
$artifactPaths = python tools\output_gc.py paths | ConvertFrom-Json
$publicRepo = Join-Path $artifactPaths.temporary_workspaces.public_repos "full_public_repo"
python tools\audit_full_public_surface.py --root $publicRepo

# 在导出的目录中验证
Set-Location $publicRepo
python tools\smoke_full_public_repo.py
```

**性能基准**

当前 canonical 性能验证统一使用 `tools/perf_smoke.py`、`tools/hotpath_smoke.py`、
`tools/profile_backtest.py` 和 `tools/benchmark_quant_runtime.py`；`tools/benchmark_parallel.py` 通过
`--strategy-module`、`--threads` 和 `--timeout` 选择可选的 Panel 并行 A/B 测量。历史 panel-native 配对报告和
冻结输入仍保留在 `output/` 或外部发布归档中，对应的旧 runner 不再作为日常命令维护。

## 研究可复现性

项目包含 SoftwareX 论文的完整评估证据：

- **纵向案例**：22 轮迭代搜索，21 次源码转换，完整审计轨迹
- **前瞻多任务**：6 个规则家族 → 28 个有效候选 → 6 个首次达标策略
- **封存验证**：6 个终端策略在 2024-2025 封存数据上的联合目标测试（0/6 通过）
- **合约基准**：162 样本检测 JSHS 108/108 vs 通用对比器 0/108 建模故障
- **性能测量**：7 个案例、20 对内部等价性声明的精确输出一致性

冻结协议、终端源码和封存证据的 SHA-256 哈希值见 `docs/paper_submission/supplementary_material.md`。
SoftwareX release 的论文实验、D4 和 panel-native benchmark runner 属于历史工具，当前 checkout 仅保留其
结果和说明；ESWA V4 使用上文所述的新 protocol runner，不宣称能够重放历史 SoftwareX 结果。

## 架构概览

```
main.py → app/ → backtest/orchestration/ → engines/ → result/
          ↓                                    ↓
    strategies/api ← strategy_library/    decisions/
          ↓                                    ↓
    panel_native/ (sealed arrays)      panel_native/
```

**关键模块**
- `app/`：会话编排、配置校验、策略加载、引导
- `backtest/orchestration/`：模式路由、信号 pipeline、引擎组合根
- `backtest/panel_native/`：密封 panel、位置索引、只读列存储
- `backtest/engines/`：六个不可变内置引擎预设，其中 `target_weight` 为策略驱动的动态账本路径
- `backtest/result/`：Schema-v2 `RunResult` 与显式执行 artifacts
- `strategies/`：策略 API、加载器、校验、模板
- `strategy_library/`：具体策略（builtin/generated/custom/validated）
- `data/`：行情读取器、交易日历、panel 快照
- `web/`：Flask 后端 + Vue 3 前端
- `tools/`：验证、基准、authoring 和研究证据工具，数量由 inventory 审计实时统计

**设计原则**
- 性能优先：panel 一次密封，数组传递，惰性导入；运行时模块上限见 `tests/test_runtime_import_footprint.py`
- 确定性：排序文件列表、稳定 DataFrame 顺序、SHA-256 验证
- 不可变性：密封 panel、冻结快照、原子 generation 发布
- 显式合约：类型化 decision/payload、静态引擎注册表、无反射 accessor

## 文档

完整导航统一见 [项目文档索引](docs/README.md)。已完成或被替代的计划与重复说明已清理，
历史内容按 [Git 取回说明](docs/archive/README.md)查询；当前实施与待验收事项见 [架构索引](docs/architecture/README.md)。

日常维护从 [工具索引](tools/INDEX.md) 开始；职责见 [模块所有权](docs/architecture/MODULE_OWNERSHIP.md#维护范围与功能保留)。
工具树保留公共命令、CI/worker、实际共享实现和当前研究复算入口；已完成的一次性工具与退役实现按 Git 历史取回。
常用任务入口见 [工具说明](tools/README.md)；内部实现位于 `tools/_support/`，实验记录统一用 `experiments.py list/compare`。
默认源码扫描共用 Git 已跟踪和未忽略的文件集合；语法检查仍支持显式指定文件或目录。
临时策略包和一次性工具副本由归档保存；公开交易段提取与日期筛选接口继续有效。
期末估值与 TopN 使用现有边界、账户和配置回归，入口见 [验证合同](docs/validation/pydantic.md#审计入口)。
策略目录可正常增删，框架用最小样例回归；冻结验收与执行信任独立，详见 [验证手册](docs/handbook.md#11-验证)。

- **操作手册**：`docs/handbook.md`（V1 运行合同、配置、验证）
- **架构**：`docs/architecture/CURRENT_ARCHITECTURE.md`
- **架构图与调用图**：`docs/architecture/DIAGRAMS.md`
- **策略作者资料**：`strategies/templates/README.md`（唯一入口、合同、能力与按需参考）
- **变更路由**：`docs/CHANGE_RECIPES.md`（变更 → 验证映射）
- **产品边界**：`docs/PRODUCT_BOUNDARY.md`
- **工具索引**：`tools/INDEX.md`（按职责分类，清单由登记表派生）
- **论文材料**：`docs/paper_submission/README.md`
- **当前版本论文**：[研究与复算入口](docs/paper_submission/current_q2/README.md)；旧 CPPR 设计已由当前工作线替代，冻结实验设计与结果分别保留。
- **ESWA V4 实验协议**：`docs/paper_submission/ESWA_EXECUTABLE_PROTOCOL.md`

## 配置

核心配置文件：`config/config.ini`（或 `config.local.ini` 本地覆盖）

### 引擎选择与兼容性

新生产策略建议显式使用 `engine = slot_broker`，按现金、整手、费用及逐笔账本核验结果。
现有 `legacy` 配置继续保留原语义，用于历史结果复现；下方示例亦保留该兼容配置。
切换引擎会改变成交数量、现金与费用口径，必须重新回测，不能直接沿用旧绩效。

论文与实验工具是可选消费者，不是生产回测的前置步骤。边界沿用
`config/module_inventory.json` 的 `experimental` 登记；`tools/paper_q2_study`、
`tools/eswa_experiments` 和 `factor_runtime` 不应成为核心交易模块的依赖。
`quant_runtime` 是共享核心能力，不在实验隔离范围内。

**关键设置**

```ini
[backtest]
start_time = 20240102
end_time = 20260623
universe_prefixes = 300,301,688  # 创业板、科创板
exclude_st = 1
signal_available_at = after_close
exec_buy_timing = next_open
exec_sell_timing = signal_close
exec_allow_after_hours_fixed_price_sell = 1  # 仅限 300/301/688 股票池的盘后固定价格卖出假设

[portfolio]
engine = legacy  # legacy | slot | slot_broker | broker | fixed_rebalance | target_weight
initial_capital = 1000000
lot_size = 100

[transaction_cost]
enable = 1
commission_rate = 0.0003
stamp_duty_rate = 0.0005
slippage_bps = 5
```

环境变量优先级更高：运行时常用 `LOCAL_DATA_DIR`、`TRADE_CALENDAR_PATH`、`PRICE_PANEL_DAILY_FIELDS`、
`WEB_ADMIN_TOKEN`、`WEB_SERVE_MODE`；`TUSHARE_TOKEN` 仅供数据维护工具使用。

## 本地存储

- `output/`：命名运行结果、不可变 generations、审计报告、证据
- 默认 cache 根在仓库外：Windows 为 `%LOCALAPPDATA%\jshs`，macOS 为
  `$HOME/Library/Caches/jshs`，Linux 优先使用 `$XDG_CACHE_HOME/jshs`，否则为
  `$HOME/.cache/jshs`
- 默认临时根在仓库外：Windows 为 `%TEMP%\jshs`，Unix 为 `$TMPDIR/jshs`（无该变量时使用
  系统临时目录）；pytest 和 full gate 使用其下的 `_pytest_tmp/`
- `output/logs/`：运维日志（运行日志随其产物保存）

覆盖根目录：`JSHS_CACHE_ROOT`、`JSHS_TMP_ROOT`、`JSHS_LOG_ROOT`。建议使用绝对路径；相对覆盖值为
兼容旧配置仍解析到仓库根目录下。

查看解析后的实际路径：

```powershell
python tools\output_gc.py paths
```

**清理过期内容**

```powershell
python tools\output_gc.py prune --older-than-hours 168
python tools\output_gc.py artifacts --retention-days 7
python tools\output_gc.py logs --retention-days 30
```

默认 dry-run；添加 `--apply` 实际执行

`artifacts` 清理超过 7 天未修改的 `output/tools/*` 和无任务记录、无已安装策略关联的
`output/codex_web_runs/*`（含 `test_<32位ID>`），以目录内最新修改时间为准；保护嵌套 `PIN`/`ACTIVE`、
根链接和忙碌回测锁，清理时不跟随子树中的链接。
已登记任务（含已完成任务）、命名回测结果、正式 generations 和论文证据保留。
Linux 每天北京时间 04:30 的定时任务安装与查看命令见 [存储治理指南](docs/STORAGE_GOVERNANCE.md)。

## 限制与范围

**当前边界**
- 主项目仅运行 V1 引擎；V2/V3 是独立项目
- 日线级回测，不支持分钟/tick 数据
- A 股市场语义（T+1、涨跌停、停牌）
- 本地/同机部署；跨主机协调需要外部服务

**不可信代码隔离**
- Web 上传的策略不在沙箱中运行
- 策略拥有 Web 进程的文件系统、网络、凭据权限
- 跨主机协调、资源隔离、不可信策略执行需要部署层容器/进程边界

**研究声明**
- SoftwareX 论文评估用户监督的 Codex 规则策略工作流
- 不声称零干预自主、未来盈利能力或人类生产力对比
- 封存测试中 0/6 策略通过联合目标（非选择性报告）
- 合约基准隔离领域故障可见性（不是 agent 反馈或替代回测器结果）

## 依赖

**核心**
- Python 3.11+
- Pandas、NumPy、PyArrow
- Flask、Waitress
- AkShare（运行时指数行情，无需 token）
- 本地 `stock_basic.csv` 和 `trade_calendar.csv`（默认与 panel 同目录）

**开发**
- Pytest、Mypy
- Node.js ^20.19.0 || ^22.12.0 || >=24.0.0
- npm（Vue 3、TypeScript、Vite）

**可选**
- TuShare token（维护者运行 `tools/update_panel_online.py --mode full --verify` 构建本地数据包）
- Git（版本控制、工作树隔离）

完整依赖见 `requirements.txt` 和 `constraints-ci.txt`

## Codex 伴侣插件

仓库包含 `plugins/jshs-strategy-research/` 的纯技能伴侣插件。它需要完整检出，不捆绑引擎、市场数据、凭据或 `output/`。

详见：
- `docs/agent/CODEX_PLUGIN.md`
- `docs/OPEN_SOURCE_RELEASE.md`

## 许可

MIT。详见 `LICENSE`

## 贡献

当前完整 V1 工作区是唯一维护的实现。在提交 PR 前：

1. 运行变更感知验证：`python tools\verify_changed.py --execute`
2. 确保测试通过：`python -m pytest tests web/tests -q`
3. 对于策略模板/能力变更：`python tools\llm_authoring_gate.py`
4. 覆盖率按 `config/coverage-groups-v1.json` 的总量与分组门槛执行。
5. 遵循 `.editorconfig` 和 `pyproject.toml` 的 Python 规则：4 空格、snake_case、双引号、
   Ruff 导入排序与格式检查；前端使用 `npm --prefix web/frontend run format:check`。
   修复命令和检查范围见 [项目手册“验证”](docs/handbook.md#11-验证)。

## 引用

如果在研究中使用本系统，请引用 SoftwareX 论文：

```bibtex
@article{jshs2026,
  title={A Rule-Strategy Backtesting System with LLM-Assisted Authoring},
  author={[待补充]},
  journal={SoftwareX},
  year={2026},
  note={[待补充 DOI]}
}
```

研究快照和封存数据已归档于 Zenodo: DOI `10.5281/zenodo.21979118`

---

**快速链接**
- [完整操作手册](docs/handbook.md)
- [策略 API 文档](strategies/templates/CONTRACT.md)
- [工具索引](tools/INDEX.md)
- [架构文档](docs/architecture/CURRENT_ARCHITECTURE.md)
- [开源发布边界](docs/OPEN_SOURCE_RELEASE.md)

## 业务与共享服务

数万或百万逻辑结构/参数候选的重复研究使用仓库内
[Strategy Lab](projects/strategy_lab/README.md)。它维护独立 Python 包、批量作者模板、
结构/参数候选账本和常驻执行工具，金融计算复用 V1。先在当前开发环境安装：

~~~powershell
python -m pip install --no-deps --no-build-isolation -e projects/strategy_lab
python -m strategy_lab --help
~~~

研究 profile 的 `data_directory` 按 profile 所在目录解析。每份配置独立绑定股票清单、交易日历和本地参考行情，
同一进程可交替加载多份配置。数据目录与结果目录的用法见 [Strategy Lab](projects/strategy_lab/README.md#复用与限制)。

后续 Codex 批量任务从 [AUTHORING.md](projects/strategy_lab/AUTHORING.md) 开始；
单策略作者入口保持不变。合成 fixture、样本编译、实际完成回测和性能验收分别记录。
批量候选使用 schema 2 内容/顺序绑定；旧产物保留并在新目录重生成。
指数/板块择时须预先提供固定本地输入，框架或依赖在批次中变化会被 worker 版本校验拒绝。
`python -m strategy_lab brief` 查询完整能力与接线，默认 scaffold 使用无投资公式的中性起点；
Codex 先自由编写不同逻辑再展开参数，`coverage --run <目录>` 区分配置能力与实际阶段证据。
多阶段策略使用[批量任务提示](projects/strategy_lab/docs/codex_task_template.md#多阶段策略任务)设计原型，
并通过代表候选核对信号、账户行为和阶段耗时。
百万逻辑结构使用 [结构策略生成](projects/strategy_lab/docs/composition.md)：schema 2 批次组合
类型化指标表达式、买卖条件和评分；count 为去重结构数，variants-per-logic 为每结构参数实例数。
冻结算子库内按依赖复用节点，`replay --candidate-id` 独立复跑，报告结构与实际输出多样性。

由 Codex 自由编写函数和内部阶段的新路线见
[自包含可组合模块方案](projects/strategy_lab/proposals/native_module/README.md)。
配套提供中性模板、原生装配参考及作者指南；MODULE_SPEC 使用 generate-module 冻结生成和 audit-module 逐条编译审计。
原生中性 scaffold 为 `--template native`，可改写的千组规模参考为 `--template native-reference`；
作者先按有效连接设计目标容量，原始 choices 乘积只作为上界，不能用参数变体补数。
百万接线参考为 `--template native-million`；原生生成与审计支持有界编译进程、整任务内存预算及进程树监测终止，
v3 库恢复核验完整内容摘要并避免旧前缀重复编译，最终全量重建审计保持；旧 v2 保留原始身份并只读兼容。
native v3 用 `generate-module --variants-per-assembly K` 分别统计装配与活跃参数实例，
冻结库共用 `run/resume/replay` 的四引擎 signal panel + curve 账户链。
`--export-observations` 按需保存日净收益与可用成交事件；独立 `screen --enable` 生成选择清单，
`replay --selection` 重跑代表。近似选择默认关闭，原候选库保持冻结；协议、旧 v2 兼容和完整示例见
[候选执行与筛选](projects/strategy_lab/docs/candidate_execution.md)。
原生显式纯图可复用有完整依赖身份的特征与截面节点；`--raw-cache-mb` 单独配置行情注释预算，
账户始终独立。合同及固定 1000 候选的实机命令见[原生缓存与测量](projects/strategy_lab/docs/native_cache.md)。
三类作者来源共用 check/contract 预检；native 的当前作者指南位于
[native_authoring.md](projects/strategy_lab/docs/native_authoring.md)。report 可显式导出及验证
相对路径 receipt 和可搬移工件包，保留旧运行身份，命令见候选执行合同。
候选在账户执行前比较两个完整交易日前缀。有效性通过的结果可进入收益排名和相似性计算。
新回执核验完整任务范围与已声明的账户观察。续跑可调整 worker 数量和内存预算，
并沿用 profile 绑定的数值执行配置。

日线 CLI、Web 和因子各自拥有业务公式，共用数据、计算、执行和结果服务。
程序化会话先应用配置覆盖，再构造 `SessionRequest.from_config(cfg, ...)`，交给
`run_backtest_session(request, print_summary=True)` 执行。

- 会话、准备/执行、输出提交与取消：见[会话执行合同](docs/architecture/CURRENT_ARCHITECTURE.md#session-execution-contract)。
- 各 preset 的账户模型、支持模式、静态装配与新增同类引擎的接入步骤：见[执行政策](docs/architecture/CURRENT_ARCHITECTURE.md#execution-policies)。会话入口解析并传递同一执行值；程序化宿主可向 `SessionRequest.from_config(..., execution=...)` 提供已解析政策，并向 `run_backtest_session(..., engine_catalog=...)` 提供冻结目录。作者预检显式接收 execution，Web 资源与隔离会话共用执行计划；产品开放范围仍单独登记。
- 面板、行空间和只读数组的所有权：见[数据与缓存合同](docs/architecture/CURRENT_ARCHITECTURE.md#panel-ownership)。
- 模块分工见[模块所有权](docs/architecture/MODULE_OWNERSHIP.md)；可选因子 host 的 `authoring=` 注入方式见[手册](docs/handbook.md#主体服务与业务所有权)。

本地验证与长任务进度说明统一维护在[手册“验证”](docs/handbook.md#11-验证)。
Web 使用与报告导出见 [Web 文档](web/README.md)。
策略详情可导出 Markdown 研究报告；训练、测试区间来自策略声明，缺失时显示“未披露”。

横截面接口与样本口径见 `strategies/templates/reference/cross_section.md`；单股投影与迭代诊断见同目录 `feedback.md`。

服务器升级到当前主线时，项目会话部署显式设置 `WEB_CODEX_EXECUTION_MODE=project`；默认 `native` 使用原生业务工具入口。整合与切换说明见 [服务器集成说明](docs/architecture/SERVER_MAIN_INTEGRATION_2026-11-09.md)。

Web 生产页面通过 `/api/codex/capabilities` 读取产品开放名单及每个模式的输入协议。应用层从执行政策派生输入类型、模型要求和调仓频率；新增同语义预设登记后，前端直接消费该协议。缺少协议时禁止提交，历史任务仍保留原条件。
任务条件概览和结果卡使用所选任务的能力展示权重、阶段和适用指标；规则演示由能力接口的 `demo_kind` 选择，缺少可用映射时显示“暂无该组合规则演示”。历史预设下线后仍可按已保存的权重或槽位字段查看任务条件。
