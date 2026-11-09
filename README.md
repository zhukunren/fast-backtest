# JSHS 急速回测系统

高性能 A 股日线回测系统，专注策略原型开发、批量回测和可复现研究。

Complete daily A-share backtesting workspace for strategy prototyping, batch
backtests, Web strategy-library review, and reproducible full-source delivery.
The supported source surface: the complete V1 workspace. Generate its
curated public candidate with `python tools\export_full_repo.py --clean`.

## 核心特性

**策略开发**
- 自然语言策略生成工作流，支持规则策略的快速迭代
- 78 个直接策略源码 owner：76 个完整市场 panel、1 个单股、1 个固定配置；Web catalog 独立拥有 27 个信号策略和 1 个动态目标仓位参考策略
- 面板原生执行：完整市场数据作为对齐数组处理，最小化开销
- 两种作者模式：规则/因子公式（分组 DataFrame）和专家数组路径

**回测引擎**
- 六种内置引擎预设：legacy、slot、slot_broker、broker、fixed_rebalance、target_weight
- 三种运行模式：curve（净值曲线）、assess（交易评估）、single（单股测试）
- Schema-v2 不可变结果：带原子发布的版本化 artifact generations
- A 股语义：T+1、涨跌停、停牌、成交量限制

TopN 仅使用信号时点数据，成交约束由执行层统一处理。旧的
`precheck_tradable_topn` / `PRECHECK_TRADABLE_TOPN` 配置已删除，使用前须移除。
启用 PIT 股票池时，历史 ST 状态一次性对齐为按日资格列；排除新买入不删除持仓所需行情。
具体边界见 [交易与数据合同](docs/handbook.md)。

动态目标仓位正在按[重构计划](docs/architecture/DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md)实施。
`portfolio.engine=target_weight` 已接通标准 CLI 的 `curve` 与 `assess` 路径；checked-in Web reference 仍只开放
`curve`：策略模块声明通用分配公式，框架在调仓日按实际账户计算绝对权重，于下一交易日开盘执行，并发布目标、
意图、成交、持仓与逐日账户产物。`assess` 从实际 fills 和窗口末实际持仓标记构建交易段摘要。Web 详情将目标与
实际仓位、现金、偏离和订单受阻原因分开显示。当前首版只支持收盘决策、`next_open` + T+1、无风险覆盖的 panel
策略；严格开盘成交不使用日终成交量，`enable_volume_limit=1` 会拒绝。`single`、择时/板块/持仓政策等未适配能力
仍明确拒绝，不能按完整动态组合支持宣传。

**Web 策略库**
- 研究体验：生产与 AI 问题草稿恢复、跨页面任务跟踪与站内完成通知、桌面并排 AI 分析、策略关注与保存筛选/对比组合，以及统一区间回测；详见 [Web 操作说明](web/README.md#研究操作连续性)。
- 策略库采用两层工具栏，预览侧栏支持调整宽度与收起；任务中心细分执行状态、显示最后同步时间，并支持完整键盘操作。
- Web 提问与保存筛选兼容普通 HTTP 访问；存储受限时关注与筛选仍在本次打开期间保留，任务中心避免旧响应覆盖新进度。
- 策略详情页右下角悬浮的“AI 助手”在滚动时保持可见，支持持续对话、自建诊断脚本、信号分析和原策略独立重跑；源码受沙箱保护，历史结果与新诊断结果分开保存，使用方式见 [Web 说明](web/README.md#ai-助手)。
- 策略生产：`/strategy-production` 默认打开“新建策略”，左侧按需切换生产记录；运行模式与组合方式收在高级设置，主工作区集中填写策略要求与生产设置；有效回测次数默认 20 次、上限 40 次；结果上方可展开固定条件并复用条件新建，逐轮结果、日志与运行配置按页签查看，不提供策略代码查看和下载；生成模型默认 GPT-5.6-Sol，Astra 灰色禁选
- 策略服务使用 `WEB_ACCESS_TOKEN` 访问令牌，后台使用 `WEB_ADMIN_TOKEN` 管理令牌；访问令牌不能执行后台管理操作，两种令牌在浏览器中分别保存。
- 策略服务的 `WEB_CODEX_BIN` 可填命令名或可执行文件路径；无效时修正或取消配置并重启 Web，排查步骤见 [Web 配置说明](web/README.md)。
- Web 组合方式统一为“独立槽位”“固定权重再平衡”“动态目标权重”，新建任务只提供这三种选择；页面使用策略服务状态与登录说明，提交任务仍需完成服务授权
- 内存超限时代理先优化同一策略的数据复制与中间列，再继续绩效迭代；逐轮结果区分“内存超限”和“重复已跳过”，日期、股票池与回测规则保持固定
- “Codex 项目会话超出内存限制”包含诊断子进程，由独立的 `WEB_CODEX_WORKER_RESERVE_MB` 控制；恢复会携带错误与实测峰值，先改为完整覆盖的分批诊断再继续；配置与恢复方式见 `web/README.md`
- 策略服务回合失败保留模型/账号不兼容等真实原因；更换模型可复用固定条件新建任务，见 `web/README.md`
- 策略生产提交回测后释放会话进程，回测结束恢复同一线程；内存不足时排队，待执行源码快照随任务保留，恢复不重复执行已提交结果
- Linux 低内存部署可显式启用有限 swap 准入，保留物理内存底线、cgroup 和换页压力保护，并限制为单 worker；默认每个策略完成后回收进程，worker 独立检查任务租约；配置见 `web/README.md`
- 策略工作台：搜索与列表优先，索引右侧默认显示筛选概况、选中后显示研究聚焦，筛选按需展开，已选条件可单独移除；支持表头排序、批量回测和手机浏览
- 批量回测采用受内存预算限制的独立 worker 进程；每个策略保留 Web 导出与正式缓存发布两段流程，部署参数见 `web/README.md`
- Linux 宿主机支持北京时间交易日 20:00 自动更新行情，完成后逐个刷新全部 Web 策略；超时清理、有限重试及 systemd 安装见 `web/README.md`“交易日自动更新”。
- 详情页面：先看收益和回撤，更多指标附解释；可缩放/全屏净值图的十字光标展示当日涨跌、持仓个股及浮动盈亏，支持持仓和成交明细，返回时保留目录筛选
- 详情阅读：固定页签和当前位置，长分析按需展开；工程错误以简明状态呈现，技术详情按需查看
- 策略对比：同时比较 2-4 个策略的净值、超额收益、相关性
- 维护后台：策略上传、数据刷新、版本更新（仅限可信管理员）

**数据与验证**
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

**使用 Codex 创建策略**

1. 从默认模板开始：`strategies/templates/iterative_template.py`
2. 在 `strategy_library/generated/<name>.py` 实现你的策略
3. 运行回测并迭代：

```powershell
python tools\codex_strategy.py backtest `
  --module strategy_library.generated.<name> `
  --start 20240101 --end 20260630
```

4. 查看 `summary.json` 中的结构化结果
5. 继续修改直到所有目标指标达标

进入生产或 `validated` 前，策略参数必须按业务量纲圆整后再参与实际信号计算：比例/收益率按百分比
百分点或固定业务步长圆整（例如 `0.04` 表示 4%、`0.085` 表示 8.5%）、比率通常一位业务小数、
窗口/持有期/数量/金额使用整数。圆整不是只改报告显示，
也不是把 `0.04` 直接变成整数 `0`；圆整后的源码必须重新完成样本外、成本和稳健性验证。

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

M5 示例位于 `web/factor_library/m5/`，只使用静态股票池 `300/301/688`，当前结果仍是
`Diagnostic`，不能解释为真实绩效结论。

**完整策略能力参考**

不要用最小片段推断作者 API。需要生成策略时，先读取
[`strategies/templates/FRAMEWORK_CAPABILITIES.md`](strategies/templates/FRAMEWORK_CAPABILITIES.md)，
再参考 [`capability_showcase.py`](strategies/templates/capability_showcase.py)。该完整
`REFERENCE_ONLY` 示例同时展示 `feature_scope`、股票内时序、额外字段、市场 rank/breadth、passthrough、
声明式横截面变换、类型化参数、TopN 优先级和 timing hook；实际策略仍从
`strategies/templates/iterative_template.py` 复制并只保留需要的能力。

复合策略使用节点级 `FeatureGraph`：`stock` 节点按股票、`date/date_group` 节点按日期块、纯 `row/date`
signal 节点按独立行或日期执行；跨日期窗口使用 halo/前缀状态，不直接截断。无论 scope 如何声明，市场
注入、信号、组合、broker、风险和 NAV 的所有权与顺序由框架维护。详见
[`docs/parallelization.md`](docs/parallelization.md) 和
[`strategies/API.md`](strategies/API.md)。

策略模块内部的 native 示例见
[`strategies/templates/native_feature_graph_template.py`](strategies/templates/native_feature_graph_template.py)。
它只展示纯股票内特征节点；真实复合策略应先用普通模板验证，再按 `stock -> barrier -> date/date_group
-> barrier -> signal` 迁移，并用逐列、raw signal 和 financial digest exact 对比确认结果未变。

**可选发现命令**

```powershell
# 查看可用字段
python tools\codex_strategy.py fields --configured

# 查询高级能力（市场特征、择时、板块等）
python tools\codex_strategy.py capabilities --runtime v1 --available-only

# 生成脚手架
python tools\codex_strategy.py scaffold --name <name> --profile rule --runtime v1
```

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

当前门槛：
- Python 测试：最新非外部套件结果和测试文件数量以 `config/module_inventory.json` 的 `quality_sources.last_full_non_external_run` 与 `counts.tests` 为准
- 覆盖率门槛：statement 84.70% / branch 70.30% / combined 81.05%，来源为 `config/coverage-groups-v1.json`
- 前端白名单：98.65% / 92.80%
- 前端全源：77.52% / 65.62% / 74.25% / 80.64%
- 零 npm 漏洞

## Panel 数据管理

**构建可分发数据包（维护者）**

本地开发环境可使用 `build_panel_parquet.py` 从 MySQL 单股表快速构建 Panel；它会使用 TuShare
获取股票目录和交易日历，并在 panel 旁边写出 `stock_basic.csv` 与 `trade_calendar.csv`：

```powershell
$env:TUSHARE_TOKEN = "..."
$env:MYSQL_PASSWORD = "..."
python tools\build_panel_parquet.py --db stock_data --verify
```

Web 管理后台不调用该脚本，而是调用 `tools/update_panel_online.py --mode auto`。在线更新统一按交易日
使用 TuShare `daily(trade_date=...)` 拉取全市场行情：已有 Panel 时从 manifest 的 `max_trade_date`
次日开始增量合并，无 Panel 时从配置的交易日起点逐日全量生成。在线请求频率和重试可通过 `PANEL_TUSHARE_MIN_INTERVAL_SEC`、
`PANEL_TUSHARE_RETRY_ATTEMPTS`、`PANEL_TUSHARE_RETRY_DELAY_SEC` 等环境变量调整。
增量准备阶段只读取 manifest 和 Parquet 元数据。每个交易日下载完成后立即保存到行情文件旁的
`.stock_daily.parquet.daily-staging` 目录，失败重试时复用通过校验的历史日期；当日和空响应重新请求。
历史行情按小批合并到临时文件，`--verify` 分批校验通过后才替换正式行情，控制台打印合并和校验的行数进度。
成功发布后清理本轮日期的暂存文件；试运行保留下载暂存但不改写正式行情。首次全量构建仍需在最终整理时持有全部新行情。
“更新数据”面板提供控制台日志，每 2 秒刷新更新程序输出：打印阶段、交易日、本日与累计行情条数、
完成数量、百分比、耗时、重试及失败原因。新日志自动滚动，向上查看历史时暂停跟随；保留最近输出。
完成后自动刷新本地最新行情日期；试运行不改写行情日期。直接运行在线更新脚本也会逐行打印，`--quiet` 隐藏普通进度。

运行时路径覆盖顺序和指数 AkShare 网络前置条件见 [`docs/full/data_onboarding.md`](docs/full/data_onboarding.md)。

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

[fixed_rebalance]
target_weights = {"159919.SZ":0.30,"511010.SH":0.15,"511260.SH":0.40,"518880.SH":0.075,"510170.SH":0.075}
symbol_type = etf
rebalance_frequency = month_start
```

然后运行 `python main.py`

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
`trade_segments_summary.csv`。风险覆盖、择时/板块、PIT/reference、`position_policy`、grouping 和日终成交量
参与率仍明确拒绝；checked-in Web reference 仍仅提供 `curve`。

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
`tools/profile_backtest.py` 和 `tools/benchmark_quant_runtime.py`；`tools/benchmark_parallel.py` 与
`tools/benchmark_codex_strategy.py` 用于可选的单次 Panel 并行 A/B 测量。历史 panel-native 配对报告和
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
- `tools/`：123 个 Python 工具（验证、基准、authoring、研究证据）

**设计原则**
- 性能优先：panel 一次密封，数组传递，惰性导入，130 模块预算（WP-46/47 owner split 后精确棘轮）
- 确定性：排序文件列表、稳定 DataFrame 顺序、SHA-256 验证
- 不可变性：密封 panel、冻结快照、原子 generation 发布
- 显式合约：类型化 decision/payload、静态引擎注册表、无反射 accessor

## 文档

- **操作手册**：`docs/handbook.md`（V1 运行合同、配置、验证）
- **架构**：`docs/architecture/CURRENT_ARCHITECTURE.md`
- **架构图与调用图**：`docs/architecture/DIAGRAMS.md`
- **策略 API**：`strategies/API.md`（公共合同、生命周期、能力）
- **变更路由**：`docs/CHANGE_RECIPES.md`（变更 → 验证映射）
- **产品边界**：`docs/PRODUCT_BOUNDARY.md`
- **工具索引**：`tools/INDEX.md`（110 个 Python 文件分类）
- **论文材料**：`docs/paper_submission/README.md`
- **中科院二区研究设计 V3**：[研究计划](docs/paper_submission/CAS_Q2_RESEARCH_PLAN_V3.md)与[执行交接](docs/paper_submission/CAS_Q2_EXECUTION_BRIEF_V3.md)；当前为待实施的反例缩减与修复效用研究，不是已完成实验。
- **ESWA V4 实验协议**：`docs/paper_submission/ESWA_EXECUTABLE_PROTOCOL.md`

## 配置

核心配置文件：`config/config.ini`（或 `config.local.ini` 本地覆盖）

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

环境变量优先级更高：运行时常用 `LOCAL_DATA_DIR`、`TRADE_CALENDAR_PATH`、`MYSQL_DAILY_FIELDS`、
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
- Pandas、NumPy、SQLAlchemy
- Flask、Waitress
- AkShare（运行时指数行情，无需 token）
- 本地 `stock_basic.csv` 和 `trade_calendar.csv`（默认与 panel 同目录）

**开发**
- Pytest、Mypy
- Node.js ^20.19.0 || ^22.12.0 || >=24.0.0
- npm（Vue 3、TypeScript、Vite）

**可选**
- TuShare token（维护者运行 `tools/build_panel_parquet.py` 构建可分发数据包；运行时和 Web 更新不依赖 MySQL）
- Git（版本控制、工作树隔离）

完整依赖见 `requirements.txt` 和 `constraints-ci.txt`

## Codex 伴侣插件

仓库包含 `plugins/jshs-strategy-research/` 的纯技能伴侣插件。它需要完整检出，不捆绑引擎、市场数据、凭据或 `output/`。

详见：
- `docs/agent/CODEX_PLUGIN.md`
- `OPEN_SOURCE_RELEASE.md`

## 许可

MIT。详见 `LICENSE`

## 贡献

当前完整 V1 工作区是唯一维护的实现。在提交 PR 前：

1. 运行变更感知验证：`python tools\verify_changed.py --execute`
2. 确保测试通过：`python -m pytest tests web/tests -q`
3. 对于策略模板/能力变更：`python tools\llm_authoring_gate.py`
4. 保持覆盖率：statement >= 84.70%, branch >= 70.30%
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
- [策略 API 文档](strategies/API.md)
- [工具索引](tools/INDEX.md)
- [架构文档](docs/architecture/CURRENT_ARCHITECTURE.md)
- [开源发布边界](OPEN_SOURCE_RELEASE.md)

## 业务与共享服务

日线回测入口、Web、因子保留各自的公式和业务逻辑，共用同进程数据、计算、执行及结果服务。
入口与依赖边界见 [模块所有权](docs/architecture/MODULE_OWNERSHIP.md)。
Web 特征公式的旧公共导入迁移见 [策略 API](strategies/API.md#具体-web-特征公式的所有权)。

可选因子模板 host 的两个 Python 工厂现在要求显式传入 `authoring=`；HTTP 路径与默认主站
只读行为保持现有合同。例如，外部 host 可这样接入因子服务：

```python
from factor_runtime import authoring_tools
from web.domains.factors import create_combined_factor_blueprint, create_template_blueprint

app.register_blueprint(create_template_blueprint(repo_root, authoring=authoring_tools))
```

组合工厂同样使用 `create_combined_factor_blueprint(web_root, authoring=authoring_tools)`。
模板写入授权继续由 host 的 `authorize_write` 回调提供；完整合同见 [项目手册](docs/handbook.md#主体服务与业务所有权)。

Web 策略详情的“策略报告”导出正式 Markdown 研究报告，包含回测记录中策略模块声明的训练、测试样本区间；未提供声明时显示“未披露”。
