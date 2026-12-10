# Docs Index

Status: active
Last verified: 2026-11-14

项目已移除 MySQL 驱动、连接配置和写库工具。数据维护统一使用在线日行情采集器，单股与批量读取
本地 CSV/Parquet；附加字段迁移到 `panel.daily_fields` / `PRICE_PANEL_DAILY_FIELDS`。
使用方式见[配置说明](configuration/README.md)与[数据接入说明](full/data_onboarding.md)。
行情复权开关、因子校验及适用引擎见[复权行情配置](configuration/README.md#复权行情)。
独立槽位全空仓后重新均分现金的开关、触发时点与审计字段见[槽位资金均分](configuration/README.md#全空仓后的槽位资金均分)。
执行日参考价、真实价格限制与独立研究缓冲见[项目手册](handbook.md)，回归入口见[执行报价验证](validation/pydantic.md#执行报价参考价与研究缓冲2026-11-16)。
固定调仓的资金不足处理与部分成交开关见[固定配置回测](../README.md#固定配置回测)。
评估胜率、控仓权重和候补成交的分母见[交易评估统计口径](handbook.md#交易评估统计口径)与[评估统计回归](validation/pydantic.md#交易评估统计回归)。
对照实验产物的根策略库与 Web 入库范围、来源及复核合同见[策略入库验证](validation/pydantic.md#对照实验策略入库2026-11-16)。
该开关的资金守恒合同与本机 A/B 性能测量摘要见[槽位重分配验证](validation/pydantic.md#全空仓后的槽位现金重分配2026-11-13)。

本页是主项目文档的唯一总入口。子系统细节由各自索引维护，当前实现以源码和对应合同为准。
不在索引重复测试数量、覆盖率、依赖版本和运行合同。

## 从这里开始

- [项目首页](../README.md#快速开始)提供离线试跑、真实行情回测和 Web 启动命令。[快速开始指南](QUICKSTART.md)说明本地行情准备与配置。
- [项目手册](handbook.md)（`docs/handbook.md`）：日常操作、交易语义、配置、验证与长任务进度。
- [故障排查](TROUBLESHOOTING.md)：常见错误与诊断入口。
- [贡献指南](CONTRIBUTING.md)：开发流程和提交要求。

在项目根目录启动 CLI 或 Web：

```powershell
python main.py
python -m web
```

## 权威文档与维护入口

- [产品边界](PRODUCT_BOUNDARY.md)（`docs/PRODUCT_BOUNDARY.md`）：保留能力、排除能力与执行信任边界。
- [当前架构](architecture/CURRENT_ARCHITECTURE.md)（`docs/architecture/CURRENT_ARCHITECTURE.md`）：会话、准备、执行、发布、冻结引擎目录与执行值传递、按模式声明的操作能力、隔离角色计划、新预设完整会话验收、Web 输入协议及数据所有权。
- [六引擎装配扩展收尾记录](validation/ENGINE_COMPOSITION_CLOSEOUT_2026-11-17.md)：前端能力协议、提交后概览/结果卡/规则演示同步、测试合同修正、完整验收结果及 Windows 符号链接九项、四文件和完整作者门禁本地复验。
- 从 `docs/architecture/DIAGRAMS.md` 追踪 CLI 配置加载、会话和回测执行。自动生成的包级图以虚线标示纯类型引用。 [架构图与调用图](architecture/DIAGRAMS.md) · [生成的依赖图](architecture/generated_dependency_graph.mmd)
- [模块所有权](architecture/MODULE_OWNERSHIP.md)说明现金成交、净值、共享风控账本、Codex 回测服务和任务租约。Web 策略目录查询、结果读取和报告位于 [web/domains/library](../web/domains/library/)。机器清单见 `config/module_inventory.json`。
- [变更验证路由](CHANGE_RECIPES.md)（`docs/CHANGE_RECIPES.md`）：以 `config/change-impact.json` 和规划器输出为准；覆盖槽位报价、任务归属与行情采集的具名专项，以及执行与批量热路径和公共作者性能诊断。
- [工具说明](../tools/README.md)（`tools/README.md`）与[工具索引](../tools/INDEX.md)：常用 CLI、真实内部调用与研究复算入口；一次性及无消费者工具按 Git 历史取回。
- 发布策略迁移先核对候选目录、源码指纹和回退材料，再验证本地切换后的执行准入与历史版本。 [迁移预备](../tools/README.md#发布策略迁移预备) · [切换验证](validation/pydantic.md#本地发布配置切换)
- [架构目录](architecture/README.md)：当前事实、实施中的计划、未完成验收与长期证据合同。
- [维护性债务登记](architecture/MAINTAINABILITY_DEBT_REGISTER.md)：现行红线、告警和重开规则。
- [清债证据合同](architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md)
  （`docs/architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md`）：持久证据标签与恢复协议。

## 当前维护与待验收事项

- [本地策略发布到服务器](../tools/README.md#本地策略发布到服务器)：离线打包校验、管理员上传、可选回测及按任务编号查询。

- [Panel 重建与更新](../tools/README.md#panel-重建与更新)：按日采集原始字段，保留断点及低内存分片合并。
  全量追加较大的有界分桶段，增量单遍读取旧历史并有序归并；共享写缓冲默认 64 MiB。
  原始 OHLC 高低价关系异常告警保留，字段、主键及必需数值检查继续执行。
  Web 维护台分页显示异常总数与原始价格明细，最近一次采集记录在任务结束后保留，CLI 采集同样支持。
  用户自行清空旧数据后全量重建，交付阶段不执行真实行情验证或迁移比对；项目已移除 MySQL 依赖，单股与批量回测共用本地行情读取。
- [V1 主执行链重构](architecture/V1_EXECUTION_CORE_REFACTOR_PLAN_2026-10-20.md)：E00–E07 已完成，E08 完整验收按用户要求暂停，代码与证据已保存。
- [Codex Web 策略隔离](architecture/CODEX_WEB_STRATEGY_ISOLATION_EXECUTION_PLAN_2026-10-12.md)：当前源码的真实模型、容器与金融比较专项已通过，完整门禁暂停；平台、认证与普通用户上线仍单列待验。
- SDK 桥、固定请求及横截面校验的职责见[当前架构](architecture/CURRENT_ARCHITECTURE.md)，
  回归覆盖见[架构收口验证](validation/pydantic.md#架构收口验证)。
- 动态目标仓位的 CLI `curve/assess` 支持实际账户净值和回撤上限，Web 策略库按 `curve` 展示。
  配置与成交时点见[目标权重风控合同](../strategies/templates/reference/target_weight.md#实际账户-navdd-风控)，
  执行约束与回归覆盖见[验证边界](validation/pydantic.md#动态目标仓位计划的验证边界)，
  各阶段验收范围见[实施记录](architecture/DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md)。
- [常驻运行时执行与验收记录](architecture/V1_RESIDENT_RUNTIME_LUNA_EXECUTION_PLAN_2026-09-09.md)：按用户改定的最终累计收益率范围，冻结 Web29 为 29/29 PASS；停止的性能验收与历史资源证据保留。

这些计划保留各自未完成事项；已关闭计划按[历史取回说明](archive/README.md)查询。

## 策略与因子研究

- [Strategy Lab 批量研究子项目](../projects/strategy_lab/README.md)：仓库内复用的生成、校验、
  中性起点、完整能力简报、执行覆盖、常驻批测、特征组复用与恢复；[批量作者合同](../projects/strategy_lab/AUTHORING.md)
  和 [Codex 任务提示](../projects/strategy_lab/docs/codex_task_template.md) 是批量任务入口，
  包含[多阶段策略的设计与代表候选验证](../projects/strategy_lab/docs/codex_task_template.md#多阶段策略任务)。
  [批量账户有效性与回执](../projects/strategy_lab/docs/candidate_execution.md)
  说明交易日前缀检查、任务范围校验、排名与筛选准入，以及可调整的续跑资源。
  [研究数据目录隔离](../projects/strategy_lab/docs/validation.md#研究数据目录隔离)覆盖同进程多配置与二级缓存。
  [前缀索引和阶段计时](../projects/strategy_lab/docs/native_cache.md#前缀因果性检查)
  记录只读索引复用、预算及同候选性能对照，另见[批次计时和行情复用](../projects/strategy_lab/docs/native_cache.md#批次计时和行情复用)。
  审查修复后的绑定协议包括实际策略 preflight、本地参考输入冻结、worker 版本核对及 schema 2 候选摘要。
  [结构策略生成](../projects/strategy_lab/docs/composition.md) 支持按去重逻辑结构计数的类型化表达式组合、
  同源节点复用、单候选 replay，以及结构/信号/净值/成交输出分别统计。
  参考语法的百万结构生成及逐条身份复核记录见 [子项目验证](../projects/strategy_lab/docs/validation.md)。
  其中记录了用户固定 2024-01-01 至 2026-11-01、科创板/创业板、3×3 槽位的 1000 条真实行情实机回测：
  925 条金融结果、75 条无信号，最终失败/待办为 0，保留内存失败重试与恢复证据。
  [自包含可组合模块方案](../projects/strategy_lab/proposals/native_module/README.md) 提供中性模板、
  原生装配参考和 Codex 作者说明；generate-module/audit-module 已接入冻结生成与逐条编译，公共 run/resume/replay 执行账户。
  [冻结候选与独立筛选](../projects/strategy_lab/docs/candidate_execution.md) 说明 native v3 多实例、旧 v2 兼容、
  按需日净收益证据、精确/LSH 选择及独立代表复跑。
  [原生缓存与测量](../projects/strategy_lab/docs/native_cache.md) 说明纯图/截面复用、实际输入身份、
  行情注释预算、增量计数和固定 1000 候选的实机复现。
  [原生当前作者指南](../projects/strategy_lab/docs/native_authoring.md) 提供统一 check/contract 与完整生成路线；
  候选合同同时说明有界编译传输、磁盘选择快照和 report 的可移植 receipt/工件包验证。
  提供 native 中性与 native-reference 千组参考 scaffold，作者指南明确原始容量、有效去重容量和目标耗尽的处理。
  native-million 提供百万接线参考；v2 原生库绑定候选、装配和拒绝内容，支持有界编译、内存准入与受检恢复。

- [统一策略库](../web/README.md#策略目录)说明共享源码绑定、Web 发布范围和旧部署的缓存迁移。
- [研究工作台导航与首页](../web/frontend/README.md#工作台导航与首页)说明独立研究总览、策略卡片目录、档案分区、手机底部导航和管理后台入口。
- [策略作者入口](../strategies/templates/README.md)规定单个和多个策略的主仓库默认迭代流程、停止条件与模板选择。
  `contract.task_brief` 提供固定目标、输入覆盖、hooks 和本地命令模板；每轮完整源码快照与运行中源码
  变化的无效语义见[回测反馈](../strategies/templates/reference/feedback.md)。仅当用户指定使用批量策略生产回测子系统时切换至 Strategy Lab。
- [完整复杂策略闭环](../strategies/templates/reference/complex_iteration.md)：逐能力参考、复杂信号/目标权重模板、真实反馈修复与显式自主调用验收。
  Windows 符号链接特权复测见[测试环境](TESTING.md#windows-测试环境)，自主子进程的执行设置见[作者验收](../strategies/templates/reference/validation.md)。
- [唯一作者合同](../strategies/templates/CONTRACT.md)、[完整能力目录](../strategies/templates/CAPABILITIES.md)
  与[按需专题参考](../strategies/templates/reference/)：接口、金融不变量、数据、横截面、风控、参数和反馈。
- [Codex 桌面插件](agent/CODEX_PLUGIN.md)说明本地安装、TuShare 行情更新、公开 V1 运行包与送审。
  [Agent 文档索引](agent/README.md)包含底层 runner 与用户显式要求的正式研究工作流。
- [因子研究子项目](../projects/factor_research/README.md)包含模板、评估入口、M5 复跑示例及独立安装原型。
- [因子研究快速入门](FACTOR_RESEARCH_QUICKSTART.md)：模板、配置绑定、CLI 评价与报告。
- [因子库](../factor_library/README.md)、[因子模板](../projects/factor_research/src/factor_library/templates/README.md)
  与[因子运行时](../factor_runtime/README.md)：公式、参数、统计、产物和只读 Web 边界。
- [策略字段字典](strategy_field_dictionary.md)：字段、单位与加载声明。

## Web 与前端

- Web 策略库的年化收益口径、详情与报告的固定版本读取、缓存与任务进度、行情维护和交易日自动更新见 [Web 操作与维护](../web/README.md)。
- 在线行情的断点与中断恢复见 [Panel 重建与更新](../tools/README.md#panel-重建与更新)。
- [前端说明](../web/frontend/README.md)涵盖构建与发布。[前端架构](../web/frontend/ARCHITECTURE.md)说明页面职责、回测任务跟踪与缓存导出历史。
- [Web 安全模型](../web/SECURITY.md)与[Web 子系统索引](../web/docs/README.md)。
- [主线与服务器集成](architecture/SERVER_MAIN_INTEGRATION_2026-11-09.md)：部署模式与服务器能力保留。

## 验证与数据

- [成交量参与率验证](validation/pydantic.md#成交量参与率)覆盖缺量时的建仓、卖出重试与风控回补。

- [验证索引](validation/README.md)（`docs/validation/README.md`）：数据、策略、性能预算与长窗口协议。
- [真实行情 profile 口径](validation/pydantic.md#真实行情-profile-口径)说明覆盖数、缺失代码与分阶段性能单位。
- [现金分红与送转入账](configuration/README.md#现金分红与送转入账)说明原始成交、登记日权益和 PIT 事件字段。
- [验证合同](validation/pydantic.md)：因果性、行序、OHLCV、账户、卖出重试、分析助手请求幂等、任务归属及下载、发布与正式证据边界。
- 日线资格验证覆盖历史 ST 名称、批量行情、注册表中的全部执行模式，以及 `broker`、`slot`、`slot_broker` 的风控回补。[验证用例与命令](validation/pydantic.md#日线-st-买入资格)
- [验证指南](guides/VERIFICATION_GUIDE.md)与[测试指南](TESTING.md)：规划与执行边界、真实测试入口、Windows 环境与结果判读。
- [并行化指南](parallelization.md)说明独立策略批跑的常驻 worker、共享行情、按历史耗时调度、账本续跑、内存预算与真实性能验收。 [单策略行情快照](parallelization.md#单策略行情快照) · [受信只读发布](parallelization.md#受信只读发布) · [Windows 预编译算子](parallelization.md#windows-原生滞后算子)
- [配置参考](configuration/README.md)与[数据接入](full/data_onboarding.md)：配置优先级、统一行情、更新与恢复。
- [存储治理](STORAGE_GOVERNANCE.md)：output 清理、证据保留和工作树维护。

## 论文与发布

### 策略开发
- `docs/FACTOR_RESEARCH_QUICKSTART.md` - 八个因子模板、配置绑定、CLI 评价与报告命令；分层、暴露、衰减统计和静态股票池边界。
- `factor_runtime/README.md` - 因子计算与评价合同、分组加权中性化、分层/衰减分析、完整产物读取、只读资源接口和比较诊断。
- [因子图表导出](../projects/factor_research/src/factor_runtime/visualization.py)使用无界面画布生成 PNG/HTML，退出时恢复调用方样式。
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
### 当前论文与公开发布

- [JSS 论文复算与审稿材料](../projects/paper_q2_study/README.md)提供子项目命令和新旧入口对照方式。
- [论文材料索引](paper_submission/README.md)：当前研究、保留的实验协议与历史稿件边界。
- [当前版本二区论文](paper_submission/current_q2/README.md)：已完成研究、冻结实验设计、英文正文、修订回复与复算入口。
  [11 月 30 日校订稿](../output/pdf/current_q2_manuscript.pdf)补明了历史合格标准、批次评分成本和全池与入选组的统计分母。研究材料归档附可编译源码与精简统计材料。
  [JSS 投稿核查与附件](paper_submission/current_q2/jss_submission_review_zh.md)含英文投稿信、研究亮点与可填写投稿系统的数据声明。
  [12 月 1 日 JSS 投稿包](../output/pdf/JSS_Submission_Ready_20261201.zip)含主稿、源码、投稿信、亮点和[审稿复算附件](../output/pdf/JSS_Ready_20261201/JSS_Review_Materials.zip)。主稿报告达标条件拆解、成本交叉点区间及真实 120 秒截止时间下的三种调度。[作者确认单](paper_submission/current_q2/jss_author_review/author_confirmations_zh.md)供三位作者核准。
- [中文期刊投稿包](chinese_journal_submission/README.md)：中文稿、图表与历史 release 复现说明。
- [完整工作区说明](full/README.md)、[发行候选](full/release_candidate.md)
  与[公共源码发布合同](full/public_release.md)：完整 V1 的交付和证据要求。
- [开源发布说明](OPEN_SOURCE_RELEASE.md)、[安全政策](SECURITY.md)、[引用元数据](CITATION.cff)
  与[行为准则](CODE_OF_CONDUCT.md)。
- [变更记录](../CHANGELOG.md)：用户可见变化。

## 历史与独立项目

已完成、已替代的计划及重复完成报告从工作树移除，取回方法见 `docs/archive/README.md`。
仍承担冻结实验设计、复算输入或持久证据合同的文档保留，并明确其用途。

V2/V3 是独立 sibling 项目：`D:\项目\engine_v2\README.md` 与 `D:\项目\engine_v3\README.md`；
测试和发布在各自项目内维护。
