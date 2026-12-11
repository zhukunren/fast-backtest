# JSHS 急速回测系统

A 股日线策略回测工作区。命令行可以运行单股、交易评估和组合净值回测，Web 工作台用于查看、比较和批量运行策略。

开发工作区在同一仓库中维护[产品文档](docs/README.md)和[研究资料](research/README.md)。策略草稿、历史批量负载和论文复算按研究主题查找。

本地试稿可通过 `scaffold --draft` 保存到 `workspace/strategy_drafts/`。[本地工作区草稿](strategies/templates/README.md#本地工作区草稿)
研究策略按实验放在 [research/strategies](research/strategies/README.md)。日常批量发现包含产品库与活动草稿，指定实验目录即可复跑历史批次。

## 快速开始

在项目根目录打开 PowerShell，安装依赖并用自带的合成行情跑一次离线回测。需要 Python 3.11 或更高版本。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -c constraints-ci.txt
python -m pip install --no-deps -e .
python tests\test_offline_smoke.py
```

**使用真实行情**。在 `config/config.local.ini` 设置 `[panel] path`，指向本地 `stock_daily.parquet`。同一目录需有 `stock_basic.csv` 和 `trade_calendar.csv`。首次配置可以从 `config/config.quickstart.ini` 复制一份作为起点。开启涨跌停检查时，默认还需执行日 `pre_close`。行情准备和字段要求见[数据接入说明](docs/full/data_onboarding.md)与[项目手册](docs/handbook.md)。

```powershell
python main.py
```

**启动 Web 工作台**。在同一虚拟环境运行以下命令。首次构建前端及服务启动选项见 [Web 使用说明](web/README.md)。

```powershell
python -m web
```

## 核心特性

- **编写策略**。使用确定性规则生成 TopN 信号或目标仓位。策略模板、检查命令与回测反馈见[策略作者入口](strategies/templates/README.md)。
- **选择引擎**。支持 `legacy`、`slot`、`slot_broker`、`broker`、`fixed_rebalance` 和 `target_weight`。成交、费用、槽位分配和胜率需按所选引擎解释。见[引擎配置](docs/configuration/README.md)、[交易评估统计口径](docs/handbook.md#交易评估统计口径)与[扩展执行预设](docs/architecture/SESSION_AND_ENGINES.md#引擎与账户政策)。
- **批量运行**。`python tools/multi_strategy_backtest.py` 新建批次并打印目录。`--output-dir <批次目录> --resume` 从账本续跑，`--worker-memory-mb` 指定每个常驻 worker 的内存预算，默认 6144 MiB。见[多策略并行](docs/parallelization.md#多策略并行)。
- **复用行情与进程**。反复使用同一行情窗口时可配置[单策略行情快照](docs/parallelization.md#单策略行情快照)。Web 隔离回测支持[一次性待命进程](web/README.md#回测待命进程)。
- **预编译算子**。Windows x64 可以构建滞后、滚动均值和逐股持仓收益算子，兼容输入自动走预编译路径。 [构建说明](docs/parallelization.md#windows-原生滞后算子)
- **复核结果**。Web 工作台提供净值、持仓、成交、策略对比和任务记录。研究实验的来源与复算步骤见[论文工作线](research/papers/paper_submission/current_q2/README.md)。

## 统一策略库

CLI 与 Web 共用根目录 `strategy_library/` 中的策略源码。Web 展示范围由 `strategy_library/published/<名称>/config.ini` 决定。例如，Web 条目 `assess_20261123_001` 通过发布配置绑定 `strategy_library.generated.distinct100_board_spread`，CLI 可指定同一个模块。发布配置保留该条目的回测参数，描述文件绑定真实源码的 SHA-256。迁移时保留旧模块供既有 CLI 命令和研究复算使用，整库批跑按源码出处与字节内容识别迁移副本。

预备跨目录迁移的便携策略和回退材料时，使用离线迁移批次工具。 [发布策略迁移预备](tools/README.md#发布策略迁移预备)

已有服务器升级时，停止 Web 后迁移本地回测缓存和上传包。命令与目录示例见[策略目录](web/README.md#策略目录)。

本地批跑也可按 Web 名称选择同一份源码。

```powershell
python tools/multi_strategy_backtest.py --dir strategy_library assess_20261123_001
```

## 策略开发工作流

本地主机开发、服务器运行时，可用 `python tools/publish_strategy.py` 一键校验和上传策略包，
可选提交回测、等待任务并输出策略页面与任务编号。离线预检使用 `--strategy-dir <目录> --dry-run`；
远程地址由 `BACKTEST_SERVER_URL` 提供，管理令牌通过 `WEB_ADMIN_TOKEN` 提供。
完整发布与继续查询示例见 [本地策略发布到服务器](tools/README.md#本地策略发布到服务器)。
服务器仍负责行情、依赖和执行准入，上传不会自动修改可信源码清单。

从[策略作者入口](strategies/templates/README.md)开始。默认在主仓库逐个编写策略、运行目标回测并迭代，
一个或多个策略均采用此流程。只有用户明确指定使用批量策略生产回测子系统（Strategy Lab）时才切换。

`contract` 查询会返回任务简报、实际输入覆盖及本地回测命令模板，支持同时传入收益、回撤和胜率目标。
每次目标回测自动在输出目录保存完整源码快照，失败尝试也保留；摘要中的 `source_snapshot` 可恢复该轮
确切源码。运行期间源码改变会使结果无效。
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

[因子研究子项目](projects/factor_research/README.md)承载八套通用模板、CLI 编排、评估和报告实现，包含 M5 复跑示例。
构建独立安装的因子研究原型时运行 `python tools/build_factor_research.py`。 [独立安装原型](projects/factor_research/README.md#独立安装原型)
在仓库根目录运行 `python -m projects.factor_research`，既有 `python tools/codex_factor.py` 接受同样的命令和参数。

因子 CLI 和 Web 只读工作区仍与策略执行隔离。因子目录的 `config.ini` 是 RunContract 的权威配置，
配置 canonical hash 会绑定运行身份；源码重复声明不一致时返回 `Invalid`。

可用 `templates` 和 `scaffold-template` 从八种模板生成源码与配套配置；`report` 读取完整
结果目录，按可比较合同与预测周期排名，并输出配对 Rank IC 统计诊断。具体命令见
[因子研究快速入门](docs/FACTOR_RESEARCH_QUICKSTART.md)。

```powershell
python -m projects.factor_research check --module factor_library.generated.<name> --config <name>.config.ini
python -m projects.factor_research evaluate --module factor_library.generated.<name> --config <name>.config.ini --panel <panel.csv-or-parquet> --calendar <trade_calendar.csv-or-parquet> --output output\factor_runs\<name>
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
策略助手使用管理凭据，Codex 页面接受管理员令牌或个人令牌。共享访问令牌用于普通回测服务。

研究总览 `/` 提供可切换的近期回测快照、全库覆盖情况、我的关注和风格分布。策略目录 `/strategies` 以卡片并排展示策略，点击“查看档案”可进入净值、持仓、账本、规则与研究诊断。
目录支持分类筛选、分页、策略对比、导出和按日期区间发起回测。未回测策略也可阅读规则。
站点统一使用 Vue 3 前端，旧三套视觉设计原型与选择页已移除；持仓规则教学演示继续保留。
卡片和指标表均可切换显示密度。点击预览打开对应策略的研究摘要，窄屏在卡片内查看净值。
详情优先呈现主要图表与重新回测入口。策略对比页按所选回测版本一起加载曲线与评分。评分暂不可用时，仍可查看曲线并单独重试评分。
因子只读工作区用中文说明结果状态和静态股票池限制，缺失指标显示“未生成”；支持原位选择与可比结果的 RankIC、衰减图。
实际页面标题、返回导航、窄屏与亮暗主题的逐页验证见 [前端页面说明](web/frontend/README.md#页面阅读与视觉验证)。
页面取色自东吴证券标志，深蓝用于导航与主操作，亮蓝用于净值曲线与选中提示。正文 13px，策略卡片标题 17px，辅助信息 12px。手机端策略与因子目录纵向排列，通过“更多指标”可查看次要数据。
手机端详情的次要净值操作收在“图表工具”中；策略对比用颜色和线型区分曲线，因子 IC 图提供日期与数值刻度，窄屏因子对比按条目显示指标名称。
选中后的研究聚焦支持按当前筛选与排序左右切换策略，有可用结果时可在大图逐日查看；净值图支持直接拖动框选、显示区间统计、右键／Esc 清除及放大选区，
并提供日期精确选择、悬停预览、单击固定日期和独立基准／超额开关。
全周期从回测首日选起时，区间收益和最大回撤计入首日相对初始净值的变化。后续区间从选中首日净值起算。
策略目录与详情的全周期年化收益共用同一结果，按每年 250 个交易日和实际净值点数折算。
净值工具栏可一键选择历史极端行情区间；绩效页“回测历史”支持两次已保存结果的曲线、指标与配置差异比较。
点击账本或持仓表的股票代码，可在右侧抽屉查看日 K、成交量及该次回测的逐笔 B/S 成交标记。
桌面档案使用独立的分区目录、交互净值图和全周期指标面板，手机通过档案目录选择分区。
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
python -m pytest tests\web\test_web_strategy_panel_migration.py -q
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

业务代码通过 `data.resolve_panel_path(path, cfg=cfg)` 获取具体的行情文件或目录。 [路径解析合同](docs/validation/pydantic.md#行情路径解析)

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

Complete daily A-share backtesting workspace for strategy prototyping, batch
backtests, Web strategy-library review, and reproducible full-source delivery.
The supported source surface: the complete V1 workspace.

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

真实行情 profile 输出请求、实际载入、缺失及信号股票数，并列出缺行情代码。阶段耗时以秒计，计数和内存预算分别见 `stage_counts` 和 `stage_bytes`。

`broker` 与 `slot_broker` 可使用实施公告的历史快照核对税前分红、应收现金及转增股份，见[现金分红与送转入账](docs/configuration/README.md#现金分红与送转入账)。

## 研究可复现性

项目包含 SoftwareX 论文的完整评估证据：

- **纵向案例**：22 轮迭代搜索，21 次源码转换，完整审计轨迹
- **前瞻多任务**：6 个规则家族 → 28 个有效候选 → 6 个首次达标策略
- **封存验证**：6 个终端策略在 2024-2025 封存数据上的联合目标测试（0/6 通过）
- **合约基准**：162 样本检测 JSHS 108/108 vs 通用对比器 0/108 建模故障
- **性能测量**：7 个案例、20 对内部等价性声明的精确输出一致性

冻结协议、终端源码和封存证据的 SHA-256 哈希值见 `research/papers/paper_submission/supplementary_material.md`。
SoftwareX release 的论文实验、D4 和 panel-native benchmark runner 属于历史工具，当前 checkout 仅保留其
结果和说明；ESWA V4 使用上文所述的新 protocol runner，不宣称能够重放历史 SoftwareX 结果。

## 架构概览

日常从对应职责目录进入。共享框架在 `src/`，配置与行情在 `config/` 和 `data/`，作者合同与产品策略在 `strategies/` 和 `strategy_library/`。因子、批量研究工具归 `projects/`，实验源码与论文归 `research/`。测试及共享夹具统一在 `tests/`。完整目录图见[项目手册](docs/handbook.md#2-目录)。

```
main.py → src/app/ → src/backtest/orchestration/ → engines/ → result/
          ↓                                    ↓
    strategies/api ← strategy_library/    decisions/
          ↓                                    ↓
    panel_native/ (sealed arrays)      panel_native/
```

**关键模块**
- `src/app/`：会话编排、配置校验、策略加载、引导
- `src/backtest/orchestration/`：模式路由、信号 pipeline、引擎组合根
- `src/backtest/panel_native/`：密封 panel、位置索引、只读列存储
- `src/backtest/engines/`：六个不可变内置引擎预设，其中 `target_weight` 为策略驱动的动态账本路径
- `src/backtest/result/`：Schema-v2 `RunResult` 与显式执行 artifacts
- `strategies/`：策略 API、加载器、校验、模板
- `strategy_library/`：具体策略（builtin/generated/custom/validated）
- `data/`：行情读取器、交易日历、panel 快照
- `web/`：Flask 后端 + Vue 3 前端
- `tools/`：验证、基准、authoring 和研究证据工具，数量由 inventory 审计实时统计

**设计原则**
- 性能优先：panel 一次密封，数组传递，惰性导入；运行时模块上限见 `tests/architecture/test_runtime_import_footprint.py`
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
- **论文材料**：`research/papers/paper_submission/README.md`
- [JSS 论文子项目](projects/paper_q2_study/README.md)提供统计复算、表图和审稿附件的生成入口。
- **当前版本论文**。参见 [JSS 主稿与投稿资料](research/papers/paper_submission/current_q2/jss_submission_review_zh.md)。解压随稿的统计附件后，运行 `python reproduce.py` 可复算主要数字、图 2 和图 3 的数值，以及 120 秒实测结果。[研究记录](research/papers/paper_submission/current_q2/README.md)
- **ESWA V4 实验协议**：`research/papers/paper_submission/ESWA_EXECUTABLE_PROTOCOL.md`

## 配置

核心配置文件：`config/config.ini`（或 `config.local.ini` 本地覆盖）

### 引擎选择与兼容性

新生产策略建议显式使用 `engine = slot_broker`，按现金、整手、费用及逐笔账本核验结果。
现有 `legacy` 配置继续保留原语义，用于历史结果复现；下方示例亦保留该兼容配置。
切换引擎会改变成交数量、现金与费用口径，必须重新回测，不能直接沿用旧绩效。

论文与实验工具是可选消费者，不是生产回测的前置步骤。边界沿用
`config/module_inventory.json` 的 `experimental` 登记；`research/paper_q2_study`、
`research/eswa_experiments` 和 `factor_runtime` 不应成为核心交易模块的依赖。
`quant_runtime` 是共享核心能力，不在实验隔离范围内。

**关键设置**

```ini
[backtest]
start_time = 20240102
end_time = 20260623
universe_prefixes = 300,301,688  # 创业板、科创板
exclude_st = 1

[run]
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
- TuShare Token（运行 `tools/update_panel_online.py --mode auto --verify` 构建或更新本地行情）
- Git（版本控制、工作树隔离）

完整依赖见 `requirements.txt` 和 `constraints-ci.txt`

## Codex 伴侣插件

`jshs-strategy-research` 在 Codex 桌面端的本地会话中调用 JSHS V1 引擎。打开 V1 公开源码包
或开发检出后，可以直接用中文提问，例如“上周五哪些股票突破了前 20 日高点？”或“这个策略上次回测有几笔交易，胜率多少？”
插件使用本地行情及已有结果，给出日期、命中条件或胜率分母。需要在线建库或更新时，
在本机配置 TuShare Token 并使用 `$jshs-workspace-setup`。编写与改进策略使用 `$strategy-research`。
安装及送审见 [Codex 插件指南](docs/agent/CODEX_PLUGIN.md)，源码发布范围见
[开源发布指南](docs/OPEN_SOURCE_RELEASE.md)。

## 许可

MIT。详见 `LICENSE`

## 贡献

当前完整 V1 工作区是唯一维护的实现。在提交 PR 前：

1. 运行变更感知验证：`python tools\verify_changed.py --execute`
2. 确保测试通过：`python -m pytest tests -q`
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

用户指定使用批量策略生产回测子系统时，可通过仓库内的
[Strategy Lab](projects/strategy_lab/README.md) 研究数万或百万逻辑结构或参数候选。它维护独立 Python 包、批量作者模板、
结构/参数候选账本和常驻执行工具，金融计算复用 V1。先在当前开发环境安装：

~~~powershell
python -m pip install --no-deps --no-build-isolation -e projects/strategy_lab
python -m strategy_lab --help
~~~

研究 profile 的 `data_directory` 按 profile 所在目录解析。每份配置独立绑定股票清单、交易日历和本地参考行情，
同一进程可交替加载多份配置。数据目录与结果目录的用法见 [Strategy Lab](projects/strategy_lab/README.md#复用与限制)。

进入该子系统后，从 [AUTHORING.md](projects/strategy_lab/AUTHORING.md) 开始。
合成 fixture、样本编译、实际完成回测和性能验收分别记录。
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
- 新代码使用各模块的实际导入路径。冻结策略仍用的三个旧名及对应实现见[模块所有权](docs/architecture/MODULE_OWNERSHIP.md#冻结策略与历史来源)。可选因子 host 的 `authoring=` 注入方式见[手册](docs/handbook.md#主体服务与业务所有权)。

本地验证与长任务进度说明统一维护在[手册“验证”](docs/handbook.md#11-验证)。
Web 使用与报告导出见 [Web 文档](web/README.md)。
策略详情可导出 Markdown 研究报告；训练、测试区间来自策略声明，缺失时显示“未披露”。
详情页的净值、明细与导出报告使用打开时的同一次回测结果。新结果发布后可通过“更多 → 刷新数据”切换。

横截面接口与样本口径见 `strategies/templates/reference/cross_section.md`；单股投影与迭代诊断见同目录 `feedback.md`。

服务器升级到当前主线时，项目会话部署显式设置 `WEB_CODEX_EXECUTION_MODE=project`；默认 `native` 使用原生业务工具入口。整合与切换说明见 [服务器集成说明](docs/architecture/SERVER_MAIN_INTEGRATION_2026-11-09.md)。

Web 生产页面通过 `/api/codex/capabilities` 读取产品开放名单及每个模式的输入协议。应用层从执行政策派生输入类型、模型要求和调仓频率；新增同语义预设登记后，前端直接消费该协议。缺少协议时禁止提交，历史任务仍保留原条件。
任务条件概览和结果卡使用所选任务的能力展示权重、阶段和适用指标；规则演示由能力接口的 `demo_kind` 选择，缺少可用映射时显示“暂无该组合规则演示”。历史预设下线后仍可按已保存的权重或槽位字段查看任务条件。
