# Docs Index

Status: active
Last verified: 2026-11-06

论文研究当前入口为 `docs/paper_submission/current_q2/README.md`：按当前软件重写大纲、
实验计划和稿件，重新采集性能、盲评分和预算效用证据；旧 SoftwareX 结果与 CPPR 设计均为历史参考。
新研究代码位于 `tools/paper_q2_study/`，沿用研究工具验证路由，不更改生产策略或历史基线。
英文正文源文件为 [`manuscript.tex`](paper_submission/current_q2/manuscript.tex)，统计和图表由本轮
冻结记录重新生成；完整执行入口与证据边界见该工作线 README。
2026-10-30 大修补充了配对批次重排、成本交叉点、联合任务、账户语义样例和随机顺序性能复测；
新增结果均为事后分析，见 [修订计划](paper_submission/current_q2/revision_plan.md) 与
[逐项回复](paper_submission/current_q2/revision_response.md)。原正式评分与回测记录保持冻结。
完整标签口径审计和已完成的新候选复验见
[研究工作线](paper_submission/current_q2/README.md#标签口径审计与独立候选复验)：新评分与分析实现均须先于新回测锁定。
第二轮复审的逐项状态与交叉点不确定性见 [补强回复](paper_submission/current_q2/revision_response.md#第二轮复审语义影响与独立复验)。
176 个新程序的 352 次有效评价达到预定主复验判据；其证据已整合进
[28 页主稿](../output/pdf/current_q2_manuscript.pdf)。[英文增补稿](paper_submission/current_q2/replication_addendum.tex)
与独立图表保留为工作材料。投稿前的有限修改见
[逐项回复](paper_submission/current_q2/revision_response.md#投稿前有限修改选择约束成本口径与材料核查)；
[最新准备包](../output/pdf/current_q2_presubmission_package_20261107.zip) 提供当前 PDF、可编译源码和不含真实成交价账本的统计复算层。
该层从派生周期收益复算标签，不重复底层账本重建；对外共享授权文件待补，完整审计账本保留在本地。

新生产策略的 `slot_broker` 建议、历史 `legacy` 兼容及实验依赖边界见
[引擎选择与兼容性](../README.md#引擎选择与兼容性)。

架构收口后的正式计划、共享作者 API、唯一 Web 任务生命周期和实验能力边界见
[当前架构](architecture/CURRENT_ARCHITECTURE.md#作者与工具维护边界)；
[验证要求](validation/pydantic.md#架构收口验证)覆盖两端一致性、加载边界、任务异常清理与租约竞态，
以及工具登记派生和非法输入拒绝。

TopN 排序的候选行内存边界、混合数值类型与串并行一致性回归见
[金融因果性与成交规则专项回归](validation/pydantic.md#金融因果性与成交规则专项回归)。
行情结束后的槽位保留、证券身份校验、跌停/无量重试约束、费用重放和期末估值报告见
[持仓证券归属与缺行情估值](validation/pydantic.md#持仓证券归属与缺行情估值)。

维护分工见 [模块所有权](architecture/MODULE_OWNERSHIP.md#维护范围与功能保留)；
源码、风控目标、持仓投影、离线执行及验收工具的去重要求见
[维护面收敛验证](validation/pydantic.md#维护面收敛验证)。
当前目录增删、最小回归样例与冻结验收的边界见 [策略生命周期验证](validation/pydantic.md#策略生命周期验证)。
验证 case 的当前实现归属见 [策略验证实现边界](validation/strategy_validation.md#实现边界)。
数据更新配置与逐标的编排的单一所有权见 [工具说明](../tools/README.md#数据)。

工具的常用入口与合并命令见 [tools/README.md](../tools/README.md)；根层保留 CLI，内部实现集中于 `tools/_support/`。

本页是主项目文档的唯一总入口。子系统细节由各自索引维护；已完成计划、旧审计和评分
快照不留在活动文档树中，需要时从 Git 历史取回。

当前公共发行面只有完整 V1 工作区；独立 alpha 公共包已退役。每个 Web catalog 目录独立拥有
`config.ini`、`strategy.py` 和与源码哈希绑定的 LLM 描述；同名策略文件只可作为对照，不能自动同步、
互相导入或抽取跨策略公共公式。

策略生产与 Web 统一使用配置中的唯一行情路径。原始资金流的同文件补列、断点续跑和字段缺失规则
见 [`tools/README.md`](../tools/README.md#统一行情原始资金流补列)，原列精确与失败恢复要求见
[`验证合同`](validation/pydantic.md#统一行情原始资金流补列)。

原始流通股本补列见 [`股本入口`](../tools/README.md#原始流通股本)。字段目录的可选输入不代表已具备
日内可用性；报告滞后、匹配分母与策略内市值计算规则见 `strategies/templates/reference/data.md`。
同一入口的 `enrich-total-share` 供应原始总股本；总规模与流通规模的定义必须与策略假设对应。

标准模板接线与策略隔离合同见 `strategies/templates/CONTRACT.md`；正式回测、同名节点隔离、辅助函数及参数变更失效
由 `tests/test_strategy_runtime_isolation.py` 覆盖，并纳入完整 `llm_authoring_gate`。

策略作者的唯一资料入口为 [strategies/templates/README.md](../strategies/templates/README.md)：
[CONTRACT](../strategies/templates/CONTRACT.md) 拥有接口规则，
[CAPABILITIES](../strategies/templates/CAPABILITIES.md) 是注册表生成的完整目录，专题细节位于同目录 reference。
旧 API、模板说明和 recipes 只保留导航。对应验证边界见 [作者合同验证](validation/pydantic.md#统一作者合同与任务反馈)。

规则类策略边界以 `docs/PRODUCT_BOUNDARY.md` 和 `strategies/templates/CONTRACT.md` 为准；
`.agents/skills/strategy-research/SKILL.md`、标准模板和作者合同均明确禁止机器学习训练、预测及拟合评分器，
包括预训练或把学习得到的树/权重嵌入源码。描述性统计与显式规则参数迭代仍允许。

当前 29-owner 正式金融/性能协议、配对续跑与资源保护见 `docs/validation/pydantic.md` 的 Web 配对验收合同；
入口为 `tools/build_web27_protocol.py` 和 `tools/rewrite_acceptance.py`，协议测试在 `tests/test_rewrite_acceptance_capture.py`。

观测器采用单次进程树/USS 读取；测量源码固定、完整工作负载复用和中断恢复同样由上述协议测试覆盖。

2026-10-27 本轮改用 `rewrite_acceptance.py --final-returns-only`，仅验收 29 个策略最终累计收益率精确一致；
性能验收已停止，策略生产已按用户后续指令恢复。实现为 `tools/_support/rewrite_acceptance_final_returns.py`，
专项测试为 `tests/test_web_final_returns_acceptance.py`；该报告不构成完整金融或性能验收证据。

## 权威层级

- **canonical**：`docs/handbook.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、
  `docs/PRODUCT_BOUNDARY.md` 和对应的 API/validation 合同；描述当前实现事实。
- **reference**：`docs/CHANGE_RECIPES.md`、本页和各子系统 README；负责入口和验证路由，规则源是
  `config/change-impact.json`。
- **historical**：已关闭计划、审计快照和论文材料；除非明确标注当前边界，否则不能作为实现依据。

## 从这里开始

### 快速开始
- **`docs/QUICKSTART.md`** - 5 分钟安装与运行：依赖安装、首次回测、常用命令
- **`docs/TROUBLESHOOTING.md`** - 故障排查：常见错误、诊断方法、解决方案
- **`CONTRIBUTING.md`** - 贡献指南：工作流程、PR 规范、验证要求

### 核心文档

- `docs/handbook.md` - 日常操作、数据准备、交易语义、验证命令与长任务进度。
- `docs/architecture/CURRENT_ARCHITECTURE.md` - 会话/准备/执行/发布合同、账户政策、数据读取编排与查询所有权、依赖边界。
- `docs/architecture/MODULE_OWNERSHIP.md` - 模块职责与消费者；数量从实际 inventory 审计读取。
- `docs/validation/pydantic.md` - 必须保留的验证合同、证据边界与相关专项测试。
- `docs/parallelization.md` - 并行调度、状态边界与真实性能验收。
- `strategies/templates/CONTRACT.md` - 策略 API 与能力合同；模板选择见 `strategies/templates/README.md`。
- `web/README.md` - Web 的使用、维护、鉴权与运行边界，含策略库单 worker 预算、Windows commit/物理内存准入与回收。
- `docs/agent/CODEX_PLUGIN.md` - JSHS companion plugin 的安装与完整 checkout 依赖。
- `OPEN_SOURCE_RELEASE.md`、`docs/full/public_release.md` - 数据授权、完整公共源码导出与发布验证。
- `docs/full/public_readme_zh.md` - 公共仓库的中文安装与运行说明。

本索引只负责定位：当前规则在上述文档维护，历史测量与阶段结果在对应执行记录维护。
不在索引重复测试数量、覆盖率、依赖版本和运行合同。

### 开发指南

- 研究操作连续性：生产与 AI 草稿恢复、统一任务中心、并排分析、策略关注、保存筛选/对比及统一区间回测，见 `web/README.md`“研究操作连续性”；交互验证边界见 `docs/validation/pydantic.md`。
- Web HTTP 提问/保存兼容、存储受限时的偏好保留和任务旧响应隔离同见上述操作说明；对应前端回归场景见 `docs/validation/pydantic.md`。
- 策略库两层工具栏、可调宽度与可收起的预览侧栏、任务状态/同步时间及抽屉键盘操作见 `web/README.md`；亮暗主题与窄屏验证边界见 `web/frontend/README.md`。
- 绩效图十字光标的日涨跌、当日持仓与个股浮动盈亏口径见 `web/README.md`，日期对齐、跨槽位合并及异步加载验证见 `docs/validation/pydantic.md`。

Web 阅读体验、故障提示分层及生产启动的令牌长度配置见 `web/README.md`：固定页签、手机双行导航、按需展开、子锚点兼容及技术详情入口。
维护台统一逐交易日拉取全市场行情；实时控制台日志、交易日下载计数、行情条数、处理阶段及试运行行为见 `web/README.md`“维护台”，
专项验证见 `docs/validation/pydantic.md`。
交易日 20:00 行情更新与全部策略串行回测的宿主机定时器、失败重试和状态查询见
`web/README.md`“交易日自动更新”；进程树终止与异常恢复的测试边界见 `docs/validation/pydantic.md`。

- `web/README.md` - 正式索引浏览策略仓库：精简首页、按需筛选、默认筛选概况与选中后的研究聚焦、可移除条件标签、分层指标说明、原位预览、净值框选与历史情景、双版本回测比较、个股 K 线成交穿透、筛选分页、六页签详情、双栏规则、成交／订单账本、任务回测及维护台。
- **`docs/guides/VERIFICATION_GUIDE.md`** - 验证指南：决策树、门禁类型、验证级别
- **`docs/TESTING.md`** - 测试指南：测试组织、编写测试、覆盖率要求
- **`strategies/templates/README.md`** - 唯一策略作者入口：默认工作流、合同、能力目录和按需参考
- **`docs/configuration/README.md`** - 配置参考：环境变量、INI 部分、优先级

### 架构与验证
- [V1 主执行链重构计划](architecture/V1_EXECUTION_CORE_REFACTOR_PLAN_2026-10-20.md) - `IMPLEMENTING / E08`：E00–E07 已完成，生产消费者使用唯一会话请求和显式准备/执行/投影边界，旧混合入口与整批缓存已移除；当前正在执行 E08 全量集成验收，结果以执行记录中的当前源码证据为准。
- E08 的依赖安全更新、单股滚动结果对齐及动态能力清单验证见 `docs/validation/pydantic.md`；全市场配对保留原资源准入条件。
- [Codex Web 策略生产隔离与源码保密执行计划](architecture/CODEX_WEB_STRATEGY_ISOLATION_EXECUTION_PLAN_2026-10-12.md) - `IMPLEMENTING / M1_BASIC_CLOSED_LOOP_PASS`：保留 Python SDK，含 40 个任务、依赖、26 条验收及文件落点。P6 五项真实统一复验已同源码通过；第 14 节保留历史失败和剩余验收。P7 的团队内部本机部署与个人 Plus/Pro 认证边界、金融 golden 修复、对抗提示资源待验、完整门禁发现的依赖环及修复见第 15 节；未开放普通用户。
- `docs/agent/CODEX_ONLY_WORKFLOW.md` - 用户显式要求时的 promotion、campaign 和 sealed holdout 正式工作流。
- 策略工作流与能力选择见 `strategies/templates/README.md`；横截面接线见
  `strategies/templates/reference/cross_section.md`，实际过滤计数与运行结果中的基础反馈见 `strategies/templates/reference/feedback.md`。
  接口合同在 `strategies/templates/CONTRACT.md`，默认短目录与按需详情由本地/Web 共用运行时注册表。
- `web/README.md#codex-策略生产面板` - Python SDK 本机登录、六种组合动画（含 TopN 入槽、买卖日期与槽位资产面积）与三种模式、固定条件回测、个人策略保存/重跑、补充要求与继续研究；普通用户发布和认证限制见执行计划，验证边界见 `docs/validation/pydantic.md`。
- `docs/CHANGE_RECIPES.md` - 按变更面选择本地最小验证和 CI/full gate 的路由表；机器规则见 `config/change-impact.json`。
- **`docs/architecture/MODULE_OWNERSHIP.md`** - 主体与日线/Web/因子的实际入口、公共合同、因子作者服务注入、六种引擎差异和导入边界
- `config/module_inventory.json` - 机器可读的模块状态、owner、消费者、测试入口、公共路径和质量来源清单。
- `tools/audit_module_inventory.py` - 校验职责、路径和覆盖率来源，自动生成策略/工具/测试与公共入口数量；可用 `--json-out` 保存当前报告。
- `tools/audit_web_strategy_drift.py` - 统计信号型 Web 策略与独立参考实现的 hash、逻辑相似度和漂移状态；结果是 owner 审计，不是自动同步或公式抽取的授权。
- `tools/audit_dependency_graph.py` - 检查活动产品源码的本地 import graph，禁止新增依赖环。
- `docs/validation/pydantic.md` - 数据与生产证据合同，含 Numba 不可用时 rolling 的 Pandas exact、Web 发布文件字节与事务顺序、Codex 摘要校验及遵循既有排除配置的 Windows staged Ruff 分批检查。
- `tools/test_run_metrics.py` - 从 JUnit XML 生成测试耗时、失败定位、慢测试和多次运行波动率指标。
- `tools/_support/public_surface_metrics.py` - 静态统计公共 CLI、Web route 声明、facade 和 compatibility surface；数量由 inventory 审计报告生成，显式路径与职责仍校验。
- `config/web_strategy_drift_baseline.json` - Web 策略 drift 的受审计基线；只有确认 owner/迁移变化后才能更新。
- `tests_support/web_strategy_inventory.py` - 按配置动态发现 Web 策略；历史迁移清单保留完整比较，新增策略自动进入产品合同与作者门禁，规则见 `docs/validation/pydantic.md`。
- `config/web_strategy_drift_dispositions.json` - 6 个 Web logic drift owner 的人工处置记录；门禁要求每个漂移项都有明确保留或退役决定，不引入跨策略共享实现。
- `docs/STORAGE_GOVERNANCE.md` - 存储治理指南：每日 04:30 的 output 定时清理、7 天工具/无关联运行产物、30 天日志、论文证据归档和工作树维护。
- `tools/output_gc.py` - 查看 cache/temp 路径并清理过期工作区、工具产物、无关联 Web 运行和运维日志；默认 dry-run，保留任务、已安装策略与研究证据。定时配置见 `tools/output_gc.service` / `tools/output_gc.timer`。
- `tools/cleanup_immediate.ps1` - 立即释放空间的安全清理脚本：删除历史重构工作树、prunable worktrees 和旧 agent 运行产物。
- `docs/paper_submission/README.md` - 论文投稿入口；其中的 SoftwareX Current-Version V2 计划和稿件草稿是当前工作线，旧稿件、历史实验和 release 记录仍绑定不可变的 `softwarex-v1.0.0` 归档。
- `docs/paper_submission/softwarex_current_v2_plan.md` - 基于当前 V1 工作区的 SoftwareX 研究问题、证据门禁、冻结发布和撰稿计划。
- `docs/paper_submission/softwarex_current_v2_manuscript.md` - 当前版本 SoftwareX 英文稿件初稿，待最终 release 证据填入结果。
- `docs/paper_submission/research_snapshot_release.md` - 已评价 V1 软件快照的历史边界、候选轨迹、发布身份和归档证据；快照构建与审计命令只适用于对应的不可变 release。
- `docs/paper_submission/independent_reproduction_protocol.md` - 绑定历史 release 的独立第三方复现协议；当前 checkout 不再提供其中的论文实验、D4 或 panel-native benchmark runner。
- `docs/paper_submission/ESWA_EXECUTABLE_PROTOCOL.md` - 当前维护的 ESWA V4 可执行实验层；提供 formal/pilot protocol、matched-budget runner、trajectory logging、结果提取和 OOS freeze 入口。
- `docs/paper_submission/CAS_Q2_RESEARCH_PLAN_V3.md` - 中科院二区研究当前设计：缩减质量主终点、隐藏规格修复关键次终点、现代依赖强基线、三种预算、自然错误 pilot、盲态扩样与第 4 周决策；尚未实现或产生正式结果。执行交接见 `docs/paper_submission/CAS_Q2_EXECUTION_BRIEF_V3.md`；V2 计划及交接保留作历史对照。
- `docs/chinese_journal_submission/README.md` - 不绑定具体刊物模板的中文期刊备选投稿包；定位为 Codex 辅助规则策略开发的专用迭代工程系统，包含中英文摘要、六任务 28 候选与六次封存结果、162 样本窄基线、中文独立第三方复现协议、经逐页审计的 A4 Word 主稿、7 张表、4 幅正文中文图、完整 V1 快照边界和投稿前信息清单。
- `docs/PRODUCT_BOUNDARY.md` - 产品保留面、排除面、Web 可信管理员威胁模型和防回潮规则。
- `docs/architecture/CURRENT_ARCHITECTURE.md` - 当前架构、panel/single/fixed-rebalance 唯一执行合同、
  `backtest.orchestration.mode_runners` 的四种模式 owner、
  panel 线程配置单次解析、单一内存估算输入、共享上下文校验与净值合并直接调用边界、
  WP-45/46 clean-worktree P1/P4 canonical financial digest correctness evidence、
  Web 策略库精简收口验证、
  `data.panel_contract.PanelContract` 的 panel 请求/键/OHLCV/manifest 合同、稳定 panel identity、
  `backtest.reporting.diagnostic_projection` 的诊断投影 owner、`backtest.evaluation.assess_broker_projection`
  的 broker 成交投影 owner、immutable snapshot/current、分层 hash 校验、
  `web.library_metadata_contract` 与 `web.library_queue_runtime` 的 Web metadata/runtime owner、
  已归档论文 workflow 的结果和发布边界（当前源码不再提供论文实验重放 runner）、
  OHLCV 审计策略、Web 可配置线程、
  同机 SQLite 协调边界、历史 generation 读取、诊断 runner 注入、净值统一入口及风险执行与日终会计边界。
- `docs/architecture/V1_UNIFIED_LLM_NATIVE_BACKTEST_REWRITE_PLAN_2026-09-05.md` - 统一 LLM-native 回测运行时的破坏性重构与收口记录：
  不保留 runtime compatibility/fallback，完整保持现有 LLM capability，以 immutable snapshot、typed StrategyPlan、compiled
  kernel、canonical execution state machine 和主进程 Supervisor 实现，并绑定 exact digest、性能不回退、精简验收和最终全量门禁；
  当前状态为 `DONE`。
- `docs/architecture/V1_MARK_TO_MARKET_EXECUTION_REFACTOR_PLAN_2026-09-01.md` - 当前活动总计划：
  P0-P5 依次覆盖窗口末语义、成本与账本、风险执行、PIT 数据、性能和结构；每阶段先快速重构再精简验收，最后执行全量门禁；包含进度记录区。
- `docs/architecture/MAINTAINABILITY_DEBT_REGISTER.md` - V1 体积/复杂度硬限与总量告警、覆盖率门槛、历史物理行数基线、已关闭 WP-44、
  WP-45 broker/allocator 阶段性进展及 P1/P4 canonical digest correctness、WP-46 panel/diagnostic/orchestration owner 收口、WP-47～WP-48
  后续治理路线和外部进程/容器隔离等剩余风险。
- `docs/architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md` - V1 清债最终分类和可恢复证据协议。

## 运行与验证

```powershell
python main.py
python -m web
python tools/verify_changed.py
python tools/verify_changed.py --execute
python tools/perf_smoke.py --quick
```

`.github/workflows/full-ci.yml` 在 push/PR 中只运行产品 `required` gate（全量产品测试、覆盖率、类型和
前端构建）；lint、格式和发布审计通过完整门禁运行一次。会话阶段已合并到现有服务模块，
统计自动生成与维护性告警规则见 `docs/handbook.md`。性能/hotpath 与外部验证合同由
`.github/workflows/additional-quality-gates.yml` 的定时/手工 `additional` gate 承担；发布候选的
`full --gate-set all` / TopN 证据仍按 `docs/handbook.md` 执行。

curve/assess 运行从本地 `stock_basic.csv` 和 `trade_calendar.csv` 读取股票池与执行日历，默认位置是
`panel.path` 所在目录（单文件取父目录，分区目录取目录自身）。`LOCAL_DATA_DIR` / `SAMPLE_DATA_DIR` 可覆盖整个本地数据目录，
`STOCK_BASIC_PATH` / `TRADE_CALENDAR_PATH` 可分别覆盖 sidecar。指数行情在没有本地测试 fixture 时由
AkShare 在线读取（包括板块指数），因此 token-free 不等于完全断网。TuShare token 只在维护环境运行
`python tools/build_panel_parquet.py` 或管理后台更新 Panel 时需要。
在线更新的逐日落盘、失败续传、元数据准备和分批历史合并见
[`full/data_onboarding.md`](full/data_onboarding.md)；控制台行数进度和发布校验合同见
[`validation/pydantic.md`](validation/pydantic.md)。

执行时点默认是收盘后信号、次日开盘买入；科创板/创业板股票池可显式开启盘后固定价格卖出假设，
具体约束和回测局限见 `docs/handbook.md`。

`fixed_rebalance` 会在每日开盘阶段冻结目标数量，再按执行阶段处理订单：
`open -> close` 时开盘卖出所得可用于收盘买入，反向的 `close -> open` 不会
提前使用收盘卖出资金。成交价只允许 `open` 或 `close`，避免用 `high/low`
或同日收盘结果反推同日订单数量。

`target_weight` 是不同于 `fixed_rebalance` 的策略驱动动态路径：策略在收盘后用实际账户生成绝对目标，
引擎在下一官方交易日开盘按 T+1 执行。标准 V1 session/CLI 只支持 `portfolio.engine=target_weight` 下的
`run_mode=curve/assess`，不使用 TopN/槽位信号元数据；目标、意图、实际成交和实际持仓分别发布，`assess`
从实际 fills 和窗口末实际标记构建交易段摘要。checked-in Web reference 仍仅 `curve`。作者入口、完整限制和
可执行 reference 见 `strategies/templates/CONTRACT.md` 与 `docs/architecture/DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md`。

共享 V1 输出根在一次会话的清理、回测、诊断和 generation 发布期间由进程锁
串行保护；等待超时可通过 `BACKTEST_OUTPUT_LOCK_TIMEOUT_SEC` 调整。

日常可变 panel 与正式冻结输入分开管理。先用 `tools/manage_panel_snapshots.py freeze` 生成
`versions/<dataset_id>` 和原子 `current.json`，再在 benchmark 明确执行 `freeze-inputs` 更新新 spec；
`verify-inputs` 会对冻结文件做完整 SHA-256 并 fail closed。当前命令失败表示旧冻结输入不可用，不能
直接改旧 spec hash 来修绿；schema-v2/flat 旧 manifest 也不能直接 freeze，必须先用当前 builder 重建。
需要恢复原 panel 或开启新的显式 evidence series。

涉及热路径、行情切片、缓存、状态机、净值、批量调度或 panel 路径时，本地规划器会追加 quick 诊断；正式
性能证据仍按 handbook 的 canonical 协议执行：

```powershell
python tools/hotpath_smoke.py --quick
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

固定回归组、完整门禁和各类专项验证以 `docs/handbook.md` 的“验证”章节为准，不在索引中
复制维护。

## 分类索引

### 架构与模块
- `docs/architecture/README.md` - 当前架构、待实施能力与正式验收计划、维护性债务和长期约束。
- **`docs/architecture/MODULE_OWNERSHIP.md`** - 模块所有权表：模块 → 所有者 → API → 消费者
- `docs/architecture/CURRENT_ARCHITECTURE.md` - 当前架构、唯一执行合同、模式 owner
- `docs/architecture/DIAGRAMS.md` - 项目分层架构图与核心函数调用关系图
- `docs/architecture/MAINTAINABILITY_DEBT_REGISTER.md` - V1 体积/复杂度硬限与总量告警、覆盖率门槛、WP 治理路线

### 验证与测试
- `docs/validation/README.md` - 数据、策略和长窗口验证协议。
- **`docs/guides/VERIFICATION_GUIDE.md`** - 验证指南：决策树、门禁类型、验证级别
- **`docs/TESTING.md`** - 测试指南：测试组织、编写测试、覆盖率要求
- `docs/validation/pydantic.md` - Pydantic 抽样边界，非抽样验证合同
- `docs/validation/external_validation.md` - 外部行情、全引擎配对、券商对账协议
- `docs/validation/long_window.md` - 长窗口 profile、budget、nightly 验证

### 策略开发
- `docs/FACTOR_RESEARCH_QUICKSTART.md` - 八个因子模板、配置绑定、CLI 评价与报告命令；分层、暴露、衰减统计和静态股票池边界。
- `factor_runtime/README.md` - 因子计算与评价合同、分组加权中性化、分层/衰减分析、完整产物读取、只读资源接口和比较诊断。
- `factor_runtime/visualization.py` - 因子图表的无界面 PNG/HTML 导出；渲染不创建桌面窗口，退出时恢复调用方样式。
- **`strategies/templates/README.md`** - 唯一策略作者入口：默认工作流、合同、能力目录和按需参考
- `strategies/templates/CONTRACT.md` - 唯一作者接口、元数据、数据所有权和金融不变量
- `strategies/templates/CAPABILITIES.md` - 从注册表生成的完整能力索引，链接按需详情
- `strategies/templates/capability_showcase.py` - 覆盖标准 V1 多项能力的 `REFERENCE_ONLY` 代码参考
- `strategies/templates/reference/` - 按需作者详情：数据、横截面、择时风控、权重、参数、反馈与验证

### Web 与前端
- 站点统一使用 Vue 3 前端；旧三套视觉设计原型及选择页已退役，静态目录清理与公网 404 核对见 `web/frontend/README.md`，持仓规则教学页继续保留。
- `web/frontend/README.md` - 策略生产默认新建、有效回测默认 20 次且上限 40 次、访问与管理令牌分离、运行模式与组合方式的高级设置、集中表单、真实模型名称与 GPT-5.6-Sol 默认值、Astra 禁选、折叠固定条件、结果/日志/运行配置页签及复用条件新建；停用策略代码查看和下载；前端构建、失败保留当前版本、原子入口切换、旧哈希资源保留及 Nginx 缺失资源回源；发布回归纳入 `test:unit`。
  模型选择版发布证据位于 `output/tools/strategy_models_release_20261015/`。依赖修复、前端发布检查和公网资源核对见该文档与 `docs/validation/pydantic.md`；集中设置版证据归档于 `output/tools/strategy_settings_release_20261015/`，此前版本的发布记录保留于 `output/tools/strategy_workbench_release_20261014/`。
  “页面阅读与视觉验证”章节说明策略与因子目录、详情和对比的密度、信息顺序、状态文案、真实面包屑与八页面视觉验收范围。
  2026-10-16 逐页复核、320–1440px 亮暗主题、详情页签与弹窗证据见 `output/tools/page_visual_20261016/`；手机净值工具折叠、图表刻度、因子对比字段标签与暗色账本边界见该章节及 `docs/validation/pydantic.md`。
  统一视觉与手机目录调整采用正文 13px／条目标题 14px／辅助信息 12px、无面板阴影、数字对齐，以及策略与因子逐条展开次要指标；本轮定向证据位于 `output/tools/visual_mobile_20261015/`，字号复核位于 `output/tools/font_scale_20261015/`。
  “策略生产面板”章节说明 `/strategy-production` 入口与旧 `/codex` 链接兼容、仅有“独立槽位”“固定权重再平衡”“动态目标权重”三种中文组合选择、统一命名的 SVG 教学演示与直达入口、策略服务状态与登录，以及生产记录删除、缓存导出进度、可展开任务详情、全局任务中心及同标签页刷新恢复的使用与验证。
  教学演示使用桌面左动画、右说明两栏与随视口适配的一屏画布，手机端可切换动画和文字说明；相对交易日 `T`、`T+1` 等日期、明确的候选评分标签及同步买卖、跌停受阻与跨日事件说明保留。
  两栏演示的源码快照、逐步语义对照、视口测量、截图、发布备份和公网资源校验归档于 `output/tools/portfolio_demo_layout_release_20261015/`。
  独立槽位示例按两组逐日建仓，每组取当日 Top4 候选的前两只：`T` 收盘计划在 `T+1` 开盘买入第一组，`T+1` 收盘的新计划在 `T+2` 开盘买入第二组。
  候选区并排保留前一交易日与当日列表、买入槽位及信号到执行的时点；开盘不提前显示当日收盘信号。卖出信号独立展示待执行、跌停受阻、成交和跨日历史记录。
  两日信号与卖出列表的逐步语义、紧凑一屏布局、发布及公网校验证据归档于 `output/tools/portfolio_signal_lists_release_20261015/`。
  动画视觉优化采用固定槽位、金额色条、资金流向与可跳转章节，长说明按需展开；使用说明见上述前端文档，
  金融事实对照与浏览器检查保存到 `output/tools/portfolio_visual_20261015/`，验收约束见 [Pydantic 验证](validation/pydantic.md)。
  信号到持仓通过股票名称移动、金额转移与成交反馈连续展示；计划和受阻动作不会改变实际资金，逐帧浏览器证据保存到 `output/tools/portfolio_trade_flow_20261015/`。
  买卖连线增加方向箭头，并在暂停和本步成交后保留；计划使用虚线，受阻显示停止叉号，方向与发布验证归档于 `output/tools/portfolio_connectors_20261015/`。
  “管理后台”章节说明 `/admin` 状态概览、维护卡、折叠上传与控制台、移动端逐条管理操作、弹窗键盘操作及视觉验收边界。
- `web/README.md` - Web 策略库、服务器策略管理、数据更新、GitHub 快进更新与 systemd 自动重启运维。
- **`web/frontend/ARCHITECTURE.md`** - 当前前端入口与职责：研究工作区 shell、History API 路由、Vue 响应式 store、fetch API 和修改落点。
- **`web/SECURITY.md`** - Web 安全模型：部署模式、认证、CORS、安全头
- `web/docs/README.md` - Web 子系统规则和发布证据索引。

### 配置与数据
- **`docs/configuration/README.md`** - 配置参考：环境变量、INI 部分、优先级
- `docs/strategy_field_dictionary.md` - V1 日线策略字段、单位、加载声明
- `tools/manage_panel_snapshots.py` - Panel snapshot 的 `freeze`、`inspect`、`activate`
- `tools/data_quality_audit.py --target pit-dataset` - Bitemporal PIT 数据质量专项审计

### 工具与维护
- `tools/INDEX.md` - Python 工具入口与内部模块的分类索引；详细命令见 `tools/README.md`。
- `tools/generate_dependency_diagram.py` - 从本地 AST/import graph 生成 JSON、Mermaid 和可选 DOT 依赖图。
- `tools/export_full_repo.py` - 只从 Git 已跟踪文件导出 V1 完整功能公共候选，不改写内部历史。
- `tools/audit_full_public_surface.py` / `tools/smoke_full_public_repo.py` - 完整公共候选的卫生审计和离线/Web smoke。

### Agent 工作流
- `docs/agent/README.md` - Codex 单策略高速迭代入口，以及显式正式验证和兼容边界索引；目录内已实施 proposal 仅作历史记录，并显式指向当前合同。

### 完整发布
- `docs/full/README.md` - 完整工作区交付说明；正式候选步骤由 `docs/full/release_candidate.md` 定义，公共源码发布合同见 `docs/full/public_release.md`。

### 论文投稿
- `docs/paper_submission/README.md` - SoftwareX 历史投稿包、证据摘要和 release 记录
- `docs/paper_submission/archive/` - 已归档的旧版投稿计划
- `docs/chinese_journal_submission/README.md` - 中文期刊备选投稿包

## 历史与独立项目

- `docs/archive/README.md` - 已删除历史文档的 Git 取回方法和替代入口。
- `D:\项目\engine_v2\README.md` - 位于主项目上级目录的独立 V2 项目；其测试和发布在 sibling 项目内维护。
- `D:\项目\engine_v3\README.md` - 位于主项目上级目录的独立 V3 项目；其测试和发布在 sibling 项目内维护。

策略报告导出：报告基本信息、样本设计、绩效摘要及数据追溯由 `web/library_reports.py` 生成；区间口径见 [验证协议](validation/pydantic.md)。

- 统一横截面声明、样本准备、OLS/WLS 见 `strategies/templates/reference/cross_section.md`，单股投影见反馈参考；
  实现由 `strategies/cross_section_contract.py`、`strategies/cross_section_policy.py`、
  `strategies/cross_section_ops.py` 和现有 FeatureGraph 执行器共同承担。
- 横截面本地收口证据、最终源码重放入口及仍待资源/既有复杂度门禁的状态见
  [验证协议](validation/pydantic.md)末尾的 2026-10-28 记录。

- [主线与服务器研究工作台整合](architecture/SERVER_MAIN_INTEGRATION_2026-11-09.md)：部署模式、功能保留范围与集成验证。
- [变更记录](../CHANGELOG.md)：服务器研究工作台、会话恢复和行情更新的用户可见变化。
