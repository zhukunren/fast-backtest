# Docs Index

Status: active
Last verified: 2026-10-13

本页是主项目文档的唯一总入口。子系统细节由各自索引维护；已完成计划、旧审计和评分
快照不留在活动文档树中，需要时从 Git 历史取回。

当前公共发行面只有完整 V1 工作区；独立 alpha 公共包已退役。每个 Web catalog 目录独立拥有
`config.ini`、`strategy.py` 和与源码哈希绑定的 LLM 描述；同名策略文件只可作为对照，不能自动同步、
互相导入或抽取跨策略公共公式。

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
- `docs/agent/CODEX_PLUGIN.md` - JSHS companion plugin 的安装形态、完整 checkout 依赖和公开发布边界。
- `OPEN_SOURCE_RELEASE.md` - 开源边界、完整公共源码导出、数据授权和发布前检查。
- `docs/full/public_release.md` - V1 完整功能公共发行版的范围、安装、数据、Web 安全和导出候选 CI 验证。
- 公开候选的包声明须全部落盘，包含共享量化/因子运行包和通用模板；生成的私有因子继续排除。
- 验证提速的相似度阈值等价、清单单次扫描、Git 原始内容批量读取及无本地数据的因果性夹具，
  见 `docs/validation/pydantic.md`；完整 required CI 和覆盖率门槛继续执行。
- `docs/full/public_readme_zh.md` - 公共仓库根目录 `README_CN.md` 的中文安装、运行和边界说明。
- `docs/handbook.md` - V1 运行合同：信号时点 TopN、统一成交约束、按日 PIT/ST 资格列，以及配置、缓存、Web 有限任务队列、Ruff / Prettier 风格规则、格式修复命令和验证。
- `docs/parallelization.md` - 多核并行化指南：股票特征分区、稳定 rolling、日期分组、按需特征、Pandas 并发隔离、缓存阶段边界和实际 owner 性能验收。
- 共享计划的 stock/date 分阶段调度、日期块打包与广播索引复用、补偿 rolling 的状态边界、实际 worker
  计数及兼容 NumPy/Numba 后端见 `docs/parallelization.md`；exact 专项覆盖见 `docs/validation/pydantic.md`。
- 原生依赖已升级为 Numba 0.68.0 / llvmlite 0.50.0；CI 保留支持 Python 3.11 的 NumPy 2.4.6，
  Python 3.12 的 NumPy 2.5.3 验证边界见 `docs/validation/pydantic.md`，安装命令见根目录 `README.md`。
- Web 策略批量回测使用有限任务队列和受内存预算限制的独立 worker 进程；同一请求内复用 RuntimeHost，
  保留两段导出。配置项与取消/租约边界见 `web/README.md`，owner 分工见 `docs/architecture/CURRENT_ARCHITECTURE.md`。
- 两段导出间的同结果纯产物投影复用与释放边界见 `docs/architecture/CURRENT_ARCHITECTURE.md`；
  请求/参数隔离和完整输出链计时的验证口径见 `docs/validation/pydantic.md`。策略公式保持各自所有权。
- 通用 JSON 整块投影的 dtype/行行为兼容、generation 校验对象生命周期及股票/指数共同冻结的配对
  验证边界见 `docs/validation/pydantic.md`；阶段回放不能替代全回测性能验收。
- Codex 隔离改造第七轮本地 full/all **33 步骤通过**（3981 个 Python 测试、281 个前端测试、全部 coverage/type/默认性能基线）；资源与平台 skip、当前源码模型及正式上线专项仍待验。页面闭环、依赖修复、同策略版本与真实 Docker 证据见执行计划第 15 节及 `docs/validation/pydantic.md`。
- 进程 version 1 类型合同、公共租约 binding 和配对阶段性能的 BLOCK/DEFER/ACCEPT 决策规则见
  `docs/architecture/CURRENT_ARCHITECTURE.md`；协议与证据验证入口见 `docs/validation/pydantic.md`。
- 真实 Web 配对的指数冻结、网络回退拒绝、共同金融 oracle、计时/峰值结束握手与逐样本留存，见
  `docs/validation/pydantic.md` 的 Web 配对采集合同及 `tests/test_rewrite_acceptance_capture.py`。
- Windows 个人策略并发首次保存的目录身份核对与部署目录/链接越界拒绝，见同一 validation 合同
  和 `web/tests/test_strategy_artifact_store.py`。
- 节点缓存的 128-entry / 64 MiB 双重边界、缓存数组所有权复用和输出边界下的保守融合见
  `docs/architecture/CURRENT_ARCHITECTURE.md`“会话状态”；专项验证与诊断/正式性能证据的区分见
  `docs/validation/pydantic.md`。
- 宿主计划解析、隔离会话缓存、串行查询/关闭及资源清理与计费边界见
  `docs/architecture/CURRENT_ARCHITECTURE.md`“会话状态”；计划和并发回归在 `tests/test_runtime_plan_resolution.py`，
  资源清理回归在 `tests/test_runtime_reset.py`。
- 初始化阶段之间的取消、资源拒绝后保留既有计划，以及故障收尾保留原异常并继续后续清理，见
  `tests/test_runtime_host.py`；进程状态逐项重置和清理日志失效回归见 `tests/test_runtime_reset.py`。
- 回测框架统一交易日历合同见 `backtest/trade_calendar.py` 与架构文档；输入容器一致性、异常日期
  拒绝、执行顺序及窗口边界分别由 `tests/test_backtest_trade_calendar.py`、`tests/test_execution_state_machine.py`
  和固定调仓/账本专项验证，详细协议见 `docs/validation/pydantic.md`。
- 回测取消的阶段检查、六引擎中断后账户隔离、结果提交截止点和 cancelled 终态见
  `tests/test_backtest_cancellation.py` 与 `docs/validation/pydantic.md`；调用与 CLI 语义见 `README.md`。
- 会话身份、加载、终态与通知合同见同一架构文档的主调用链说明；bootstrap 包装器、日志退出和
  离线 CLI 与次生报告错误的验证入口见 `docs/validation/pydantic.md` 及对应会话专项。
- Windows MiniRacer 中文路径修复、0.14.1 依赖约束及真实原生子进程回归见 `README.md` 安装说明、
  `tests/test_miniracer_windows_path.py` 和 `docs/validation/pydantic.md`。
- `strategies/templates/native_feature_graph_template.py` - 可运行的 native FeatureGraph 参考模板：股票内节点、barrier、输出契约和 signal 消费边界。
- `docs/architecture/SINGLE_BACKTEST_PARALLEL_DAG_REFACTOR_PLAN_2026-09-05.md` - 已完成的单次回测多核加速记录（`DONE`）：节点级 Feature DAG、并行 wave、交易状态串行和既有验收证据。
- `docs/architecture/V1_RESIDENT_RUNTIME_LUNA_EXECUTION_PLAN_2026-09-09.md` - 常驻增量运行时的 GPT 5.6 Luna 执行入口（L21 本地 full/all gate 已完成；Web27 `_004` 仅部分完成，正式 exact/performance 仍为 `DEFERRED_RESOURCE`/`NOT_MEASURED`）：文件级任务、启动指令与交接表；27 个 Web 策略结果 exact、逐项真实性能不下降，最后集中全量验收；取代旧 R0/R3 倍数收益闸门，不代表外部正式验收已完成。
- [动态目标仓位重构计划](architecture/DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md) - `IMPLEMENTING / CLI CURVE + ASSESS, WEB CURVE`：已实施绝对权重、无槽位编译、逐日 runner、共享 broker 的 T+1/买入预算与实际账本 `assess`；执行日 PIT 资格变化、受阻卖出恢复、方向性涨跌停和现金缩量均有账本回归。标准 CLI 支持 `curve/assess`，checked-in Web reference 仍仅 `curve`，风险覆盖和其他未适配组合能力仍明确拒绝。

### 开发指南

Web 阅读体验与故障提示分层见 `web/README.md`：固定页签、手机双行导航、按需展开、子锚点兼容及技术详情入口。

- `web/README.md` - 正式索引浏览策略仓库：精简首页、按需筛选与默认展示的研究聚焦、可移除条件标签、分层指标说明、原位预览、净值框选与历史情景、双版本回测比较、个股 K 线成交穿透、筛选分页、六页签详情、双栏规则、成交／订单账本、任务回测及维护台。
- **`docs/guides/VERIFICATION_GUIDE.md`** - 验证指南：决策树、门禁类型、验证级别
- **`docs/TESTING.md`** - 测试指南：测试组织、编写测试、覆盖率要求
- **`docs/strategy_development/README.md`** - 策略开发指南：Profile 选择、工作流程、示例
- **`docs/configuration/README.md`** - 配置参考：环境变量、INI 部分、优先级

### 架构与验证
- [V1 主执行链重构计划](architecture/V1_EXECUTION_CORE_REFACTOR_PLAN_2026-10-20.md) - `IMPLEMENTING / E08`：E00–E07 已完成，生产消费者使用唯一会话请求和显式准备/执行/投影边界，旧混合入口与整批缓存已移除；当前正在执行 E08 全量集成验收，结果以执行记录中的当前源码证据为准。
- E08 的依赖安全更新、单股滚动结果对齐及动态能力清单验证见 `docs/validation/pydantic.md`；全市场配对保留原资源准入条件。
- [Codex Web 策略生产隔离与源码保密执行计划](architecture/CODEX_WEB_STRATEGY_ISOLATION_EXECUTION_PLAN_2026-10-12.md) - `IMPLEMENTING / M1_BASIC_CLOSED_LOOP_PASS`：保留 Python SDK，含 40 个任务、依赖、26 条验收及文件落点。P6 五项真实统一复验已同源码通过；第 14 节保留历史失败和剩余验收。P7 的团队内部本机部署与个人 Plus/Pro 认证边界、金融 golden 修复、对抗提示资源待验、完整门禁发现的依赖环及修复见第 15 节；未开放普通用户。
- `docs/agent/CODEX_ONLY_WORKFLOW.md` - Codex 单策略生产、参数圆整、promotion、campaign 和 sealed holdout 的当前工作流。
- Web 提示、公开作者合同与本地策略技能的择时选择原则见 `docs/handbook.md`“Codex 策略生产”：按假设选择，
  平等参考无额外择时/指数/宽度/波动/成交活跃度，区分模式支持和实际数据；固定条件、同策略迭代和达标即停不变。
  对应公开合同与生成提示回归见 `docs/validation/pydantic.md`。
- 迭代诊断的四类观察、指标别名、缺失值和成本/持有跨度口径见 `docs/handbook.md`“Codex 策略生产”及
  `docs/validation/pydantic.md`；Web 普通生成、原生研究和本地技能共用“先诊断再修改”的原则。
- `web/README.md#codex-策略生产面板` - Python SDK 本机登录、六种组合动画（含 TopN 入槽、买卖日期与槽位资产面积）与三种模式、固定条件回测、个人策略保存/重跑、补充要求与继续研究；普通用户发布和认证限制见执行计划，验证边界见 `docs/validation/pydantic.md`。
- `docs/CHANGE_RECIPES.md` - 按变更面选择本地最小验证和 CI/full gate 的路由表；机器规则见 `config/change-impact.json`。
- **`docs/architecture/MODULE_OWNERSHIP.md`** - 主体与日线/Web/因子的实际入口、公共合同、因子作者服务注入、六种引擎差异和导入边界
- `config/module_inventory.json` - 机器可读的模块状态、owner、消费者、测试入口、公共路径和质量来源清单。
- `tools/audit_module_inventory.py` - 校验职责、路径和覆盖率来源，自动生成策略/工具/测试与公共入口数量；可用 `--json-out` 保存当前报告。
- `tools/audit_web_strategy_drift.py` - 统计 27 个信号型 Web 策略与独立参考实现的 hash、逻辑相似度和漂移状态；结果是 owner 审计，不是自动同步或公式抽取的授权。
- `tools/audit_dependency_graph.py` - 检查活动产品源码的本地 import graph，禁止新增依赖环。
- `docs/validation/pydantic.md` - 数据与生产证据合同，含 Numba 不可用时 rolling 的 Pandas exact、Web 配对源码隔离、Codex 摘要校验及 Windows 大批量 staged Ruff 路径分批检查。
- `tools/test_run_metrics.py` - 从 JUnit XML 生成测试耗时、失败定位、慢测试和多次运行波动率指标。
- `tools/public_surface_metrics.py` - 静态统计公共 CLI、Web route 声明、facade 和 compatibility surface；数量由 inventory 审计报告生成，显式路径与职责仍校验。
- `config/web_strategy_drift_baseline.json` - Web 策略 drift 的受审计基线；只有确认 owner/迁移变化后才能更新。
- `config/web_strategy_drift_dispositions.json` - 6 个 Web logic drift owner 的人工处置记录；门禁要求每个漂移项都有明确保留或退役决定，不引入跨策略共享实现。
- `docs/STORAGE_GOVERNANCE.md` - 存储治理指南：output/paper_archive 论文证据归档、.tmp/jshs 工作树清理、自动 GC 范围和定期维护流程。
- `tools/output_gc.py` - 查看仓库外 cache/temp 共享路径并清理过期工作区和运维日志；所有变更默认 dry-run，研究证据目录不处理。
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
  `web.library_metadata_contract` 与 `web.library_runtime_batch` 的 Web metadata/runtime owner、
  已归档论文 workflow 的结果和发布边界（当前源码不再提供论文实验重放 runner）、
  OHLCV 审计策略、Web 可配置线程、
  同机 SQLite 协调边界与 Web catalog 目录级源码所有权合同。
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
可执行 reference 见 `strategies/API.md` 与 `docs/architecture/DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md`。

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
- **`docs/strategy_development/README.md`** - 策略开发指南：Profile 选择、工作流程、示例
- `strategies/API.md` - 策略作者唯一公共 API、能力清单、参数圆整规则
- `strategies/templates/README.md` - 模板角色、阅读顺序和完整 showcase 入口
- `strategies/templates/FRAMEWORK_CAPABILITIES.md` - agent-facing 完整能力、feature_scope、并行和 runtime 边界
- `strategies/templates/capability_showcase.py` - 覆盖标准 V1 多项能力的 `REFERENCE_ONLY` 代码参考
- `strategies/authoring/recipes/` - 作者指南：常见失败、数据字段、能力选择

### Web 与前端
- `web/README.md` - Web 策略库、服务器策略管理、数据更新和 GitHub 更新运维。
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
- `tools/audit_mark_to_market_paths.py` - P5 活动执行路径检查，确认旧窗口强平/`tradable_only` 分支未回流。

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
