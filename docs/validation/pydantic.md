# Pydantic 数据验证

## 研究源码与产品发布边界

冻结策略使用的三个旧导入与实际实现的模块对象一致性由 `tests/architecture/test_module_relocations.py` 检查。发布配置的实际源码、论文旧来源名以及可携复算包由 `tests/release/test_research_partition.py` 检查。对应路径见[模块所有权](../architecture/MODULE_OWNERSHIP.md#冻结策略与历史来源)。

进程清理的回调次序、失败后的后续清理、可保留策略缓存和原公开导入由 `tests/runtime/test_runtime_reset.py` 验证。CLI 和批量 worker 调用 `app.runtime_reset` 时共用同一装配。

`scaffold --draft` 采用独立的本地目录、模块名与覆盖保护，检查、编译和显式草稿回测见[作者工作流](../../strategies/templates/README.md#本地工作区草稿)。

节点缓存先判断当前模式的输入资格。普通缓存只接受经复核的不可变快照，显式绑定源的缓存继续按实际输入指纹隔离。清单哈希校验覆盖全部声明字段，收盘价 RSI 与历史表达式逐位对照。特征批次在最后一次消费后释放私有引用。无租约文件映射的行索引和资格掩码使用受控副本，普通密封堆数组继续复用。

产品配置必须解析到产品策略库中的实际源码。开发工作区可按原模块名读取 `research/strategies/` 及其具名实验子目录中的候选，
同名产品源码优先。独立运行 `python -m pytest tests/release/test_research_partition.py -q` 可核对两类来源、发布配置与公开导出筛选。
日常策略发现选取产品源码和活动草稿，完整实验清单使用 `library_sources(include_experiments=True)`。严格独立性检查及全库源码依赖回归显式覆盖实验。无参数语法检查跳过历史策略组和批量负载，`python tools/syntax_check.py research` 可完整检查研究源码。
源码发行清单排除 `research/` 和旧研究 CLI，wheel 按 `pyproject.toml` 的显式包清单构建。研究入口见[研究工作区](../../research/README.md)。

## 跨策略框架热路径（2026-11-20）

行情补列测试比对冷读和共享视图的证券日期键、缺行情剔除、后复权、列可见性和写保护。
滚动窗口按策略执行作用域复用行边界，横截面缩尾与逐组独立计算上下分位数逐值对照。
槽位账本与动态目标账户沿用现有成交和风险断言，并比较订单、成交、持仓、逐日净值和交易段的完整金融摘要。
任务优先级按同输入与源码的历史计时计算，定向测试覆盖不同配置、修改源码、相同优先级和恢复。
本地等口径性能诊断固定实际 worker 数、内层线程、行情范围和产物级别，同时记录阶段计时和内存。

## 验证路由的职责回归（2026-11-18）

`config/change-impact.json` 为拆分后的 panel 存储、视图和合同、决策/引擎、成交约束/账本/报价、
批量调度/缓存及行情读取 helper 保留 offline、perf/hotpath quick 和 TopN 门禁；不能仅因命中
通用框架或作者规则而漏掉热路径验证。公共作者实现、模板与通过模块清单登记的作者工具保留
完整 `llm_authoring_gate`，并选择 perf quick。generated 策略普通迭代不追加性能 smoke。

`tests/architecture/test_verify_changed.py` 逐个实际 owner 断言必要门禁，核对新登记作者工具继承相同要求，
并保持未知路径 fail closed 及 generated 策略目标回测合同。`--quick` 仅验证测量链；required CI
及 canonical 性能协议保持原要求。路由说明见 [变更验证路由](../CHANGE_RECIPES.md)。

## 行情路径解析

`data.resolve_panel_path(path, cfg=cfg)` 接收显式配置，解析绝对路径、相对路径和当前快照。
传入 `None` 时使用配置中的行情路径。Web 历史行情在一次请求中使用同一个解析结果读取 manifest 和价格。
定向回归覆盖配置路径、快照解析、缺失行情和读取期间路径切换。

## 作者尝试源码与任务简报（2026-11-14）

单策略 runner 在编译或执行前保存 `strategy_source/<sha256>.py` 和 `source_snapshot.json`，
成功及失败尝试均可恢复完整原始字节。相同输出目录中的不同源码快照不会互相覆盖；已有快照
内容损坏时停止，不以新结果掩盖证据错误。运行期间原始文件或快照内容变化时返回
`source_changed_during_run`，本轮 `run_valid=false`，不得作为达标结果。
实际参数、执行配置和输入事实沿用原有 request、strategy_spec、run metadata 与 data_inventory。

同源 `contract.task_brief` 汇总固定请求、实际字段覆盖和模式所需 hooks，本地查询提供命令参数模板；
收益、回撤、胜率目标可以与查询一起固定。主仓库默认对每个策略分别验证其固定目标，多策略请求同样逐个验收。
仅当用户明确指定使用批量策略生产回测子系统时切换至 Strategy Lab，且仅在同源码、输入与特征参数相同时复用特征，账户始终独立。

## 2026-11-14 用户暂停验收的保存断点

用户要求暂停测试并提交推送，已停止完整门禁第 12 轮及本次临时网络/内存辅助进程。
本轮实际通过包括当前源码真实模型 8 项、真实隔离专项 54 项（其中 24 组完整金融产物 exact）、
已保存个人产物隔离回放 1 项、风险专项 15 项，以及类型和前端的 8 个标准分项步骤。
此前完成的整轮 V1 为 5976 passed / 1 failed / 8 skipped，总覆盖率 83.95%；唯一失败是
定时刷新内存准入，原用例在足额资源下复验通过。第 12 轮尚未完成的全量回归、分组覆盖率、
后续步骤及 required CI/release 不得由这些分项或历史结果替代。恢复时绑定最终源码和输入重新验收。
详细原始证据与中止记录保留在 `output/tools/refactor_closeout_20261113/`，不随源码提交生成日志和缓存。

## 对照实验策略入库（2026-11-16）

`ab_old_01_breadth_pullback_3x2_20261116`、`ab_old_02_dual_repair_3x2_20261116`、
`ab_current_01_impulse_trailing_3x2_20261116`、`ab_current_02_rsi_repair_3x2_20261116`、
`ab_current_03_trend_pullback_3x2_20261116` 来自原三组独立起步中的五个达标结果，旧版第三组未达标末稿不入库。
根目录和 Web 各自保存完整独立源码；`provenance.json` 记录原始源码摘要、原实验指标及当前框架复核，
不能用入库或重跑时间代替生成时间。旧版只转换接口并清理不可达的关闭择时代码，不改金融公式；
入库时核对金融 AST，并对两份旧版产物比较原适配器与入库源码的全部特征、原始意图和分数。

当前复核使用原冻结 OHLCV 加真实执行参考字段，固定2024-01-01至2026-06-23、费用开启和3×2槽位。
Web 按自己的目录源码运行正式 `run_library_strategy`，发布新的 immutable generation，不能复制原实验
绩效缓存冒充新运行。根策略回测指标与 Web catalog 的收益、回撤、实际成交段胜率须一致，描述摘要绑定源码。
这里只入库研究产物，未升级为样本外或完整公司行动账户认证；本机生成 Web 结果不代表远程服务器部署。

## 执行报价参考价与研究缓冲（2026-11-16）

实际执行优先使用当日 `up_limit/down_limit`，普通日回退由 `infer_execution_limit_pct` 拥有。
默认要求真实 `pre_close`，缺失作为数据失败而非“跌停拒单”；显式兼容近似和研究缓冲在
`execution_contract` 中留痕。形态识别的历史阈值保持独立，不据此修改成品策略公式。
原始价格、主键、行序和冻结历史实验文件不得为改善收益而改写。

`tests/backtest/test_execution_reference_prices.py` 覆盖近20%但未达真实下限的卖出、官方限制覆盖普通板块推断、
除权参考价、严格缺失失败及 Parquet/hot/batch 输入一致性。`tests/backtest/test_execution_quote_contract.py`
覆盖执行 owner 的共同真值表；`tests/portfolio/test_quote_exhaustion.py` 继续覆盖缺行情保留持仓、待卖重试、
不能提前释放槽位与期末估值。保留完整 `llm_authoring_gate`、offline、perf/hotpath quick 和 required CI。
待卖重试复用开盘报价规则。`execution_contract` 同时运行缺行情回归、Broker 开盘重试与部分成交回归。
重构前后按同一组固定行情、配置和引擎比较订单、成交、持仓、现金与逐日净值摘要。
现金槽位专项覆盖费用计算失败的卖出拒单、持仓与现金保留、下一可用开盘的唯一成交。
回归用例见 `tests/portfolio/test_slot_cash_regressions.py`。槽位快照另用乱序日期、同日多行、空仓历史收盘和严格昨收检查报价来源。估值标记与可成交价格分别断言。

这项修正只验证成交报价与数据传递，不等于送转股数量、分红现金、税务和所有公司行动核算均已验收。

## 动态账户 NAV/DD 与普通 worker 沙箱回收（2026-11-13）

动态 `target_weight` 的风险上限只读取已完成收盘的真实账户 NAV/峰值回撤，次日开盘经原 broker
执行；不从理想目标收益推导风险，不建立独立影子账户。组合上限取 NAV、DD 和账户预算的交集，
已有目标低于上限时不再次按比例缩放。冲突待买撤销、风险卖单冻结数量重试、恢复后必须新目标，
实际订单、成交、费用、现金和期末持仓共同决定 `curve/assess`。风险成交必须唯一关联执行事件。
`tests/portfolio/test_dynamic_target_risk.py` 与标准 CLI 集成覆盖上述行为，以及未来价格隔离、每周策略的
逐日风险观察、主动清仓、缺价/跌停重试与实际费用；完整作者门禁持续包含该专项。

普通策略库 worker 的内部协议升级为 schema 2，由父进程分配 worker 标识，再与任务、租约和 job
共同派生容器名称，避免 Windows Python 启动器 PID 与解释器 PID 不同造成归属失配。
容器启动前持久登记；父 EOF、租约失效和强制退出分别回收本 job 的容器，确认时保留其他 worker
的登记。父 EOF 先撤销发布资格；无法确认清理则保留 pending 标记、阻止维护和后续准入。
清理不续租，owner 变化后不能清除新 owner 的状态。`tests/authoring/test_strategy_execution_trust.py` 包含
真实 Docker 的父 EOF 与强制退出用例；不传镜像时的 skip 不能作为部署证据。

本轮证据保存在 `output/tools/refactor_closeout_20261113/`。本地完整质量报告、真实容器/模型和
历史 Web29 最终收益报告分别绑定各自源码与输入；没有用 quick、历史通过或缺参 skip 替代当前验收。

## 全空仓后的槽位现金重分配（2026-11-13）

`portfolio.rebalance_on_reentry` 只允许 `slot/slot_broker` 的 `curve`，默认关闭，INI、环境变量、
配置覆盖和运行身份使用同一字段。开启路径要求完整槽位集合，并在交易日历对齐后按日期同步执行。
均分只读取执行前实际持仓与当前现金；同日稍后卖出不能提前用于均分。停牌、部分卖出与待退出持仓
不会被信号或计划中的空槽替代。没有信号的槽位参与分母，分日重入不重复转账。

每次各槽位 `cash_transfer` 合计为零，现金非负；划转不产生证券订单、成交、手续费或投资收益。
槽位资金贡献净值与排除划转的日收益分别保留，组合权益守恒。风控影子账本与无费用对照各自按
实际资金状态均分，不能照抄另一账户的划转金额。
`tests/portfolio/test_slot_cash_rebalance.py` 覆盖开关两侧的真实现金执行、资金守恒、闲置槽位、分日建仓、
卖出受阻、部分成交、同日阶段边界、费用、风控与输入顺序确定性；配置回归覆盖默认值、环境变量
优先级和不支持模式的拒绝。性能 quick 仅验证测量链，不作为 canonical 非回退证明。

2026-11-13 对当前实现执行开关 A/B 测量：`slot_broker`、费用开启，策略为
`codex_2021_now_trend_pullback_reentry_3x2`，窗口 2024-01-02 至 2026-10-23（678 个交易日）。
每场景每侧预热一次、正式运行五次，独立子进程串行交替 AB/BA，报告中位数：

- 整段回测固定请求 96 只股票，实际有行情 91 只：关闭 17.920 秒、开启 18.118 秒（+1.1%）；
  其中槽位计算为 1.796 → 2.129 秒（+18.6%），子进程峰值 RSS 为 952.2 → 959.5 MiB，均分触发 38 次。
- 冻结真实 6 槽位交易序列，仅测账户计算：0.203 → 0.244 秒（+20.5%，约 41 毫秒），均分触发 47 次。
- 同一真实序列启用净值/回撤风控的受控变体：1.134 → 1.229 秒（+8.4%，约 95 毫秒）。
- 将真实 6 槽位序列复制四份的 24 槽位规模测试：0.740 → 0.891 秒（+20.4%，约 151 毫秒）。

40 个正式样本均通过现金非负、划转守恒和同状态重复结果一致性检查。整段计时包含准备、行情读取、
指标、信号、账户与净值计算，不含 Python 启动、源码导入、文件导出及 Web 缓存发布；RSS 包含子进程加载。
主机为 Windows 11、Python 3.12.5、16 个物理核/24 个逻辑核、15.71 GiB 内存，固定单线程设置。
测量时可用内存较少，整段耗时范围为关闭 15.53–18.86 秒、开启 17.07–19.52 秒，明显重叠；
1.1% 只作为本次样本观察值，不能当作稳定损耗比例或全市场性能结论，也不替代 canonical 发布协议。

## 仓库内批量结构与参数研究（2026-11-11）

projects/strategy_lab 使用专用批量作者合同：同一冻结源码 owner 的静态特征函数只接收
显式特征参数，原始输入、行空间、资格、固定上下文和参数全部参与缓存身份。
信号和账户逐任务独立；schema 1 的框架 cross_section_specs 仍按原合同执行。
参数组合去重不等于逻辑等价去重，静态检查/样本编译不等于金融有效性或正式验证。
默认中性 scaffold 的未实现公式会被拒绝；空参数网格可表达一条固定公式。
brief 未绑定 profile 时保留运行可用性未知；coverage 区分声明、配置、实际计时阶段和缺失证据。
完整封存输入使用缓冲区内容哈希与有界指纹复用；只读视图的可写底层变化不得误命中。
整批 memory_budget_mb 与 worker 私有预算、宿主准入共同生效；RSS 共享页重复计量是保守上界，不作为 PSS 证据。

专用回归覆盖生成恢复、身份变更拒绝、内存容量、只读缓存与真实离线引擎路径；
每个实际策略描述都执行运行时 preflight，不能通过省略 capabilities 放行未支持政策。
schema 2 候选目录同时校验数据库生成身份、内容和顺序；导入在同一读事务中完成。
本地指数/板块 CSV 与成员数据进入输入身份，批量冻结作用域禁止在线兜底。
worker 对父进程冻结的代码/依赖做握手，并在任务前后拒绝漂移；原始输入指纹只保留弱引用。
时序、双向排名、截面变换/中性化和自定义截面样例在四个 signal 引擎比较缓存/非缓存完整 financial digest exact。
完整覆盖与证据范围见 [Strategy Lab 验证](../../projects/strategy_lab/docs/validation.md)。
同进程交替加载研究配置时，股票清单、日历、择时行情和输入身份必须随各自的数据目录解析。
共享二级缓存使用数据目录区分同名证券。验证见 [研究数据目录隔离](../../projects/strategy_lab/docs/validation.md#研究数据目录隔离)。
required CI 增加子项目回归并保留全部原门禁；quick 性能检查不代表数万或百万任务吞吐。

Strategy Lab 的结构批次使用 BATCH_SPEC schema 2、类型化指标/布尔/评分表达式与
CompositionSignalStrategy，生成 count 为规范化逻辑数，每结构参数实例另计。
恢复核对 logics/candidates 的内容摘要和成员关系；结构身份进入类型化执行计划绑定。
独立手写公式和组合适配器在四引擎比较完整金融 digest，replay 从同一冻结候选库执行独立账户。
原始信号、净值与已提供的 fills 输出分别形成观测指纹，未提供成交或未回测保持未知。
协议见 [结构策略生成](../../projects/strategy_lab/docs/composition.md)；百万条生成记录不构成
百万次市场回测、经济独立性或吞吐证据。

[自包含可组合模块方案](../../projects/strategy_lab/proposals/native_module/README.md)
使用独立的 MODULE_SPEC 装配约定，由 generate-module/audit-module 冻结生成并逐条重建与原生编译。
候选绑定完整源码、实际函数支持的连接声明、参数、合同/计划、运行时身份和内容顺序摘要；
数值参数、同函数别名与未使用选择不增加结构数，空间耗尽不能用参数补数。
专用回归覆盖恢复 exact、完整冻结审计、内容/源码/运行时篡改拒绝，以及全部特征族的前缀因果性。
参考回归检查原生实例编译与 preflight、装配依赖/参数拒绝、独立公式、前缀因果性及输出所有权，
并通过主框架执行链验证离线数据上的普通信号策略。
模板中的 module_selection_identity 只绑定原生计划的装配实例，不是结构去重或研究独立性证明。
原生冻结库通过公共候选读取/descriptor 构建边界进入既有 run/resume/replay；
signal panel + curve 的四引擎形状、实际 preflight、输入/运行时冻结、账户隔离及资源保护保持有效。
native v3 分别统计装配与活跃参数实例，整装配事务提交；v2 保留原字节与 program-v1 身份，
来源/运行时一致才允许审计或执行，当前生成器不原地升级旧库。协议详见
[候选执行与筛选](../../projects/strategy_lab/docs/candidate_execution.md)。
原生纯节点缓存由 `projects/strategy_lab/tests/test_native_node_cache.py` 验证不同装配共享纯计算、
参数与输入失效、封存存储指纹、特征/信号 exact、前缀因果性，以及四引擎/风控的独立 Pandas
原实现完整金融 digest。`tests/data/test_array_ops.py` 覆盖总体/样本标准差与 NaN/Inf/股票边界；
`tests/data/test_batch_panel_inputs.py` 覆盖注释预算拒绝、命中和行业映射替换。阶段秒数与计数分开，
缓存按 task_delta 汇总，不能累加生命周期快照。准入与实机证据范围见
[原生缓存与测量](../../projects/strategy_lab/docs/native_cache.md)。
缓存指纹回归还覆盖真实 PanelView 的 object None/NaN 区分及可变对象绕过，FeatureBank
与节点缓存共用低层内容语义。批量债务专项验证 native check/contract、冻结读取零逐条编译、
两条监督器共用私有内存查询、拒绝/候选落盘传输和只读选择事务。账户执行前对实际编译计划
重算两个完整交易日前缀，比较派生列、买卖信号和评分。已知失败时记录无效诊断，
有效性未知时保留已观测事实。排名和相似性计算只使用通过项。
前缀索引只在同一封存且已保留的行情行空间内复用，并计入原始行情缓存剩余预算。
回归覆盖跨股票完整日期、底层可写视图、预算拒绝、租约变更、热缓存上的前缀失败拦截，
以及同一真实候选的两个截点、账户指标、净值和日收益一致性。
要求多阶段策略的批量任务还按[任务提示](../../projects/strategy_lab/docs/codex_task_template.md#多阶段策略任务)
检查代表候选的原始意图、框架筛选后的候选、实际交易行为和阶段计时。
回执专项验证任务数量、同数量下的任务替换、最新尝试、账户观察分块绑定，
以及搬移后的字节、输入变化和路径边界。原运行身份仍用于判定恢复。
续跑资源回归验证调整外层并发时保留数值执行配置、冷启动多次超限时有界退出并保留待办。
现行原生作者入口见[原生作者指南](../../projects/strategy_lab/docs/native_authoring.md)；
已结束的 L00–L21 临时门禁节奏不再作为当前豁免。
框架结果层按需导出分块日净收益，缺失/失败不补零；独立筛选绑定数据、配置、窗口、算法和内容身份。
默认关闭近似选择，只有显式选择清单改变新运行候选集合；不复用账户结果，不以开发期筛选冒充样本外证据。
真实行情实机验收已完成 1000 个 native 去重装配的生成、逐条审计与全量回测，固定条件为
2024-01-01 至 2026-11-01、300/301/688、3×3 槽位和 legacy/curve；925 条有金融结果、75 条无信号。
最终无失败或待办，历史 1 次内存失败尝试仍保留；逐候选身份和观察序列摘要核对通过。
固定数据、资源测量与证据范围见 [Strategy Lab 验证](../../projects/strategy_lab/docs/validation.md)。

原生模板发布经 `scaffold --template native` 与 `scaffold --template native-reference` 进入同一来源检查链。
专项保证中性模板与文档中的同步副本一致、draft 拒绝，以及实际从发布的规模模板生成并重建 1000 个装配；
固定参数数值不参与补足结构目标。小型参考的 12 种接线继续保留为容量耗尽回归，不作为千组模板。

原生候选库 v2 同时验证候选行、装配说明及拒绝记录的有序摘要，恢复取消前缀重复编译，保留完整内容核验。
最终审计仍从同一冻结源码逐条重建并编译；并行结果按原提案顺序提交，与单进程完整身份一致。
计划身份改用嵌套规范 JSON 编码，消除进程 hash seed 导致的字典顺序差异；内存计划中的输出计数也采用稳定顺序。
主框架缓存仅包括不可变来源身份和编译子结构，普通 hooks 每条重新绑定，特征、信号及账户结果不共享。
专项比较缓存/非缓存的实际合同和计划，并在四个信号引擎逐项比较完整 financial digest exact。
原生 CLI 采用拥有的编译子进程、整任务 RSS 预算、宿主物理/commit 准入和周期监测终止，保留检查点及资源失败记录；
该预算不是内核硬隔离，也不把进程树 RSS 求和当作 PSS。million 模板的数量仍需实际生成与完整审计证明。

## 批量回测编排验证（2026-11-20）

批量回测的核对覆盖重新打开共享只读视图后的完整金融摘要、带掩码和缺失的逐日标准差与旧归约逐值一致、
同装配特征依赖的领取顺序及成组提交回滚。任一无效结果使同事务回滚，恢复继续根据已提交的账本推进。
目录达到容量时，已有请求形状可以更新版本。专项测试验证新旧价格逐行一致，并确认没有租约的旧视图被回收。
证据口径和计时字段见[批次计时和行情复用](../../projects/strategy_lab/docs/native_cache.md#批次计时和行情复用)。

本机用 20 万行、500 个交易日的合成固定样本，与 `20ed8bac` 的横截面实现逐值对照。两轮各七组成对测量，
rank 的中位耗时降约 9%–10%，z-score 约减半。测量仅覆盖横截面计算，复现脚本及日志保存在
`output/tools/batch_optimization_20261120/`。

## 大批量独立策略验证（2026-11-10）

`multi_strategy_backtest.py` 的常驻路径只复用只读原始行情、来源目录注解和位置索引；各策略模块、
算子、特征、信号及账户状态保持独立，计算入口不注入跨策略 ExecutionCache。
`tests/data/test_batch_panel_inputs.py` 对 legacy、slot、broker、slot_broker、target_weight 的冷读、首次映射和
复用结果比较完整 financial digest，并验证只读输入、源数据变更拒绝及内存/磁盘视图数量边界。
额外文本的 None/空字符串保持不变，PIT 与声明式附加数据的逐策略对齐不能污染复用的基础行情。
`tests/tools/test_strategy_batch_worker.py` 验证真实子进程的模块状态清理、不同策略独立计算、行情命中、超时清理和源码身份。
`tests/tools/test_strategy_batch_ledger.py` 验证增量结果、固定大小 checkpoint、重复提交拒绝、恢复与失败重试。
`tests/tools/test_strategy_batch_runner.py` 通过常驻调度器验证内存不足时保留待办、超时后继续下一项，以及真实 CLI 中断续跑后每项结果只保存一次。运行命令见[并行化指南](../parallelization.md#验证)。
同一文件还覆盖无参数启动遇到旧 CSV/checkpoint 时自动选择不同的新批次目录、保留旧结果，
以及续跑必须明确选择现有账本，避免默认根目录与空目录保护组合后阻塞直接运行。

账本是恢复的权威来源；CSV 可在恢复时流式重建。schema-v2 checkpoint 只含计数、运行身份与账本路径，
不内嵌全部目标或历史结果。记录配置摘要、依赖/运行时身份和策略源码 SHA-256；数据文件的路径、大小、
mtime/ctime 变更使本批拒绝继续，首次行情转换仍执行既有 manifest/内容校验。时间戳守卫不宣称防恶意篡改。
受信本地 CLI 不改变 Web 任意策略的隔离执行边界。完整作者门禁与 offline/perf/hotpath 检查仍有效；
合成数据 exact 和 quick 检查不代表百万策略吞吐或正式长窗口性能验收。

## Panel 更新脚本

本轮交付按日采集与低内存重建脚本，用户自行清空旧数据后运行。输出沿用单个可变 Parquet、manifest、
证券主表和交易日历；不新增执行状态 sidecar、不修改快照或回测读取协议。
模式、原始字段、单位、断点及发布方式以 [工具说明](../../tools/README.md#panel-重建与更新)为入口。

`tests/data/test_update_panel_online.py` 覆盖全量/增量/修复等价、字段修复保留原值和键、扩展缺失不清空旧值、
分页终止与重复页拒绝、原始价格异常、单位、历史名称和主表失败复用。
分别对 Parquet、两个 CSV 和 manifest 的替换注入故障，核对首发和更新两种情况下的文件回滚。
恢复测试还覆盖旧文件复原中断，以及 manifest 已提交后留存恢复记录的重跑。
采集端对原始 OHLC 关系异常告警并保留源值和行数；非正成交价格、非有限数值与键错误仍拒绝发布。
异常明细完整追加 CSV，JSON 只保存总数和任务身份；测试覆盖超过日志样例上限的记录、缓存恢复与失败后保留。
Web 管理端定向检查分页和授权、未发布 Panel 时的报告读取、损坏报告反馈，以及页面实时更新、翻页和过期响应隔离。
`tests/data/test_panel_daily_cache.py` 覆盖查询落盘、身份/哈希/日期校验及损坏响应重新获取；
`tests/data/test_panel_online_stream.py` 覆盖有界分桶与排序 oracle、重复键、跨批边界和单股历史预算拒绝。
合并优化专项还覆盖总缓冲字节预算、分段/row group 数量、Windows 市场后缀路径、旧历史单遍读取且不排序、
交错新增键、跨批更新及字段修复的原始键保留。新旧算法只用固定合成样本比较耗时、峰值 RSS、文件数和内容/schema 摘要；
不把小样本提速作为真实全历史或目标服务器的性能证明。
`tests/web/test_server_panel_online.py` 覆盖已有 Web 命令、并发完成进度、错误脱敏和无需凭据的 dry-run。
旧流式 helper 的独立用例继续保留，其结论不自动扩大到新入口的完整发布链。

输入响应、主键、行序、OHLCV、字段单位和预算检查始终有效；`--verify` 是额外复读，不代替这些检查。
新入口先完成候选，再依次替换各 CSV、行情与 manifest；单文件原子替换不构成整包事务回滚证明。
定向回归使用本地合成数据，不连接供应商或运行长历史任务；本次交付不执行真实行情验证、
旧数据迁移比对或回切演练。required CI、冻结输入及正式金融/性能证据边界保持原要求。

## 成交边界与作者反馈收口（2026-11-08）

- 延续 `3086a34` 的共享成交约束与显式配置合同，legacy 实际买入也调用同一行级检查；
  检查仅发生在真实订单尝试和每次待卖重试，不对全部行情预计算成交约束。
- 现金路径缺失 `pre_close` 时仅可回退同一证券上一行收盘价，显式合法 `pre_close` 仍优先。
  `tests/portfolio/test_quote_exhaustion.py` 覆盖涨停、无量、缺量买入、跨证券轮换与逐次重试。
- 作者目标评估与反馈归 `src/app/agent_backtest_feedback.py`。原 CLI 导出、JSON 字段和
  策略生产合同由现有回归覆盖，依赖边界测试防止回测服务反向调用实验工具。
- 本地定向回归、清单审计、offline smoke、perf/hotpath quick 分别验证相关路径；quick 不是
  canonical 性能非回退证明。完整作者门禁和 required CI 仍须单独检查，不以定向通过替代。

## 架构收口验证

Web 表单与 worker 通过应用层解析冻结的引擎配置。Codex 和策略库在 Web 校验准入、会话角色及租约后，
使用共享服务装配已获准入的隔离会话。回归覆盖自定义预设的策略与决策会话顺序、第二个会话启动失败时
的清理，以及策略库的源码身份与租约交接。
[会话计划回归](../../tests/web/test_strategy_execution_plan.py) · [策略库准入回归](../../tests/authoring/test_strategy_execution_trust.py)

`tests/web/test_codex_research_runtime.py` 注入 SDK 关闭失败、作业清理失败，以及研究中、清理时和终态提交前
的真实租约接管；清理继续执行，失败任务不能保存，旧 worker 不能修改继任任务或发布产物。
`tests/web/test_codex_process_transport.py` 在原生研究和项目会话上复验响应大小、对象结构、请求身份、
取消与超时。原生中断消息发送失败后仍须关闭 worker，项目隔离单元停止超时后仍须清理进程与管道。
`tests/architecture/test_module_inventory.py` 与 `tests/architecture/test_verify_changed.py` 覆盖非法类别/豁免/字段、错误注册表结构和
未知验证规则：审计应返回失败报告，规划器应明确拒绝；合法单条登记仍须选出作者门禁及 required CI。

- `tests/authoring/test_strategy_isolation_public.py` 对同一输入验证本地与传输视图的 features、Series/数组/raw frame/
  direction 信号一致性，并在独立解释器中执行 Dockerfile 白名单源码，确认不依赖私有引擎。该测试不代替真实容器隔离验收。
- `tests/strategies/test_strategy_protocol.py`、`test_parallel_dag.py`、`test_plan_cache.py`、`test_prepared_backtest.py`
  验证共享图、缓存、并行结果和缺失计划拒绝；旧图转换及运行时补编译不再作为测试替代路径。
- `tests/strategies/test_cross_section_contract.py` 和 `tests/data/test_panel_native_market.py` 覆盖横截面方法参数、分组结果、
  加权与缺失值，并核对完整日期分区上的串行、并行及手算结果。
- `tests/web/test_cache_generation.py` 覆盖交易缓存必需正文、列表与对象类型、最新信号结构和多处错误时的拒绝顺序。
- Web 服务与原生研究回归共用正式 `execute_run` 入口，覆盖无效/未达标迭代、预算、取消、清理失败、
  固定配置/保存候选单次回测、续跑合同和产物保存。历史受信任务不能直接进入个人策略库。
- 工具清单的 `tool_entrypoint_policy.entries` 是入口类别、作者路由和维护性豁免的单一来源；
  模块审计拒绝未登记入口，索引测试核对生成结果。策略数量检查改为部署清单一致性，不降低来源/哈希合同。
- 复杂度审计按命令行 UTF-16 长度分批扫描，合并完整诊断；任一批失败仍使审计失败，C901 上限不变。
- `PanelConfig` 在配置解析及程序化覆盖时拒绝未接通的 hot source；低层 hot store 继续单独验证。

完整作者门禁、required CI、覆盖率和性能门槛仍适用；quick 只检查测量链，不构成真实性能非回退证明。

## 作者文档的单一来源

配置、快速开始、测试和排障指南的文档更新应核对当前 parser、源码入口及实际测试文件，
不能以示意 API、已删除的 CLI 或历史测试数量作为当前合同。文档门禁检查入口与边界，
命令参数和本地链接另按本次改动核对。

Windows 子进程测试可通过进程环境 `PYTHONUTF8=1` 统一编码；符号链接测试的 `WinError 1314`
属于系统权限不足，须保留失败并在具备权限的环境复跑，不删除覆盖或把该结果改记为通过。
操作说明见 [测试指南](../TESTING.md#windows-测试环境)。
需要符号链接特权的完整门禁可在 UAC 授权的管理员验收进程中重跑，保留原失败并使用相同测试集合。
自主 CLI 验收显式绑定 workspace-write、never 审批及 Windows elevated 沙箱，避免忽略用户配置后依赖新项目默认信任；
这不放宽固定任务、数据指纹、停止规则或独立重放条件。

策略作者入口为 `strategies/templates/README.md`，接口规则只在 `CONTRACT.md` 维护；
`CAPABILITIES.md` 从能力注册表生成，数据、横截面、择时风控、权重、参数、反馈和运行计划细节
分布在同目录 `reference/`。旧 API、模板说明和 recipes 保留短导航与历史锚点。
作者门禁递归检查全部参考页，验证生成目录与注册表一致、能力 ID 有效及本地链接/锚点可解析。
横截面文档代码片段仍由原合同测试实际执行；整理不能减少该覆盖或改变金融不变量。
本地技能和 companion plugin 只负责启动路由，默认生产流程与显式正式验证的边界由统一作者目录指向。

## 统一作者合同与任务反馈

`tests/authoring/test_authoring_capability_guidance.py` 覆盖全部注册能力的详情完整性、动态模式实际互斥、
参数字段与 canonical parser 的一致性，以及本地/Web 查询同源。新增能力须同步提供用途、参数和接线。
元数据允许先定义的纯字面量常量和字典展开，Web 与静态检查共用无执行解析；函数调用仍拒绝。
专项同时验证常量组合不绕过未来数据检查，以及可选资格掩码 None 对应无额外过滤。
`tools/authoring_capability_eval.py` 的真实模型任务与自动门禁分开：自然语言要求 → 模型选择能力 →
读取所选详情 → 生成源码 → 审核后 canonical 回测 → 真实错误修复。模型调用只保存源码，不执行候选。
合成输入固定，绩效大小不作为工程验收目标；保留首轮失败、修复轮次和缺数据拒绝，不能据此宣称投资有效性。
分阶段摘要中的缺失值保持未知，择时开关和候选减少不是独立贡献证明。

`contract` 与 `backtest` 的日期、panel、配置覆盖及动态目标执行选项共用任务解析；冲突便捷选项和敏感覆盖拒绝，
输入字段请求与实际窗口/股票池一起进入检查。普通有效目标通过统一返回 stop_and_preserve，显式 promotion 保留其建议。
逐能力参考模板由共享脚手架组件生成，门禁递归检查生成一致性、公开 API 边界及加载合同。
复杂信号与复杂目标权重参考按不同执行模式验证；输入缺失和未接通能力的声明示例保持明确标记。
显式 `authoring_capability_eval.py autonomous` 允许真实模型自主读取文档、编辑、执行 CLI 并修复。
控制器检查源码/输入指纹、真实事件、固定条件与停止行为，并重放最终候选；它与受限结构化生成验收分别记录。
完整场景见[复杂闭环](../../strategies/templates/reference/complex_iteration.md)，不把合成工程结果当作投资证据或隔离安全证明。

`tests/authoring/test_authoring_task_contract.py` 纳入永久 `llm_authoring_gate`：普通无显式图的本地和隔离 hook
必须通过相同执行器并保持输出一致；未来引用、输入列覆写和非 bool 信号仍须使运行无效。测试中的
进程内 fixture 验证数据协议与金融合同，不冒充真实容器权限隔离证据；容器验收继续使用原专项。
`run_valid` 由证据重新计算，不信任已保存的成功标志。目标数值必须有限，固定条件不匹配不能合格；
无效运行的 `targets_met` 为 null。源码安全、审计与合同失败均不得被好看的绩效覆盖。

任务输入清单使用真实 Parquet fixture 验证日期和股票范围、全缺失与缺列的区别、单位、非有限值、
文件更新后的缓存失效及公开投影。未检查的输入不能补零或标为可用，原始窗口统计不能作为 PIT 证据。
本地 `contract` 与 Web 的公开合同共用生成函数，Web 仍只投影允许的业务信息。

## 统一行情原始资金流补列

`enrich-moneyflow`、`enrich-float-share`、`enrich-total-share` 现为
`repair --fields net_mf_amount/float_share/total_share` 的单字段别名，调用同一按日采集与有界合并入口。
字段修复只对齐已有主键，未命名原始列的类型、数值和键归属须保持；原值精确比较由定向回归覆盖。
资金流为万元，流通/总股本为万股，缺失不补零，股本不得为负；总股本与流通股本不得混用。
当前维护会刷新证券主表与日历，不能沿用旧 SQLite 补列器的 sidecar 身份保持或整包回滚结论。

这属于原始数据供应，不在供应层计算策略指标、共享市值或排名，不构成 PIT/sealed 或正式性能证据。
没有日内发布时间证据时，策略仍须按执行时点建立滞后及新鲜度保护，不能仅凭 `trade_date` 将同日原始值
视作开盘或收盘执行前已知。时点扰动检查保留当前日不变性和前期变更的正向控制，不能替代目标回测。

## 当前版本论文研究的证据边界

2026-10-28 新论文工作线见 `research/papers/paper_submission/current_q2/README.md` 和
`experiment_plan.md`（冻结实验设计与修订记录）；研究工具位于 `research/paper_q2_study/`，纳入研究工具验证路由。
旧 SoftwareX 测量不作为新论文结果。新运行必须保留当前源码、输入、配置和协议身份；
pilot、正式实验、离线调度回放和真实在线搜索分别标记，不能混用。
性能比较以共同金融语义和结果一致性为前提，资源保护保持有效。盲评分在收益评价之前锁定，
所有被评分候选包括拒绝者均须评价并保留失败漏斗。预评分质量与端到端时间效用分别验证。
没有严格信息隔离和真实 PIT 数据时，不声称未见时期或无幸存者偏差。

正式候选、原始盲评及指标释义敏感性盲评均先锁定，再运行 64 候选、两历史场景、两价格口径的
独立串行评价。无信号候选的缺失收益/回撤不得补零；其零交易段胜率使联合目标不成立。
`tests/research/test_paper_q2_evidence.py` 覆盖评分后源码变更拒绝、盲评完整性、不可替换证据、评分并列的
顺序不变性、跨场景成对聚类及评分成本/完成时间的预算计数。正式性能只读取修正后的
`benchmarks/protocol_v2.json`：编译缓存目录须在科学计算库导入前为空，并核验实际缓存路径；
旧计时系列留作排除记录，不能混入正式表格。统计图表与本轮测量 JSON 的 SHA-256 逐项关联。

2026-10-30 大修新增分析均为事后分析，保存在 `revision01`，不改写原评分、标签或正式计时。
`tests/research/test_paper_q2_revision.py` 验证完整批次置换必须携带失败成本、配对直接基线、预算完成边界、
池穷尽上界、成本倍率和评分器配对比较。新增五次随机顺序进程重复保留于独立系列。
六个合成账户样例校核双仓资金、优先级/平局、最低佣金、滑点按分不利取整、部分成交、同开盘卖出再买入、
T+1 与科创板数量规则。冻结规则路径的未平仓段默认按剩余成本补出，不能写成期末市场价；净值仍市值标记。
第二轮提示对该统计描述有误，只能称替代提示敏感性，不能解释为正确澄清的因果效果。
审稿包须从解压后的完整观测复算原分析与修订分析，逐文件校验，且不带服务凭据或原始行情面板。

语义审计对全部 128 个主价格结果重建周期并核对成本投影、市值标记和仅关闭周期标签，不能只审计正例。
独立复验系列 `replication_20261030` 先固定 192 个请求候选和 48 个块，分析实现及完整盲评分先于新回测锁定。
`tests/research/test_paper_q2_replication.py`、`test_paper_q2_replication_analysis.py` 与 `test_paper_q2_semantics.py`
覆盖完整语义、提示绑定、并列评分、成对重采样、缺失标签、活动阈值、批次失败成本、相对成本缩放和锁定时序。
新分析在旧冻结样本上复现主效应、区间及逐次预算轨迹，不能用新候选结果调试后反称预先固定。
无可计算标签的重采样次数单独报告；预算随机化区间不当作总体置信区间。
中断生成若缺少进程计时，只能追加审计并消耗原有尝试次数；总生成时间保持未知并列出观察下界，
评分或结果计时缺测不能冒充完整预算证据。全部组装失败、执行失败及未知经济收益保留在样本漏斗。

主 PDF 整合不能修改已锁定的统计实现或原始结果。表格、宏与图由冻结 JSON 生成；LaTeX 编译、
未定义引用和超宽行检查后还需逐页查看 PNG。渲染按 PDF 哈希分目录保存，页数必须与当前
PDF 一致，不能把旧页面计入验收。统计附件须在新解压目录校验逐文件身份并复算内容哈希。

[JSS 论文子项目](../../projects/paper_q2_study/README.md)的入口对照使用同一份冻结观测与协议，
核对统计 JSON、表图产物及审稿包的成员哈希。已交付附件在各自的新解包目录运行自带复算命令。

2026-11-07 收尾的投稿前补充诊断只使用冻结评分、标签及计时，不新增模型调用、候选或金融评价。
`tests/research/test_paper_q2_presubmission.py` 覆盖全局/区块配额、随机选择期望、并列评分、缺失候选、
计时区间去重、未舍入交叉点及 32 个前置成本阻塞单元与 32 个流式单元的区别。
`build_statistical_bundle.py` 生成精简统计层，解压运行 `reproduce_statistical.py` 后，须逐项确认
原分析、新复验、补充诊断内容一致，128 个旧结果的 384 个标签口径投影一致，且未访问原作者历史数据路径。
精简层只提供无量纲周期收益和统计观测；其验收不等于从实际成交及期末价格重建周期，也不授予数据共享许可。
完整账本保留在本地审计层，对外共享范围的授权文件待作者补充。同机新目录复算不称第三方独立复现。

2026-11-30 校订稿的表 9 与表 13 已用冻结的原始候选记录核对。两期各有 55、56 个程序达到至少 12 个周期，
其中同时满足联合目标的分别为 2、7 个。表 13 的全池率以 64 个程序为分母，前四分之一的入选权重合计为 16。

12 月 1 日 JSS 随稿附件从阈值指标、冻结评分和计时重建筛选效应、成对预算网格和补充表格。校验包括与原数值产物逐项比对、从解压目录离线运行、从实际投稿源码包重新编译。120 秒实测按组次保留资源等待和截止时在途工作，仅接纳截止时已验证的结果。打包时逐个比对新实测的金融摘要与冻结复验记录。`tests/research/test_jss_review_followup.py` 核对预算重放的随机顺序、并列分数、资源耗时与截止时刻的计数。


策略分析助手由 `tests/web/test_strategy_assistant.py` 和 `tests/web/test_strategy_assistant_runtime.py`
验证冻结 generation/源码身份、配置脱敏、定义视图、历史源码不匹配、请求去重、浏览器与策略会话隔离、
同源鉴权、下载边界、取消后的晚到回答拒绝、租约失效与原生线程恢复。真实离线 fixture 经原 Web worker
执行诊断重跑，核对原策略源码和原缓存目录不变；SDK 定向测试验证只开放 analysis 写入、关闭命令网络、
禁止权限提升、不继承宿主 MCP/hooks，以及诊断后恢复同一线程。该 fixture 不构成真实全市场回测或在线模型验收。
回复终态回归还覆盖完成提交前的取消、在途任务被替换与桥关闭异常。桥关闭失败时记录错误并释放当前任务租约。
租约已到期且任务行尚保留运行标记时，分析助手会拒绝写入晚到回复。读取会话时对该任务执行中断收尾。
在途任务替换回归覆盖模型启动前、会话事件、诊断结果和最终回复。下载回归覆盖已登记的成功及失败诊断，
并核对恢复时跳过的请求无法发布遗留摘要。
请求幂等回归在账号检查期间插入同编号提交，覆盖原任务仍在运行或已经完成两种时序。
相同问题返回已登记的会话及时间戳，同编号的不同问题返回 409，随后仍可提交新请求。
前端 `StrategyAssistantPanel.test.ts` 和 `strategyAssistant.test.ts` 验证首次提交固定版本、持续轮询、
会话恢复、停止、网络失败请求 ID 复用、过期响应丢弃、文本安全显示和带访问凭据的分析文件下载。
诊断配置回归覆盖历史佣金、最低佣金、印花税、滑点、佣金开关、组合分组规则与候选参数经 INI/worker
完整传递，并拒绝缺少冻结费用的旧会话重跑；真实离线 worker 在服务费用和 PIT 环境变量变化后仍使用冻结配置。PIT 定向测试覆盖从记录配置、
缓存配置和经身份验证的当前存储位置恢复历史快照，缺失时禁用重跑、内容篡改时拒绝执行；
`tests/data/test_pit_coverage_contracts.py` 另验证显式旧版本不依赖 current 的位置、哈希或完整性，仍校验版本和数据哈希。
下载回归由真实摘要写入和 generation 发布串联文件列表、鉴权下载及前端摘要展开，覆盖成功/失败诊断、跨会话拒绝、
运行中拒绝、链接/路径穿越拒绝和配置/源码/日志排除；`analysis/runs/` 不能伪装后端诊断产物。
2026-10-18 本地另通过真实 Codex 连接验证读取冻结策略、创建并执行诊断脚本、生成分析文件和跨进程恢复
同一原生线程；离线诊断 worker 验证默认会话目录位于项目外时仍可重跑，且不向服务进程开放外部源码导入。

`tests/tools/test_output_gc_artifacts.py` 验证 output 清理的白名单边界、整棵子树最新修改时间、
dry-run、嵌套保护标记、链接与忙碌回测锁、删除前的新写入和任务登记，以及数据库缺失/损坏时保留 Web 运行。
任务数据库中的全部任务和已安装策略关联的目录保留，命名回测、正式 generations 与论文证据不进入清理范围。
定时任务沿用同一 CLI，默认保留工具/无关联运行产物 7 天、运维日志 30 天；
检查 systemd 的实际启用状态、下次触发时间与真实执行报告后才能声称已启用。

统一视觉与手机目录调整由 `catalog-components.test.ts` 和 `FactorLibraryPage.test.ts` 验证逐条展开、
ARIA 关联、指标格式，以及预览／对比／回测／评价命令互不误触。浏览器核对 320、390、736 与 1440px
下的亮暗主题、数字对齐、核心／次要指标可见性、操作文字与页面溢出；证据保存到
`output/tools/visual_mobile_20261015/`。模拟 API 的界面检查不代表真实回测、因子评价或生产发布成功。
12–14px 字号调整另核对正文、条目标题、辅助信息及手机输入框的计算样式，沿用四种宽度和亮暗主题检查布局，
证据保存到 `output/tools/font_scale_20261015/`。

2026-10-16 逐页复核证据与可复现脚本位于 `output/tools/page_visual_20261016/`，覆盖八类页面的
320/390/768/1440px 亮暗主题、详情页签、目录展开、任务抽屉、持仓规则演示及管理台内容。
`CompareChartsPanel.test.ts` 验证主题合并更新保留缩放状态，`NetValueChartPanel.test.ts` 验证移动工具展开不重置交互模式，
`FactorSeriesChart.test.ts` 验证带刻度序列的日期对齐、正负方向、周期过滤与缺失断点，
`CodexPage.test.ts` 验证首次连接引导、拒绝令牌提示及重连后的旧错误清除。
浏览器还须核对最窄导航完整可见、百分号不换行、暗色账本与诊断提示，以及因子对比字段标签和状态排版。
真实策略与 M5 使用只读 API；可用因子序列、多因子对比、已连接生产及管理内容使用明确标记的模拟响应。

Pydantic 行级校验用于数据审计和问题排查，不属于默认热路径。

会话、执行政策与数据所有权的当前实现统一见 `docs/architecture/CURRENT_ARCHITECTURE.md`；
本文维护必须验证的不变量和证据要求，运行方法与进度显示见 `docs/handbook.md` 的“验证”。

策略自包含与运行时隔离由 `tests/strategies/test_strategy_runtime_isolation.py` 验证：未经修改的模板和填充公式后的
rule/factor/panel scaffold 必须通过 agent backtest、正式 descriptor、引擎和结构化产物链；不能只直接调用
作者 hooks。不同 owner 的相同节点必须各自计算且无共享数组；同一策略修改本地函数、常量或合同后必须失效，
缺少源码身份时不得缓存。模块依赖扫描覆盖全部策略 owner，正式 loader 在导入前拒绝跨策略公式依赖。
这些测试属于 `llm_authoring_gate`，原有命令、scaffold、offline 与动态仓位覆盖继续保留。

门禁进度由 `tools/_support/validation/quality_gate_process.py` 同时读取 stdout/stderr 并即时转发；无输出阶段仍有耗时心跳。
心跳、阶段编号和耗时排行不写入子进程捕获内容，不参与 pytest、coverage 或 performance 摘要解析。
原返回码、失败中止规则、手工验证项、canonical 命令、源码身份检查与 schema-v2 报告保持。
专项测试验证未换行内容在子进程退出前可见、UTF-8 分块与换行兼容、大量双流输出、静默心跳、
非零退出及取消时的子进程清理；进度反馈不能将未结束、跳过或失败的任务记为通过。

主执行链 E01 的会话输入合同由 `tests/runtime/test_session_request.py` 覆盖：默认配置快照、显式请求的
配置/run id/输出根/产物政策、冻结股票范围，以及预加载 descriptor 在宿主与执行中的一致归属。
E07 后会话只接受完整 `SessionRequest`；原始配置、缺失配置/政策及请求外的重复业务参数必须在宿主
创建和输出变更前拒绝。隔离会话的计划仍不进入
跨请求缓存；普通计划的既有缓存和资源回收合同保持。bootstrap 专项同时验证资源来自本次请求，
内部执行不再接受另一份 cfg、策略实例或独立执行缓存。

E02 的 `tests/backtest/test_prepared_backtest.py` 验证应用与计算共用同一个封存的准备结果、旧准备记录不能
再改变执行输入、每轮账户与时序缓存独立、作者 hook / single 的计划只在准备阶段编译一次。
显式准备/执行与测试组合入口在六引擎的 11 个受支持 curve/assess 组合下比较完整金融摘要，并重复执行
检查状态隔离；这项入口比较由既有离线 golden、费用/账本与取消专项提供独立行为基线。
真实会话在准备完成后分别注入取消和执行失败，验证终态、资源归零、同宿主重跑与新宿主结果一致。
准备记录复用交易日历的日期边界校验，数字不能通过转成字符串绕过校验，反向窗口在准备时拒绝。
新建上下文绑定失败会关闭自己的日志；关闭失败附加到原异常。重复使用既有上下文则在绑定前拒绝，
不能关闭原运行的日志或替换其资源。无效控制回调不得留下部分绑定的资源状态。
`RunControl` 使用活跃取消句柄并保持提交截止点，不能将回调绑定解释为任意指令点可抢占。
工作包进度见 `docs/architecture/V1_EXECUTION_CORE_REFACTOR_PLAN_2026-10-20.md`。

E03 的 `tests/backtest/test_execution_output_transaction.py` 在六引擎的 11 个受支持 curve/assess 组合下，
分别以 NONE/FULL 报告政策运行准备后的计算入口；禁止输出锁、合同写盘、产物发布和绘图，并核对
输出目录没有新增或改写。另验证单股计算返回内存帧、CSV 不拾取旧文件，以及同一次计算可供 CLI
产物和 Web 投影复用，投影前后的完整金融摘要不变。
真实会话在产物暂存后注入投影失败、诊断失败、取消和最终发布失败，核对原异常、失败终态、
暂存清理、资源归零，以及旧 current 指针和旧 generation 可读。READY/current/schema/hash 和
Web lease 失效专项仍独立运行，不能用无输出测试替代。
信号交易段 assess 继续消费 `SegmentAssessmentSource`，实际成交评估消费 `LedgerAssessmentSource`；
E03 保持各模式的金融执行口径，E05 随后完成报告维度与计算政策分离，见下文验证合同。

E04 的 `tests/portfolio/test_account_execution_phases.py` 验证三个真实账户消费者使用相同阶段顺序，
结算先于订单、快照先于下一期决策，八个阶段均可在边界取消；非法日历不能提前释放 T+1 库存，
失败阶段不能生成当日快照。动态目标专项补充不可变目标快照、买入禁止越过卖出阶段、执行中
禁止替换目标、同日幂等和失败买入阶段禁止恢复；既有费用、受阻重试、可卖数量和无未来资金回流
的独立断言保持。估值测试区分严格拒绝与已有缺价回退，不用统一接口改变账户含义。
修改前保存的 16 组离线输出覆盖三个账户路径的五种模式、固定调仓的四种开/收盘买卖组合和
有/无费用，以及动态目标的普通、受阻开盘与缺行情情景；比较完整订单、成交、现金、持仓、净值
和动态目标/意图表，包含行序与 dtype。证据及复现入口位于主执行链计划的 E04 执行记录。

E05 的 `tests/backtest/test_execution_profiles.py` 验证六引擎 11 种旧模式映射、非法模型/报告组合、
政策映射的只读与脱离调用方修改，以及 supported modes/产物类型由政策派生。
真实向量化计算在改变引擎标签和旧 cfg 模式后仍产生逐帧 exact 的输出；三类政策均覆盖完整计算与
仅交易段计算。`tests/runtime/test_run_modes.py` 验证准备后配置中的 engine/mode 变化不能重路由，
`EngineRequest` 的计算政策与准备结果为同一对象，报告口径写入结果 diagnostics。
动态目标评估专项验证投影保留原计算结果，直接复用其成交、持仓和净值，并继续按终端实际标记估算
未平仓交易段。信号与账本评估拒绝错误类型的来源，未来数据与未支持风控的拒绝断言保持。
修改前的 22 组金融对照覆盖全部 11 种引擎/模式及固定调仓和动态订单边界；它们是离线金融行为证据，
不代表全市场性能或正式发布验收。

`tests/backtest/test_engine_registry.py` 用逆序提供的工厂核对公开目录顺序，并验证缺配、多配与重复 ID 的拒绝行为。
`tests/backtest/test_engine_composition_capabilities.py` 将六种内置预设分别以新 id 装配到显式目录，
在同一宿主交替运行两个同名预设，核对各自的账本或槽位产物以及默认目录的隔离。该套件同时核对模式解析、配置
安全检查、最低佣金提示、必需产物、作者能力与示例、Web 参数、固定条件有效性及隔离内存预留
继承相同政策。新 id 未明确加入 Web 产品范围前仍拒绝请求。六引擎的 11 个受支持 curve/assess
组合使用真实离线行情成对计算，只归一化有意改变的 payload engine id，再逐字段、逐帧 exact 比较
包含订单、成交、净值、持仓、目标与意图的完整 payload；不将同政策的新名称比较解释为跨引擎 parity。
准备结果的账户模型即使与 cfg 名称不一致，也必须拒绝将复权合成价格送入现金账户。动态执行覆盖
拒绝非策略目标权重引擎，保持显式配置冲突检查。完整作者门禁、离线 smoke 和性能 quick 仍须运行。

`tests/backtest/test_engine_session_composition.py` 只在装配入口提供含新预设的冻结目录，经标准 SessionRequest、
作者预检、真实离线回测与 generation 发布验证 curve/assess。各请求只解析一次，显式给定执行值则
禁止再次解析；必需文件实际存在且 generation hash 可复算。删除必需意图文件或返回不兼容的执行结果
必须失败，旧 current 与已发布结果仍可读，资源预算归零。现金槽位类别本身不授予再入场能力，缺少
操作声明及工厂不具备声明能力分别在准备与装配边界拒绝。独立解释器验证作者投影不导入引擎目录。
`tests/web/test_strategy_execution_plan.py` 使用同语义新预设验证预留与会话创建共用角色计划、成功与异常
均关闭会话，并在任何会话创建前拒绝版本、模式、角色或会话集合漂移。这里的隔离会话工厂使用测试替身，
不替代 immutable sandbox image 的真实容器安全验收。跨进程值拒绝布尔型版本号及隐式类型转换。

E06 的 `tests/data/test_row_space_ownership.py` 覆盖外部 DataFrame 与作者数组的隔离、可写底层视图拒绝、
只读切片的实际底层字节计数、并发取得同一行空间、真实共享特征执行借用，以及稀疏交易日历目标定位。
相同股票/日期集合和 offsets 但缺行情位置不同的输入必须产生不同节点缓存键并分别计算；
RowSpace 掩码、日历和目标映射变化也必须改变身份。测试保留 float32、NaN、int32/int64、空输入、
映射重复键拒绝，以及清空缓存后既有结果仍可读的独立断言。
因子评价补充同一 RowSpace 不重建身份，以及相同主键但不同资格、可用性和日历的实例拒绝。
批量输入的弱引用测试验证封存后不再持有原始 DataFrame。E06 保存 frame 与封存字节数的决策对照；
E07 移除 frame 适配后只接收字节数，原 600/2048/8192 MiB → 1/5/24 worker 断言保持，
未知、负数、布尔、字符串及浮点字节数不能启动调度。
原始 22 组金融 oracle 继续比较完整产物。固定 20 万行诊断逐阶段记录三次 wall time、
tracemalloc 峰值与采样进程 RSS，保留全部样本；它只描述该固定输入与重复访问，不替代全市场配对性能。

E07 的 `tests/backtest/test_execution_entrypoints.py` 验证 CLI 使用既定 SessionRequest 合同、Web 只解析一次配置、
隔离 descriptor 在实际会话调用期间存活，以及诊断复跑在成功和失败后关闭独立宿主。
旧混合计算入口、重复 session 参数和整批缓存 API 不再导出；测试辅助组合只位于 `tests.support`，
生产代码不得导入。节点缓存测试保留数组只读与容量、不同键并发、失败唤醒、信号重新计算、
预算拒绝后的原缓存留存、清理失败计费与宿主释放；列序、长度和 bool mask 由真实 ColumnStore 验证。
信任检查保留目录、内容 hash、文件大小和 manifest 拒绝，另测试会话后源码复核及动态目标的独立
feature/decision 会话。真实 Docker 隔离需要显式不可变镜像，环境缺失时记录跳过，不能以替身测试代替。
22 组修改前金融 oracle、真实 Web 消费者及完整作者门禁共同验证迁移；完整 CI/release 和真实全市场
性能仍按 E08 与现行协议执行。

E08 集成检查保留 `full_quality_gate --profile full --gate-set all --include-web-build` 的完整范围、
总覆盖率与分组覆盖率门槛、两套 Mypy、前端覆盖率以及零漏洞政策。2026-10-26 的首次依赖审计
发现 4 个固定版本的 47 条漏洞记录；更新到上游修复版本
[certifi 2026.10.19](https://pypi.org/project/certifi/2026.10.19/)、
[filelock 4.2.1](https://pypi.org/project/filelock/4.2.1/)、
[Pillow 13.0.0](https://pypi.org/project/pillow/13.0.0/) 与
[setuptools 84.1.0](https://pypi.org/project/setuptools/84.1.0/) 后，101 个约束依赖的复审为零漏洞，
`pip check` 与 active dependency closure 检查通过。构建系统同步更新 setuptools；不提高 Python
最低版本，也不通过忽略漏洞、移除依赖或降低门槛使检查通过。当前完整集成结果仍以 E08 的最终报告为准。

前端全依赖审计同轮检出 6 个受影响包记录（生产依赖为零）；修复版本固定为 Vite 8.1.6、
Vitest / coverage-v8 4.1.12 和 Happy DOM 21.0.4，继续要求开发及生产依赖所有严重度均为零。
依据上游 [Vitest 公告](https://github.com/advisories/GHSA-qxg6-89mg-rqv8)、
[Happy DOM 公告](https://github.com/advisories/GHSA-834v-8h66-3h79) 与
[Vite 公告](https://github.com/advisories/GHSA-9jrq-w75r-8gcw) 更新版本，未改变两套前端覆盖率配置。
安装时旧 npm 11.5.1 的依赖解析崩溃通过临时 npm 11.21.1 处理，全局 npm 与 Node 不作修改。

E08 的全量回归发现新研究策略公共计算在单股分区中把 `groupby.apply()` 的二维返回值写入单列。
修复仅将五日最高价/最低价改为按原行对齐的 transform，比值、窗口与最少样本数保持。
单股/多股直接价格窗口、乱序与前缀不变性由运行专项检查；20 组旧代码可执行输入的特征与信号
逐项 exact，10 个对应策略的离线 smoke 均有效但无信号，不能将其解释为目标收益或正式绩效通过。
策略清单现在从每个实际 descriptor 汇总模式及能力计数；独立扫描的运行专项与该清单核对，
不通过删掉新策略、跳过单股或维持另一份固定总数使集成检查通过。

验证工具的提速保持原错误、告警与阈值。源码独立性检查以 `real_quick_ratio` 和 `quick_ratio`
上界排除不可能达到原阈值的配对，其余仍以 `SequenceMatcher(..., autojunk=False).ratio()` 精确判定，
保留比较方向、顺序与报告分数。专项覆盖阈值两侧、等于阈值、重复参考复用、家族冲突和不可读源码。
inventory 在同次审计中共用工具入口列表；下一次审计重新读取，策略 descriptor 仍实际加载验证。

公共导出通过 `git cat-file --batch` 读取 `HEAD` 原始 blob，保留单文件读取回退；二进制、空文件、
中文空格路径、缺失 blob、异常响应和工作区未提交内容的隔离由 `tests/release/test_public_full_release.py`
覆盖。公开版 CI 先导出候选，在候选目录中执行依赖安装、公开面审计和完整 smoke；内部源码树
由主工作区 CI 验证。两条工作流与全部 required 门禁均保留。
公开源码包包含 `tools/codex_strategy.py` 和作者入口。公开 smoke 通过该 CLI 运行合成行情，
检查本轮 `summary.json` 的完成状态和 `run_valid`，覆盖 Codex 桌面插件依赖的本地回测入口。
桌面插件的用户入门通过 `tools/update_panel_online.py --mode auto` 更新 TuShare 日线行情。
插件发行测试按 manifest 的技能目录检查元数据和本地引用，保留原有数据准备与策略编写入口。
中文研究技能用指定日期前的量价样本检查选股，用有效运行的实际交易段笔数和胜率检查指标查询。
发布回归从当前提交构建插件和工作区 ZIP，解压安装后使用包内行情读取接口筛选固定日期，
再以包内 CLI 运行离线策略，核对同一运行的版本、区间、交易段笔数和胜率。
`tests/backtest/test_topn_trade_segments_summary.py` 覆盖正负容差边界，并核对持平交易段计入胜率分母。
打包验收在独立安装环境分别发送自然语言请求，核对实际读取的技能路径及可手算的名单和胜率分母。
公开 smoke 同时预览无凭据的更新计划，验证收录了更新入口且预览期间没有写入行情。
回测上下文仅在策略声明板块成分过滤时读取成分文件。缺失成分文件的失败和显式传入缓存的行为由
`tests/data/test_market_timing_board_cache.py` 覆盖。
导出测试还逐项核对 `pyproject.toml` 声明的包目录，覆盖共享量化/因子运行包与通用模板；
生成的私有因子只保留包初始化文件，其余源码和配置由导出规则排除、公开面审计拒绝。

动态目标仓位的特征 prefix 因果性测试自行提供股票名称，并绑定临时行情路径；行情由确定性夹具
注入，不能依赖开发机上的 `stock_basic.csv`。所有前缀、未来价格变更和未提前生成账户目标的断言保留。

常驻宿主回归见 `tests/runtime/test_runtime_host.py` 和 `tests/runtime/test_runtime_resource_budget.py`。
覆盖预留后取消、关闭时释放输入预算、执行缓存清空失败时维持实际占用计费、保留原始回测异常和拒绝同宿主嵌套运行。
`tests/runtime/test_session_request.py` 验证标准会话将同一个 descriptor 交给执行链，计划解析由后续执行承担。
`tests/runtime/test_runtime_reset.py` 覆盖显式进程重置在个别回调失败后继续收尾并保留异常信息。

回测交易日历统一由 `src/backtest/trade_calendar.py` 校验。`tests/backtest/test_backtest_trade_calendar.py` 对列表、
DatetimeIndex、trade_date/cal_date 表验证同一日期合同：不丢弃缺失日、不隐式转换时区或将数字当作
epoch 纳秒，日归一化越过纳秒范围时拒绝而不是溢出到其他年份。普通日历继续排序去重，严格执行
日历则拒绝乱序、重复和超出请求窗口的日期；窗口边界与日历值使用同一校验。
`tests/backtest/test_execution_state_machine.py` 验证异常日历在提交账户阶段前拒绝，固定调仓的既有导入入口
仍由原专项覆盖。合法输入须继续满足账本/调仓回归及固定输入的金融结果 exact；日期校验通过不代表
真实市场样本或正式性能通过。

`tests/backtest/test_backtest_cancellation.py` 使用真实离线输入覆盖六种引擎的 11 个受支持 curve/assess 组合，
在首个执行阶段注入取消，验证下一阶段不再执行、宿主恢复后新请求的金融摘要与全新宿主一致。
同组还覆盖 feature/market/signal 和槽位会计边界、最后一个交易阶段的取消、取消与提交的并发竞争，
以及执行错误与取消并发时原异常及 failed 计数保留。会话取消必须中止本轮 pending generation，
保留先前 current 指针，写入 cancelled 元数据与 run_cancelled 事件；提交开始后的取消被拒绝，
关闭宿主不反转已开始的结果提交。CLI 和结果适配器不得把携带中间结果的 cancelled 元数据当作成功。
这些检查验证协作取消与结果一致性，不证明单个计算内核可抢占或正式容量/性能已经通过。

`tests/runtime/test_runtime_bootstrap_service.py` 使用真实 context builder 与 `**kwargs` 包装器，
核对归一化请求的 run id、输出根、日志目录和缓存身份；同时覆盖自动创建请求的身份和
加载接口对显式 reload_module 的转发。不接受身份参数的注入实现立即拒绝，不能静默生成另一个运行身份。
`tests/runtime/test_run_identity_logging_lifecycle.py` 验证各退出路径继续关闭本轮日志。

同一生命周期专项对日志、控制台、事件、失败元数据、警告汇总和失败 reporter 注入故障，
核对执行失败只发布一次、原异常对象和错误原因保留，并验证完成通知失败不会降级已完成状态。
`tests/backtest/test_backtest_session_metadata.py` 验证发布失败时三个报告通道仍逐项尝试且保留发布异常；
`tests/runtime/test_run_events.py` 验证 `stage_error` 写入失败不替换阶段操作异常。真正的 generation
发布失败和现有 abort/READY/current 校验继续由产物专项覆盖，不能作为通知错误忽略。

公共 smoke fixture 提供本地展示指数；指数放在 sample 根目录，股票 panel 仍只收录 `prices/` 子目录。
离线环境固定指数代码，直接运行动态仓位 CLI 的 fixture 也显式绑定 `LOCAL_DATA_DIR` 并拒绝远端指数读取。
`tests/runtime/test_cli_entrypoints.py` 断言零 AkShare 远端读取；`tests/test_offline_smoke.py` 核对指数与股票
行情值及股票 panel 成员，避免改变股票输入或依赖机器上的行情缓存。

本机 Windows 的 MiniRacer 0.12.4 在中文路径虚拟环境中无法读取 V8 snapshot，独立初始化可原生崩溃。
当前 Windows 依赖下限及 CI 锁版本为 0.14.1，采用内置快照。`tests/tools/test_miniracer_windows_path.py`
把实际安装的包复制到中文路径，在独立子进程验证 V8 初始化、Unicode/对象调用、Intl 和 AkShare 新浪
解码脚本加载；崩溃或超时均失败，不用 mock 替代原生库。历史纯英文路径验证记录保留为历史证据。
直接依赖的环境 marker 与传递依赖同样参与 CI 闭包审计；Windows 专属依赖不强加给其他平台。
控制台在汇总阶段只显示“回测结果汇总”，会话成功返回后才打印“全部任务完成”；摘要异常不能提前宣告完成。

活动策略 owner 和模式总数由 `config/module_inventory.json` 提供；panel 迁移回归逐个加载
descriptor 核对清单及能力计数，避免与另一份固定 owner 总数分叉。历史 Web27 验收集合保持原有边界。

Web Codex 生产请求固定日期、组合引擎、运行模式、适用的槽位/权重/调仓参数、目标和有界轮数。
能力 API 从引擎注册表提供六种组合与 curve/assess/single 三种模式，拒绝不兼容搭配和无关参数。
源码在执行前经过编译、静态风险及依赖合同筛查，真实 canonical `summary.json` 必须完成、包含通过或警告级的审计及有效合同，
并将实际会话配置输出为 `execution_contract`，逐项核对引擎、模式、日期、费用、过滤与适用的组合参数。
动态仓位还核对实际 descriptor 的仓位合同；固定组合核对配置决策与执行产物权重一致，不能以此通过 promotion。
固定配置的说明来源记为 `authoring.method=user_fixed_allocation`，保留同样的源码 hash 和完整说明字段校验。
固定组合和单股的显式代码进入真实回测前，也必须通过本机股票目录的存在性与 ST/北交所准入校验。
组合净值模式目标通过才可安装；交易评估仅接受胜率目标并提供源码/配置下载；单股调试无绩效达标目标，
必须产出有限正净值才标记 `validated`，不能安装或记为组合达标。固定组合总权重必须为 100%，无自动归一化。
缺失或格式错误的证据不放行，回撤与胜率必须为 0-1 的有限数值，布尔值不能作为绩效。金融不变量、未来数据或合同错误
即使收益达标也不能成为合格结果。安装再次核对已回测源码 hash，并复用维护台包/LLM 描述绑定校验。
`tests/web/test_codex_service.py` 验证全部 12 种受支持的引擎/模式搭配的真实离线 canonical 回测、配置安装或模式拒绝，
以及条件固定、无效候选反馈、首次达标停止、单股验证停止、固定组合绕过 SDK、取消和源码变更拒绝安装，
并覆盖 SDK 发送失败、超时、取消、响应归属/格式/大小错误后的进程清理；SDK 响应最多 4 MiB，接收队列有界。
`tests/web/test_codex_routes.py` 验证敏感鉴权、Origin、登录仅限本机及 no-store。真实 SDK 生成需要本机账号
完成官方登录；模拟 SDK 测试不代表真实模型生产验证。提示词使用显式公开作者合同、注册能力业务目录与中性例子，
按所选接口提供 TopN、动态目标仓位或单股参考，不直接注入内部文档和完整参考源码。默认组合仍为 `slot_broker`，所有任务启用费用、排除 ST/北交所，
模型不得在迭代中改变用户选择。静态筛查和进程生命周期管理不构成恶意代码沙箱。

维护状态的 `latest_trade_date` 来自已配置本地 Panel 的 manifest，而非请求截止日期；缺失或不可读时为
`null`。`data_progress` 独立于维护任务计数，包含步骤、已完成/总数、单位与试运行标记；逐日下载阶段还包含
`last_trade_date`（最近完成请求的交易日，可能乱序）与 `downloaded_rows`（累计获取行情条数）。
现有 Panel 的准备只读取 manifest 与 Parquet 元数据，旧历史在合并时分批读取；
并发请求按实际完成顺序报告进度，最终结果按股票与交易日期稳定排序。
下载时显示真实日期数量；增量合并与校验阶段以 `unit=rows` 报告已处理/总行数，其余步骤显示不定进度，只有成功结束才显示更新完成。
首次和增量更新都按交易日调用 TuShare
全市场 `daily`。`tests/web/test_server_panel_online.py` 验证完成顺序、进度、错误与试运行，
`tests/data/test_update_panel_online.py` 验证完整构建、字段与空响应；`tests/web/test_maintenance_service.py` 验证进程执行中可见
进度、超时、发布后的日期刷新与失败状态，`AdminPage.test.ts` 验证轮询显示及成功/失败/试运行行为。
维护状态的 `data_log.stdout/stderr` 是更新子进程实际输出的最近片段，每路限制为 12,000 字节读取范围，
由独立文件读句柄采集以避免影响子进程追加位置。阶段、逐日结果与重试日志立即刷新 stdout；失败写入 stderr，
凭据继续脱敏。Web 日志按纯文本渲染，不执行 HTML；专项测试验证结束前可见输出、截断、追加及失败日志。
逐日完成进度在有效响应与本日分片落盘之后报告。当前 full 复用有效历史查询断点，incremental/repair
重新请求选中日期；当日、未完成或损坏响应不能复用。dry-run 在访问供应商和创建断点前返回计划。
全量与增量均使用小分片和有界分桶排序；缓存与预算的实际覆盖见本页“Panel 更新脚本”。
旧流式 helper 的跨批合并与失败清理回归继续保留；旧日期缓存的清理用例随其实现退役，不作为新入口删除查询断点的承诺。

公开作者合同的 `strategy_design` 统一指标、横截面处理、市场状态与择时的选择原则，不预设指标族、方向、
变换或过滤组合，不在默认提示中注入一组择时投资公式。现有 `timing_selection` 保留引擎/模式与数据限制。
选择依据和适用替代方案写入现有 `description.profile.buy_logic`，无可用替代时说明限制，不新增响应字段。
合同不读取实际行情，数据状态仍为 `not_inspected`；指数/板块择时在动态目标仓位下明确不可用，普通信号
模式须确认所需数据，单股模式不宣称有完整市场截面。本地及 companion plugin 技能遵循相同原则：读取
完整能力地图，按需查看不带投资公式的独立接线，完整公式示例保留用于组合参考与运行回归，不强制预读。
`tests/web/test_codex_disclosure_boundary.py` 覆盖按引擎/模式的限制和未知数据状态，
`tests/web/test_codex_service.py` 覆盖两种生成提示中的完整合同、用户固定要求与既有达标即停循环。
这些属于作者指引回归，不证明真实模型已消除选择偏向；不增加强制对照实验或改变回测有效性、达标标准。
companion 策略 skill 及其骨架按同一 authoring surface 分类，保留完整作者门禁与 full CI，未知路径仍
fail closed。公开合同、普通/原生提示与停止循环回归加入 `llm_authoring_gate`，原有 scaffold、命令及
offline 引擎阶段保持覆盖。

公开任务合同保留完整能力短目录，详细 schema 和接线通过已有能力查询提供；`panel_features` 详情包含
`custom_cross_section` 与显式图 API，`cross_section` 详情提供内置操作 schema。内置操作不构成公式白名单。
普通与动态目标权重 panel 路径声明输入待核实，`single/fixed_rebalance` 明确不支持该完整特征入口。
自有列不依赖额外市场开关、rank/aggregate/passthrough；资格掩码由作者显式使用，不假定 DataFrame
有普通资格列，已有框架资格列保持只读。计算样本过滤后回填原行，保持因果性、阶段输出所有权、图依赖和资源预算。模板
回归实际运行无内置 specs 的自定义横截面，验证完整截面、键行/OHLCV 保持、前缀及输入顺序一致；
公开合同测试覆盖模式限制、未知数据状态、能力目录完整性和两类生成提示的接线，不新增研究达标门槛。

迭代反馈的 `diagnostics_summary` 使用 `src/core/research/diagnostics.py` 的有界数据合同。
`src/backtest/reporting/iteration_observations.py` 生成完整表统计并纳入渐进类型清单；共享作者合同的
`iteration_prompt` 服务普通生成与原生研究。基础观察在会话结果投影阶段统一生成，canonical runner 和
可选诊断报告都读取本轮 `RunResult.diagnostics`；择时计数由 selection 单独拥有，经结果通道传递，
覆盖 curve/assess、无信号和关闭详细产物的情况。具体计数口径见作者反馈参考，
`test_panel_native_selection`、`test_run_modes` 与摘要测试验证采集和传递。
不根据报告中的路径加载其他文件。Web 对新产物和历史持久化反馈重复做
相同白名单投影，剔除未知字段、布尔型数字、非有限数和任意说明文本；观察缺失保持 null，不补零。
指标别名采用 canonical 优先且重复投影稳定：`actual_segment_trade_count -> trade_count`、
`actual_segment_avg_trade_return -> avg_trade_return`、`annualized_return -> annual_return`、`sharpe -> sharpe_ratio`。
canonical 值无效时不回退到可能属于另一口径的旧别名。`performance_analysis_allowed` 仅在回测有效时为 true。
持有跨度优先使用已有持仓日，否则从记录的买卖日期与本轮交易日序列推导，缺失或越界日期不纳入样本；
退出原因只提供具名原因及其他原因的计数。成本基于完整成交表及完整摘要范围，禁止从 head 样本推断总额；
`fee_cost` 使用账本费用，`total_cost` 在费用与滑点均可用时求和，百分比拖累不与金额混用。
`tests/backtest/test_diagnostic_projection_owner.py` 覆盖这些口径与缺失值，`tests/authoring/test_agent_strategy_backtest_tool.py`
覆盖摘要接线，Web 披露边界测试覆盖别名、幂等重投影和脱敏。固定候选、项目会话和异步工具的回归还核对每次新回测只评估一次，任务状态与反馈使用同一结论。普通/原生循环回归同时覆盖无效修复、有效未达标
反馈、固定条件、同一策略与达标立即停止；这些工程用例不启动真实模型生产。

待实施的 Web 策略隔离验证见
[Codex Web P0–P7 执行计划](../architecture/CODEX_WEB_STRATEGY_ISOLATION_EXECUTION_PLAN_2026-10-12.md)
（`IMPLEMENTING / M1_BASIC_CLOSED_LOOP_PASS`）。基础隔离预览与真实 SDK 闭环已实施，实际证据与尚未覆盖的能力见该计划第 10–14 节；普通账号新建/重跑仍关闭，已有合格任务仅允许本人保存。
后续实施的验收必须分别提供真实沙箱、源码/凭据不可达、跨用户权限、候选加载与所有回调隔离、
保存后重跑及取消发布竞态的证据；模型反馈和用户结果只返回经筛选的业务字段。
金融 exact、因果性、完整作者门禁及 required CI 保持独立，不由静态筛查、mock SDK、进程超时或
quick 性能诊断替代；正式性能与资源证据缺失时保留待验状态。历史 L21 通过或当时的临时精简节奏
不自动适用于本次隔离改造，具体阶段依赖、文件落点与通过条件由该执行计划维护。

接续证据见该计划第 11 节：原锁定依赖闭包与标准类型配置已在独立环境通过；协议 v2 的分块传输、
真实故障回收和四个基础引擎的 curve/assess 金融 payload exact 分别留存证据。
资源采样包含宿主进程树与容器 cgroup，峰值之和仅是观测上界，不能当精确总峰值或正式非回退证明。
隔离入口的行为探针必须检查实际编译图；未来引用、schema/信号/排序值和列归属错误不得只作 warning。
P0 冻结副本复现的 broker golden 数量失败仍属于 P7 发布阻断，不能修改 expected 或跳过来宣布通过。
P5 保存后重跑还需完整进程与资源证据；低于最低 worker/container/parent 预留的失败登记为资源待验，
不能 monkeypatch 物理可用内存或降低保护门槛。Windows 未能创建 symlink 的用例不能计作链接攻击通过。

P6 原生工具实施与证据见计划第 14 节：保持 SDK/CLI 0.160.0，业务命名空间仅直接调用且宿主执行关闭。
长实验/回测提交后端作业，不阻塞 SDK 请求读取线程；工具与作业校验任务/用户/租约/revision，预算原子预留，
重复调用返回同一作业。取消、断联、未知结果或清理未确认均不得发布；微型常量工具成功不替代真实研究闭环。
P7 新增托管认证验收：本机操作者 OAuth 不作为商业/托管上线凭据；服务端 API 认证或已获准的用户授权路径
须另行验证模型、工具、令牌更新/撤销、配额和租户隔离，未完成时禁止托管上线。
原生工具与跨进程恢复已有真实 SDK 证据；完整生成/实验/回测/保存和运行中取消首次实测因实际可用内存
不足 2 GiB 被拒绝，保留失败报告，不能计为跳过或通过。`--codex-native-sdk` 显式运行真实用例，
仍须不可变 `--strategy-sandbox-image`，不得 mock 资源准入。当前 hosted/未知部署模式拒绝模型任务。
释放内存后，基础原生闭环、无效/未达标修复和真实取消分别通过；另有跨进程恢复、运行中追问确认与
实验 EOF 回收证据。后续补强的五项统一复验曾因内存回落出现四项准入失败；再次释放内存后，
`p6p7_resume_1.xml/.log` 五项同源码通过，最低 2 GiB 保护不变，历史失败保留。
追加输入使用持久有界队列并等待 SDK 确认；实际保存与保存意图分离，始终保留合格/清理/终态条件。
当前目标为团队内部 Web 使用本机 Codex，保留 Python SDK；团队身份不替代凭据适用性证据，
成员 principal、归属、令牌更新/撤销、配额和实际模型链仍需 P7 验证。
当前个人 Plus/Pro 登录不等同工作区自动化身份；新增三项真实对抗提示用例首次因资源不足未执行，
保留 `p6_adversarial_1` 失败证据，不计为隔离安全通过。
`tests/portfolio/test_broker_order_execution.py` 增加多股票手续费与现金缓冲/总敞口/单股硬限额组合，
配合既有 `test_panel_native_portfolio_parity.py` 的完整成交、现金、持仓、净值 golden，约束名义分配与实际付款上限。
历史基线中的分配倒置被修复，不能修改 golden 或在正式旧/新比较中隐去该差异。
P7 完整门禁曾在原生研究依赖环处停止，当时通过注入运行时回调解除依赖环。依赖图审计和 103 项编排及路由回归通过。
当前任务生命周期见[模块所有权](../architecture/MODULE_OWNERSHIP.md)。
项目模式回归模拟终态提交前的取消和租约更换，核对结束活动与终态一致、旧任务无法写入新租约。
对话绑定回归在写入对话后模拟异常，核对任务关联和对话记录一起回滚。
固定组合回测专项在两种模式下核对单次执行、共享结果字段和候选产物哈希，并核对项目模式先进行内存准入。
队列专项覆盖并发准入、槽位回收和等待重启期间拒绝新租约。

```powershell
python -m pytest tests/web/test_codex_service.py tests/web/test_codex_project_service.py tests/web/test_codex_research_runtime.py tests/web/test_codex_run_deletion.py tests/web/library/test_library_queue_runtime.py -q
```

完整复验 `p7_full_2` 的工作树身份稳定，3890 passed / 8 failed / 6 skipped / 70 deselected；
全局 combined coverage 为 81.13%，但分组 coverage 与后续阶段尚未执行，不能据此声称覆盖率门禁通过。
后续修复将通用日期归约移到 `core.numerics.date_reduction`，保留原金融算法与独立数值对照；类型合同仍精确核对全部 66 文件。
常驻 worker 的原真实进程/导出测试使用部署方路径与哈希登记受控 fixture，不恢复任意路径自动可信行为。
外置部署登记必须为绝对配置路径、严格 schema、有界大小且无重复来源；hash 变化、未登记路径仍拒绝。
公共作者 API 与 Docker 传输故障注入见 `tests/authoring/test_strategy_isolation_public.py`、
`tests/authoring/test_strategy_isolation_transport.py`；原生实验进程故障见 `tests/web/test_codex_native_tools.py`。
这些 unit 合同用于工程覆盖率，不能替代真实模型/容器部署证据；所有原 coverage 分组棘轮保持不变。
第三轮 `p7_full_3` 工作树稳定，3949 passed / 7 skipped / 70 deselected、combined 82.04%；
配置组 branch 与 Web 组 statement 仍略低于原门槛，完整门禁因此失败。补测数字归约双路径、恢复/清理归属、
候选完整性和错误脱敏后，须重新采集正式分组覆盖率，不能直接将局部通过写成 full 通过。
`p7_selected_diagnostics.json` 的 perf/hotpath quick 和固定日期 Top10 均通过；修订后真实模型套件
`p6_current_source_1` 的首项仍因实际 929,366,016 bytes 可用内存不足原定 2 GiB 而停止，其余未运行。
页面当前区分个人产物与历史可信安装，支持本人产物重跑和仅文本的追问/继续；SDK 会话标识仍不公开。
`p6_ui_actions_final.log` 16 项通过，含访问身份变化后的延迟响应隔离；保存、revision 竞争与恢复绑定的
59 项定向回归通过、1 项文件 symlink 权限待验。新三层 Windows junction 测试拒绝实际目录越界。
`p7_real_sandbox_security_retry` 八项真实 Docker 边界与资源/清理复验通过；完整门禁与真实模型仍须使用最终源码继续收口。
第五轮 `p7_full_5` 工作树稳定，3969 passed / 11 skipped / 70 deselected、combined 82.13%；
仅 Web statement 81.424782% 未达到原 81.9% 阈值。固定协议子进程的真实管道补测和任务提交合同补测已通过，
合并覆盖数据仅用于诊断，不替代下一轮完整门禁。资源 skip、模型待验及原阈值均保留。
第六轮 `p7_full_6` 正式重新采集：3985 passed / 7 skipped / 70 deselected、combined 82.47%，
全部分组达到原阈值，Web statement 82.65%，两套类型检查通过。前端依赖审计随后阻断整轮；
Vue 3.5.44 与 source-map-js 1.2.2 修复后重新审计为零漏洞，但后续分项或局部重跑不能改写原整轮 failed。
`p7_remaining_steps` 保存依赖修复后的九个原标准步骤及稳定身份：前端 281 测试、全源码 coverage、构建与
bundle、默认 perf/hotpath 均通过；外部证据组 60 项 skip 保留。该报告明确 `full_gate=false`，不替代
最终统一 full/all 报告，也不覆盖 Web27、隔离端到端性能或当前源码真实模型套件。
第七轮 `p7_full_7` 本地 full/all（含 Web build）33 步骤通过且身份稳定；Python 3981 passed / 11 skipped，
combined 82.30%，Web statement 82.02%，全部分组、两套类型、前端 281 测试及全源码 coverage、零漏洞、
构建和默认 perf/hotpath 通过。资源/文件 symlink skip 与外部证据组的 60 项 skip 继续保留，不能作为真实
模型或部署验收。后续只追加 Markdown 记录时，单独核对非文档身份并跑文档合同，原完整报告保持不变。

Web 批量任务的并发验证必须同时检查任务租约、进程超时/取消、结果发布 owner 和金融结果
exact。外层 worker 默认有界，单次回测内部线程默认保持 1；任何提高并发度的部署参数都必须
以固定输入的配对测量为依据，不能把 quick smoke 当作真实性能非回退证据。

`tests/web/library/test_library_queue_runtime.py` 覆盖跨 owner 的原子容量/槽位限制、维护互斥、取消禁止发布、
租约失效和结果顺序；`tests/web/library/test_library_worker_process.py` 使用独立离线输入及策略输出目录，
验证两个请求的真实并行及结果隔离、进程复用、两段导出与原有顺序入口的金融产物 exact，以及取消、
超时、父进程 EOF 对所属进程树的清理；另在父进程完全不轮询 worker 的情况下验证租约过期或取消
会由 worker 自行终止整个进程树。逐策略回收测试验证旧进程退出后才启动下一进程、结果顺序、槽位
释放及净值/交易/持仓产物 exact。小 fixture 通过不等于正式 Web27 配对验收完成。

缓存与终态并发回归在管理检查期间切换当前代、在失败发布期间重新激活同一代，并在 worker 回收后、
SQLite 写入终态前提交取消。用 `test_cache_generation.py`、`test_library_task_publication.py` 和
`test_library_queue_runtime.py` 核对报告读代、当前指针、SQLite 终态与活动 worker 数。
同组验证激活尝试由当前指针提供、未激活尝试按当前代绑定、摘除指针后仍可查最近尝试，以及队列按 task id 查询。

策略库的默认串行 6 GiB 预算以真实长窗峰值测量为依据；`test_library_queue_runtime.py` 还验证
Windows commit 与物理启动余量必须同时满足、跨槽位原子预留以及未知 commit 的完整物理预算回退。
`tests/web/test_worker_memory.py` 验证 commit 查询失败保持未知，不能当作零或无限容量。
`test_library_worker_contract.py` 验证低 RSS 的已换出私有内存、短时历史峰值和持续系统压力仍触发
保护；真实 worker fixture 同时核对结果附带的内存限额和进程峰值。页面文件的使用不豁免进程预算。

同一 `RunResult` 的净值、交易和持仓投影可在首次 Web 导出与正式缓存发布间复用；输出 schema、
原子发布、generation 校验及持仓快照的资金参数口径不变。`tests/web/test_web_exporter.py` 覆盖两段产物
一致、不同结果/参数与同名构建器隔离、嵌套与并发上下文隔离，以及正常/异常发布后释放。
真实性能比较必须使用相同依赖、输入和资源预算，计入完整 `_run_single()` 的导出、CSV 和发布；
额外金融 oracle 采集应单独计时，不能把它的耗时当作产品收益。

通用 JSON 整块投影在 `tests/web/test_web_exporter.py` 核对混合数字的既有 dtype 提升、uint64 大整数、
float32/负零/非有限值、nullable 字段、时区及 NumPy 日期、空表、重复列与自定义 DataFrame 行行为；
输入不能被改写，不以不同 dtype 的 `itertuples` 值替代原有 `iterrows` 口径。
`tests/web/library/test_strategy_library_catalog.py` 用同一条历史净值曲线核对目录、详情及指标 API 的全周期年化收益，覆盖缺失和过时的年化字段、回测截止日以及重新加载缓存。
策略目录与结果摘要的实现归 `web.domains.library`。回归核对摘要字段裁剪、
详情读取的一致版本和任务租约对结果发布的约束。
`web.domains.library.results` 从已选择的快照读取结果和基准，发布流程通过  `web.library.benchmark` 准备基准。
报告入口使用同一快照收集详情、指标和分析，再交由 `web.domains.library.report_views` 渲染。
策略对比在每个选定版本读取一次净值，曲线与评分共用此次读取。首个观测点只提供净值水平，共同收益日期从各策略的第二个有效观测点起取交集。
`tests/web/library/test_library_insights_regressions.py` 覆盖读取次数、错开起始日期、评分失败时返回曲线，以及当前版本切换后按原版本重试。
`tests/web/library/test_library_reports.py` 在读取详情和生成报告之间发布第二份结果，核对固定版本的净值、持仓、交易、复盘和报告，并检查旧版本清理后的 409 响应。前端 `StrategyDetailPage.test.ts` 核对详情加载后有新版本发布时，延迟加载与报告仍绑定已打开的版本，刷新后切换到最新结果。
`tests/web/test_cache_generation.py` 以弱引用验证进入 staging 前非 meta source 校验对象已释放，
同时覆盖激活/非激活发布及 source/staging 失败时的 current/latest 指针不变；不得删除任何后续校验。
配对输入还应冻结策略择时与展示用的指数数据，记录 SHA 和绑定路径，未登记的网络 fallback 应使样本
失败。Web 语义摘要默认范围不含市场状态，完整产物一致性需要另核对注册的 `market_state.json`。

`web/library/worker_contract.py` 定义 version 1 的 setup/job/shutdown/result 类型合同。发送与接收均验证
版本、严格字段、日期窗口、正整数预算与非负有限耗时；日期 override 可只含 start 或 end，preflight
窗口必须完整。重复 JSON 键、未知字段/版本、NaN/Infinity 和错误结果状态会被拒绝。父进程以 task/job/name
核对结果归属，子进程拒绝重放 job；`tests/web/library/test_library_worker_contract.py` 覆盖这些边界以及公共租约
binding 的同 owner 附着、失效和错误 owner 拒绝。worker 句柄、工厂及合同模块纳入 progressive Mypy。
worker 的独立租约检查还覆盖已完成、取消、过期、owner 变化及任务缺失，检查前后的数据库行完全
一致，避免子进程自行续约或更改父任务状态。

Web 配对性能采集在隔离 worker 内启用 profile，warmup 后清空阶段及边界计数。汇总保留 pair 位置，
阶段缺失或非法值记录 null；带 `sample_order` 的报告必须具有正确 side、唯一且对齐的 pair_index。
比较按 owner/case 输出 `performance.stage_analysis`；重叠的内核和导出/发布边界耗时不可相加。
`architecture_decision` 的 BLOCK/DEFER/ACCEPT 由原有 exact、总耗时/内存门槛及阶段证据完整性决定，
阶段增长只列为调查优先级，不增加或放宽原有性能阈值。`--require-architecture-evidence` 在 DEFER 时
返回 2。`tests/tools/test_rewrite_acceptance_capture.py` 和 `tests/tools/test_rewrite_acceptance_compare.py` 覆盖实际
边界计时、warmup 排除、缺测位置、错序样本和决策；旧报告与 quick 都不能替代当前正式 Web 证据。

2026-10-27 起，正式协议必须覆盖当前全部 29 个 owner，包括新增的 recovery 和 target_weight reference。
`build_web27_protocol` 保留现有命令入口，生成 `web29_protocol.json`；缺 owner、缺独立旧版 oracle、
两侧语义配置/有效日期不一致均拒绝。修复前基线从独立 Git commit 及已经保存的原策略源码核验恢复，
两侧保留相同的其他工作区变更；旧 R0 源码及输入保持只读。完整源码闭包、配置、全量 panel、股票池、
日历和指数输入均冻结 SHA，测量中禁用网络 fallback，采样前后验证源码闭包。

用户于 2026-10-27 明确停止本轮性能验收，改用独立的 `--final-returns-only` 精简范围。
该模式仍要求全部 29 个 owner、两侧独立冻结源码与相同配置/日期/输入，以正式 Web execution/session/engine
链路回测；仅关闭输出导出和缓存发布。最终累计收益率按 `CurveMetrics.final_net_value - 1.0` 比较，
使用精确数值相等，不舍入、不设误差容限。缺值、非有限值、失败或资源推迟使报告不完整，不能补零。
`--reuse-runs` 可复用合同完全相同且 source/config/import identity、协议 SHA、金融 payload digest 均有效的
已完成配对回测；同侧所有已完成金融 payload 的最终净值须稳定一致。缺项仅各回测一次，无预热、
无重复配对、无性能采样。同一精简报告可续跑：先核验已完成侧的独立 worker 产物、源码/配置身份、
协议及最终收益率，再只补未完成侧。Arrow 解码采用单线程以减少临时缓冲区，不改变输入行列或计算公式。
Windows 精简验收子进程另设 1 GiB 驻留工作集上限，完整计算可由系统分页；这只限制物理驻留，
不截断数据或数组，不作为性能证据。启动、系统余量及超时保护继续有效。
报告显式记录 `scope=final_cumulative_return_only`、
`performance_evaluated=false`、`full_financial_equivalence_evaluated=false`；29/29 一致才返回 PASS/0，
任何不一致返回 FAIL/1，缺项返回 INCONCLUSIVE/2。该模式拒绝架构验收标志及 owner 子集，
不改变下面的正式性能门槛或 required CI。专项回归见 `tests/web/test_web_final_returns_acceptance.py`。
策略生产继续暂停。

G2 每个 owner 的 COLD/WARM 各至少 3 对交错样本；有噪声或矛盾时允许该场景补足到 7 对，必须保留
全部初始样本。报告明确记录逐 owner/case 的样本数，不能截取较快样本、缩小日期/股票池、用均值掩盖
单项回退，或把 financial-only 样本充作性能证据。产品调用耗时、端到端耗时、进程树峰值工作集及私有
内存的候选中位数均不得大于基线；原正式 G3 的 15 对要求不变。WARM 预热后清除本 owner 计划及节点
结果缓存，保留热数据/JIT。缺产物不能由观察器补建成成功。

启动可用内存至少 4.5 GiB、运行中系统余量至少 2 GiB、单样本超时 240 秒的保护保持启用。
资源不足时暂停队列，未采样场景保持不完整；推迟/中止尝试移入独立 `resource_attempts`，有效配对原样保留，
同一协议续跑时只重新尝试资源推迟项。资源推迟不得计为 no_signal、零耗时或性能回退，也不得声称验收通过。

观测器每轮只遍历进程树一次并读取一次原始 `psutil.memory_full_info().uss`，RSS/工作集使用同一快照
已有字段，避免为工作集重复扫描 USS；20ms 轮询休眠、指标定义和全部门槛不变。观察器 CPU/墙钟开销
另记在原始样本中，不从产品耗时中扣除。测量实现源码也单独冻结并在采集前后核验 SHA。
观测实现修复后使用 `build_web27_protocol --reuse-contract <原完整协议> --output-dir <新目录>` 建立新批次，
逐字段保留原配置、日期、输入、源码和门槛，不重新按“最新日期”解析窗口；旧批次及全部原始尝试保留。

真实配对协议可通过 `additional_frozen_indices` 登记指数的 code/path/SHA；文件必须位于绑定股票
panel 的数据目录内。采集器在父进程和 worker 中校验指数，禁止远端 provider/socket fallback，
即使产品捕获了网络异常，样本也判失败。两侧使用同一份已记录 SHA 的金融 oracle；完整产品调用
及导出/发布结束后，worker 与资源观察器握手冻结耗时和峰值，再计算金融摘要，oracle 不混入性能。
Web 独立导出重定向到样本目录，冻结基线与线上产物不受回放写入。每个原始样本另存 `sample.json`，
中断后的已采集事实可保留；未测完的集合不能发布 PASS。相关故障注入在同一 capture 专项中。
若选定源码已实施部署准入，样本副本只允许从该源码树原部署清单中相同路径/SHA 的条目重定位；
不自动信任未登记或已修改的源码。内存可用量未知时也拒绝启动，不能把测量失败当成余量充足。

个人策略首次并发保存时，Windows 可能在目录创建期间交替返回普通路径与 `\\?\` 扩展路径。
存储边界使用目录文件身份核对等价路径，仍拒绝部署目录内部存储与 owner/strategy/revision 链接越界。
`tests/web/test_strategy_artifact_store.py` 覆盖等价路径、部署目录拒绝与真实目录链接的隔离边界。

Web 索引浏览的详情读取区分回测结果与策略定义。已登记但没有可用 generation 的策略可返回
`view: "definition"`：仅保留当前规则与配置，`result` 为空且绩效标量为空；未知策略保持 404。
定义视图不回退读取旧缓存、不触发结果计算，也不改变 generation 的 manifest/READY 校验。
相应 API、数据空态和按需加载验证由 `tests/web/library/test_strategy_library_catalog.py` 及前端目录/详情测试覆盖。

Web 策略测试按 `strategy_library/published/*/config.ini` 动态发现发布条目，并读取该配置实际绑定的源码。统一目录审计校验模块存在、描述哈希和重复源码，冻结的旧双库基线留在历史验收流程。
`tests/support/web_strategy_inventory.py` 要求每个配置解析到统一库中声明 `Strategy` 类的源码。
缺源码、无效配置、越界路径及重复发布名称均使验证失败。历史迁移对照从受审计的
`config/web_strategy_drift_baseline.json` 读取冻结清单，仅在历史协议验收时要求完整的冻结名单；
新增原生策略不要求存在同名旧源码，自动进入 `tests/strategies/test_publication_product_panel_contract.py` 的
无状态、键/行序/OHLCV 和信号合同检查，并纳入作者门禁。全 V1 运行时验证动态覆盖全部已安装 Web
策略及独立示例策略，既有模式与能力数量作为最低覆盖要求。`strategy_library/generated/web_<32位会话ID>.py`
是 Web 生产过程的可变草稿，可包含失败轮次，由对应任务的真实回测验证；安装后按独立本地 owner 进入完整回归，
不以草稿副本的存在或有效性决定已安装版本是否受检。`target_weight` 继续使用专用决策/账本合同。
`tests/web/test_web_strategy_inventory.py` 用临时目录验证持续新增、旧 owner 缺失及无效配置不会绕过检查。
独立性阈值继续使用 0.92。采用原 Web 源码后，`codex_2021_now_intraday_repair_reclaim_3x2` 和 `codex_2021_now_trend_pullback_reentry_3x2` 同组参评时仍会触发 `strategy_cluster_variant`。已有条目的发布与收益记录不会赋予新策略独立性资格。

前端发布以 `dist/.vite/manifest.json` 的原子替换为提交点：类型检查、Vite 构建和完整依赖文件校验
均在 staging 完成，资源先发布，入口最后切换；失败保留当前版本，旧哈希资源供已打开页面继续使用。
`npm --prefix web/frontend run test:build` 覆盖缺失 CSS/依赖、越界路径、不可变资源冲突、失败构建、
旧组件保留和并发锁，并接入 required `test:unit`。Nginx 缺失资源回源与 404 的 `no-store` 必须在
实际反代上验证；本地构建成功不代表公网发布成功。生产变更后核对 manifest 所有资源的 HTTP 状态与
SHA-256，并用真实浏览器确认首页和 `/codex` 挂载，无资源失败或未处理的脚本异常。

旧视觉设计原型退役时，同步移除源码 `public/prototypes/`、当前 `dist/prototypes/` 和部署静态副本；
发布器保留旧文件，单独重新构建不会使旧原型自动下线。公网验证原型选择页、三套 HTML 与专用 JS/CSS
全部返回 404，同时正式策略库和持仓规则教学页返回 200，并核对当前入口和资源未被改写。

策略生产集中设置表单的交互回归由 `web/frontend/src/features/codex/CodexPage.test.ts` 与
`CodexRunCard.test.ts` 覆盖：有历史或进行中任务时仍默认新建、轮询保持草稿、历史记录显式切换、全部生产设置归属同一表单、运行模式与组合方式置于默认折叠的高级设置、结果上方的固定条件与条件复用、嵌套折叠区域内无效参数展开后阻止提交、
模型真实名称、GPT-5.6-Sol 显式默认值、Astra 禁选与提交拦截、新建及复用模型处理、账号缺少模型时阻止提交，
百分数按既有小数单位发送、直接提交生产任务不依赖讨论接口、历史轮次在轮询期间保持选择、
目标差距按百分点显示、回撤按绝对值对照上限，以及结果/日志/运行配置页签的键盘与配置下载行为。
有效回测预算默认 20 次、最大 40 次；前端覆盖边界提交、超限阻止提交与新建重置，
`tests/web/test_codex_service.py` 覆盖服务端默认、边界与超限拒绝。`tests/web/test_codex_routes.py`
验证配置接口鉴权、no-store 及仅返回配置，旧源码接口返回 404，前端不提供源码查看或下载。
同一后端路由测试还覆盖访问令牌可访问策略服务、不能通过任何令牌头访问后台；管理令牌保留管理权限。
`tests/web/test_server_runtime.py` 验证访问令牌独立长度配置，`access-auth.test.ts` 验证两种令牌分别存储、
请求头隔离及策略服务读写和删除操作使用访问令牌。
无效轮次即使携带达标标记也不得展示绩效、达标样式或安装入口；组合回测的末轮必须有效且达标才可安装，
单股和评估模式不进入策略库。浏览器还需核对所有设置均位于主工作区内且原生归属同一表单、固定条件默认折叠、
嵌套折叠区域展开后的校验焦点、窄屏与深色显示。集中设置版浏览器证据保存到 `output/tools/strategy_settings_release_20261015/`；
模拟 API 的界面验证不替代真实策略回测，required 全量前端验收继续保留。
默认新建策略、轮询保持草稿、模式与组合方式收入高级设置的桌面/手机浏览器证据保存到
`output/tools/production_default_new_20261016/`。
模型选择版的回归、构建、入口备份和公网验证保存在 `output/tools/strategy_models_release_20261015/`；浏览器需确认原生下拉选项禁用状态、灰色显示、真实名称及默认模型提交值。
此前持仓规则演示的两栏布局在 1440×900、1366×768、1024×768 及较短桌面视口中逐步测量：外层弹窗、
iframe、完整 SVG、播放按钮和进度条均在视口内，文档与右侧说明无纵向溢出；不得仅隐藏超出部分。
手机端验证动画与文字说明切换、动画和播放控件一屏可见，并保留主题同步、Escape、关闭后焦点与页面滚动恢复。
三种规则的全部步骤对照改动前快照，检查信号日期、实际持仓、目标、买卖与现金数值及面积比例；
布局调整不能改变教学交易语义。发布后除 manifest 资源外，还需逐一校验 `portfolio-rules/` 的 HTML、CSS 和 JS
公网内容与缓存头；源码快照、浏览器及发布证据位于 `output/tools/portfolio_demo_layout_release_20261015/`。
两日候选与卖出信号版需额外逐步核对：前日取真实前一交易日（含跨周末），开盘时不显示今日收盘候选，
当日计划与次日执行的股票和槽位一致；回退、拖动及乱序跳转不能把上一动画帧误作前一交易日。
卖出信号须区分待执行、成交中、跌停未成交和已成交，不得提前出现；后续日期清空当日卖出列表，旧成交明确标为历史。
新增列表与资产画布、播放控件均需在桌面、较矮窗口和手机一屏完整显示，并继续对照原有全部金融事实与面积比例。
该版的源码快照、逐步列表断言、浏览器截图及发布/回滚证据位于 `output/tools/portfolio_signal_lists_release_20261015/`。
动画视觉优化版默认显示固定槽位/股票、金额色条、资金流向和章节导航，长说明及完整卖出列表移入“详细规则”。
需对照改动前的全部 52 步金融事实，核对持仓、现金、目标和信号归属及色条面积比例；文案与布局变化不能改变教学数据。
逐步检查桌面、矮窗口与手机中的文字实际尺寸、标签重叠、SVG 边界、候选溢出与播放控件位置。
交互需覆盖章节跳转、回退、拖动、播放暂停、重播、展开说明自动暂停、Escape 分层关闭、亮暗主题与减少动态效果偏好。
源码快照、金融对照与浏览器证据保存到 `output/tools/portfolio_visual_20261015/`；本地验证不代表公网发布。
信号到持仓的连接动画需逐笔检查：股票名称从对应信号进入正确槽位，信号到达后才开始金额转移，随后显示成交反馈。
买入计划只进入待买状态；受阻卖出保留股票且不增加现金。移动过程需核对资金守恒、独立槽位的现金/股票转换、
共享现金与股票的增减一致、移动标签边界及暂停/继续、回看跳转、减少动态效果行为；全部稳定步骤继续对照原金融快照。
该轮源码快照、逐帧采样与发布证据保存到 `output/tools/portfolio_trade_flow_20261015/`，交互 fixture 与真实后端加载分别记录。
买卖连线需检查暂停、成交及减少动态效果时仍可见，箭头连接正确的信号、持仓与现金：买入由现金指向股票，卖出反向。
待买计划使用虚线，受阻卖出保留停止叉号且不显示资金转移线；移动金额标记只在成交阶段出现。
持续连线的亮暗主题、桌面/手机边界与方向断言，以及发布/回滚证据保存到 `output/tools/portfolio_connectors_20261015/`。
此前策略生产面板发布已升级 Vue 与 `source-map-js` 的修复版本；集中设置版继续保留这些版本，完整依赖与生产依赖均须通过零漏洞预算，
重新运行前端全量单测、两套覆盖率、类型检查、构建与 bundle 审计。发布入口备份、依赖审计、
公网资源哈希核对和上线后的浏览器证据保存到 `output/tools/strategy_settings_release_20261015/`；此前版本的发布证据保留于 `output/tools/strategy_workbench_release_20261014/`。

生产记录删除通过 `DELETE /api/codex/runs/<task_id>` 执行，需保持管理鉴权（`401`）和任务状态检查：
运行中或停止中的记录返回 `409`，须先取消并等待结束；缺失或已删除记录返回 `404`。终态记录删除
后必须持续从列表与详情读取中隐藏，不能删除已安装策略、缓存或源码文件，活跃缓存导出继续由任务中心跟踪。
`tests/web/test_codex_routes.py`、`tests/web/test_codex_service.py` 与 `CodexPage.test.ts` 的定向回归
需覆盖删除确认、失败保留、删除当前记录后的选择切换、持久隐藏及旧轮询响应不能恢复已删除记录。
使用与浏览器范围见 `web/frontend/README.md`“策略生产面板”；本轮浏览器证据保存到
`output/tools/production_record_delete_20261014/`，模拟响应不替代后端持久性与授权边界验证。

缓存导出进度必须绑定提交时返回的固定 task ID；全局任务中心与策略生产页查询同一任务，路由切换
继续跟踪，同标签页刷新从 `sessionStorage` 恢复 ID，再以 GET 读取后端已有 SQLite 任务，不能重新
提交或把其他任务的结果归到本次导出。阶段、耗时与完成计数来自任务响应，单策略运行中不虚构内部百分比。
只有完整的策略计数和逐策略成功结果才能显示完成；合法 `no_signal` 可完成，失败、取消、记录缺失、
ID 不匹配或结果不完整都不得显示导出成功。查询失败须显示同步错误并支持重试，`404` 保持记录不可用。
多个导出并行时，较新任务结束不能掩盖仍在运行的任务；记录裁剪须保留全部活跃任务及近期重新导出的
映射。历史详情刷新必须查询原任务 ID，并隔离取消、过期响应和新导出的状态。
定向入口为 `cacheExportStore.test.ts`、`CodexPage.test.ts`、`CacheExportTaskPanel.test.ts`、
`cacheExportTask.test.ts` 和 `TaskCenterDrawer.test.ts`；命令与浏览器复现范围见
`web/frontend/README.md`“策略生产面板”，required 全量 `test:unit` 继续保留。
本轮浏览器证据写入 `output/tools/cache_export_progress_20261014/`，模拟 API 的界面证据不能代替
真实任务持久化、回测结果或缓存发布完整性的验证。

管理后台的前端回归入口为 `AdminPage.test.ts` 与 `StrategyManagementPanel.test.ts`，需保持首次状态读取
完成前禁用操作、认证失败展示令牌入口、任务运行时操作互斥，以及失败或取消不显示完成进度的合同。
浏览器验收检查 `/admin` 亮暗主题和窄屏布局、长日志滚动、默认收起的上传表单、运行或失败时展开的
更新控制台，以及版本更新、策略重命名和删除弹窗的焦点圈定、Esc 与焦点恢复。
可复现方法见 `web/frontend/README.md`“管理后台”；本轮脚本、报告和截图位于
`output/tools/admin_redesign_20261014/`。模拟 API 只构成界面证据，不证明真实维护或策略安装成功；
真实生产管理接口的 `401` 必须通过正常管理令牌认证处理，不得绕过认证取得视觉通过结果。

版本更新的自动重启需显式启用 `WEB_GITHUB_UPDATE_AUTO_RESTART=1`，并验证当前进程是 systemd
直接启动的主进程；默认与未受支持的部署保持手动重启。`repository.automatic_restart` 表示当前能力，
成功快进且 HEAD 改变后才可产生 `restart_scheduled`。维护结果和结束状态必须先持久化，才允许触发
SIGTERM；更新失败、版本未变、取消、租约丢失或结束状态保存失败均不得触发。等待重启时所有写请求
返回 503 与 `Retry-After`，GET 状态与原认证边界继续有效。回归入口为
`tests/web/test_repository_restart.py`、`test_maintenance_service.py` 及 `AdminPage.test.ts`。
前端仅在当前 `instance_id` 与结果中的 `restart_instance_id` 不同，且当前 revision 与更新结果一致时，
显示自动重启完成；失败、取消、运行中的任务均不得显示重启成功。
新任务还需在 SQLite 入队事务内复核同一进程的重启屏障，阻止已经通过 HTTP 前置检查的请求在
维护任务结束后抢先创建 worker；完成状态持久化和既有任务结果读取不受该屏障阻断。

策略内存回归保持原有进程树 RSS 保护及固定回测条件：任务文件和初始提示提供实际预算，80% 峰值
建议仅用于留余量，不增加有效性门槛。`tests/web/test_codex_service.py` 覆盖结构化 `memory_repair`
经任务命令、summary 和恢复会话传递，同源码同预算不启动重复 worker，来源轮次保留且峰值标注复用。
页面区分“内存超限”和“重复已跳过”，无效结果不展示绩效。模板测试检查浅拷贝输入共享、原始行情
不变和非零索引对齐，现有完整作者门禁继续覆盖共享图、信号因果性与离线引擎链。
项目会话使用独立 `agent_memory_budget`，包含诊断子进程；最近启动的采样峰值记录在
`agent_memory_usage`。定向测试覆盖 1536 MiB 会话限制两侧的放行/终止、失败清理，以及独立的
1664 MiB 回测预算和固定条件。允许多年全市场行情诊断，不强制抽样；诊断不替代正式绩效验证。
正式回测的启动失败、诊断写入失败和实验的超时与取消均需确认所属沙箱已清理。
回归见 `tests/web/test_codex_project_session.py` 和 `tests/web/test_codex_native_tools.py`。
恢复任务通过 `resume_feedback` 将上次错误、会话峰值和当时预算传入任务文件及同一线程的提示，
覆盖 2108.9 MiB 超过 2048 MiB 后的恢复路径；当前预算、固定条件和原有回测计数保持不变，
提示要求下推过滤、有限预读、顺序计算，保留完整历史和当日排名母体，不原样重跑超限命令。
`tests/web/test_codex_sdk_worker.py` 覆盖失败回合及错误通知中的公开模型错误、嵌套 provider JSON、
无完成事件的错误回传、错误长度限制和流关闭；临时重试成功不误判失败，中断状态不被临时错误覆盖。
任务命令的 `submitted` / `yield_turn` 是提交确认，不是绩效结果。宿主机先释放项目会话进程树，
再执行接受的源码快照，并将真实反馈提供给同一恢复线程。测试覆盖 2112 MiB 可用内存低于
2176 MiB 回测预留时的进程释放顺序、提交后修改隔离、重复提交拒绝、取消及未知内存排队。
排队在任务总时长内持续等待，不消耗修复次数；超时保留宿主机请求日志，恢复优先处理该请求。
已提交结果通过宿主机 `request_id` 去重，覆盖结果写入后请求日志提交中断的恢复窗口。

有限 swap 准入由 `tests/web/test_memory_admission.py` 覆盖：默认仍只读取物理内存；显式启用后
保持原 RSS 预算，限制全局单 worker，检查物理内存启动底线、宿主机 swap 余量和全部祖先 cgroup
的内存/swap 余量。宿主机或任一 cgroup 的 memory PSI `full avg10` 达到 10% 时继续排队，压力恢复后
重新准入；未知资源、缺失或非法监测、cgroup v1 和越界路径 fail closed。测试覆盖部署使用的
1664 + 512 MiB 预留与 1536 MiB swap 准入上限，不提高任务 RSS 上限、不改变固定回测条件。
`WEB_BACKTEST_MAX_JOBS_PER_WORKER` 的正整数校验、普通默认 32、swap 默认 1 及显式覆盖由队列测试
验证；每次进程回收后重新执行原有准入。此设置不限制单次回测的 Parquet 预读。
这些测试和宿主机 swap 扩容仅验证资源与命令链，不构成全量任务内存通过或正式性能非回退证据。

前端信息分层保持原有计算和 URL 筛选合同。目录测试覆盖折叠状态下恢复和单独移除筛选、研究聚焦按需加载、
对比数量约束与回测入口；指标组件测试覆盖收益和回撤格式、缺失值、加载状态以及更多指标说明。
详情交互还覆盖旧子锚点打开折叠面板、键盘页签焦点、更换策略的请求隔离，以及工程错误默认摘要和
按需展示原文。文案分层只影响显示，不改变失败状态、结果完整性检查或服务端错误内容。

全站视觉调整需保持上述计算、鉴权、任务和 URL 合同。目录回归覆盖两种视图的密度切换、未选中时的筛选概况、
明确选中后加载预览，以及筛选移除当前策略后的清理。详情与对比保持日期、框选、历史版本与交易穿透交互，
实际标题面包屑须隔离路由切换后的旧响应。因子专项 `FactorLibraryPage.test.ts`、`FactorDetailPage.test.ts`、
`FactorComparePage.test.ts`、`factorPresentation.test.ts` 和 `FactorComparisonChart.test.ts` 检查中文状态、
缺失与零值的区分、研究记录深链接、2-4 个选择约束、共同周期和日期轴，以及不可比结果不生成对比图。
生产时间来自真实响应，缺失时间不能补造；窄屏收益数字不裁切，收益方向与目标达标分别表示。
后台空历史为紧凑提示，手机端逐条策略的重命名与删除入口必须可见，并保留认证和弹窗合同。
浏览器需逐页核对八页面的桌面／窄屏、亮暗主题、首屏图表、操作入口、返回导航与横向溢出；
范围见 `web/frontend/README.md`“页面阅读与视觉验证”，本轮证据写入 `output/tools/site_visual_refresh_20261014/`。
真实目录目前只有 M5，多因子图表验证需标识模拟数据；模拟响应与界面证据不代表真实评价或发布验收通过。

Web 历史研究接口逐个校验 immutable generation 的 manifest、READY 与产物完整性；固定版本请求失败返回
404，不回退 current、不切换 current。成交／持仓完整响应携带 generation_id，个股穿透仅使用该版本的
实际成交；当前本地 Panel 行情与历史回测数据身份未确认一致时明确说明。股票代码和日期范围在读取行情前
校验。覆盖入口为 `tests/web/test_research_history.py`，前端历史情景、日期对齐、版本选择及抽屉交互测试。
历史情景仅切片已有曲线；共同区间比较重新计算指标，缺数据身份不得宣称同源，失败结果不参与绩效比较。

因子 `config.ini` 不使用 Pydantic 行级抽样：它由 `factor_runtime.config` 做全量 schema 校验，并以
canonical hash 作为 `RunContract` identity。配置字段、源码重复声明或已发布 generation 不一致时必须
fail closed 为 `Invalid`/stale；这与下文的数据行质量审计是两个独立边界。

[因子研究子项目](../../projects/factor_research/README.md)与脚本 CLI 的对照回归用固定 M5 源码、配置、
行情和日历分别执行 `check`、`evaluate` 和 `report`，比对 RunContract、因果性、指标和报告。
独立发行构建验收核对模板资源、公开入口与共享依赖闭包。因子、`quant_runtime` 和所需的 `core` 文件
从同一源码快照装配，包内 `build_source.json` 绑定主仓版本和各文件 SHA-256。
验证用例见 `tests/factors/test_factor_authoring_tools.py`。
两个 `web_generation/` 都交给 Web 版本库读取，`meta.json` 的 `generated_at` 单独记录，其余内容逐项比较。
模板迁移验收覆盖旧模板模块名、源码路径和显式配置路径，核对实际加载的模板与评估器位置。
因子源码、模板配置、新旧入口和打包配置一起交付。隔离构建从 sdist 生成 wheel，在源码树之外
复验 `factor_runtime`、`factor_library.templates` 与 `python -m projects.factor_research`。
发布验收检查因子运行包、模板配置及子项目入口的可用性，并校验私有候选和研究任务的导出边界。
收益标签回归验证决策日开盘与终点收盘的精确日历对齐、复权端点、缺行情空值和原始文本字段。
RunContract 保存价格口径和标签图哈希，既有结果按原合同读取。

## 开关

```powershell
$env:PYDANTIC_VALIDATE="1"
$env:PYDANTIC_VALIDATE_SAMPLE="200"
python tests/test_offline_smoke.py
```

或在 `config/config.ini`：

```ini
[run]
pydantic_validate = 1
pydantic_validate_sample = 200
```

说明：

- `pydantic_validate=0` 是默认值，避免批量回测为逐行校验支付成本。
- `pydantic_validate_sample <= 0` 表示全量校验。
- 推荐用于新数据源接入、脏数据复现、CI 审计和本地排查。

## 审计入口

```powershell
python tools/data_quality_audit.py --target offline-smoke
python tools/data_quality_audit.py --target local-source
python tools/data_quality_audit.py --target panel-native-storage
python tools/data_quality_audit.py --target panel-manifest --input data/panel_cache/stock_daily.parquet
python tools/data_quality_audit.py --target point-in-time --input output/features.csv --available-at-col available_at
python tools/data_quality_audit.py --target pit-dataset --input tests/fixtures/pit/universe.csv
python -m pytest tests/architecture/test_retired_compatibility_paths.py tests/data/test_panel_native_selection.py tests/backtest/test_offline_accounting_invariants.py tests/config/test_config_validation.py tests/portfolio/test_dynamic_target_preflight.py -q
python tools/run_curated_regression.py --group gate
```

## 当前接入点

- `core.frames.schema.normalize_signal_frame()` -> `SignalRecord`
- `core.frames.schema.normalize_price_frame()` -> `PriceRecord`
- 交易记录 -> `TradeRecord`
- 回测指标 -> `BacktestMetrics`
- 未来外部验证报告 -> `core.research.validation.ExternalValidationReport`；该模型始终严格校验，
  不受 `PYDANTIC_VALIDATE` 抽样开关影响。

panel context 校验由 `backtest.context.validate_panel_context` 执行完整的 descriptor/strategy/plan/
shared-plan/hook 检查，不受行级抽样开关影响。共享规则抛出 `DataValidationError`，批量入口只在边界
转为 `ConfigurationError`；signal 与 target-weight 按各自需要验证 hook。`tests/backtest/test_engine_batch_support.py`
覆盖两个入口拒绝不一致上下文、作者 hook 合同，以及非法线程配置。

## 破坏性运行时重构验收边界

统一 LLM-native 回测运行时的当前合同见
[当前架构](../architecture/CURRENT_ARCHITECTURE.md)，已完成计划按 [Git 历史取回说明](../archive/README.md)查询。
Pydantic 行级开关不作为性能或结果验收工具：

- LLM capability closure、compiler、typed kernel 和六个 canonical Codex 命令由 `llm_authoring_gate` 及专项合同测试覆盖；
- 现有策略在固定 Panel/PIT/config/engine identity 下的金融结果必须 exact digest 一致，不能使用 Pydantic 抽样或浮点容差掩盖漂移；
- wall/RSS 不回退必须由 paired A/B 和进程树资源报告证明，`perf_smoke.py --quick` 只检查命令链；
- 参数扫描使用的 `ExecutionCache` 只能在 immutable panel/PIT/schema/sidecar/universe/window、plan hash 和参数
  hash 全部一致时命中；`tools/rewrite_acceptance.py` 对最终报告要求 financial digest exact 和配对 wall/RSS
  样本完整，样本不足只能返回 `INCONCLUSIVE`；
- S0 的旧实现只作为一次性 clean-worktree baseline oracle，不进入 candidate runtime，也不构成长期兼容路径；
- 阶段精简验收全部通过后，才执行 `full_quality_gate --gate-set all`、release audit 和最终全量结果/性能验收。

本节只声明 Pydantic 与重构验收的边界，不改变 `PYDANTIC_VALIDATE` 默认关闭、配置语义校验、panel contract、
artifact contract 或外部验证的既有要求。

## Windows 原生滞后算子回归

`tests/data/test_native_stock_shift.py` 覆盖兼容的只读输入、非连续输入和禁用或缺失 DLL 时的现有路径。Windows 构建工具用独立解释器逐位比较 int32 和 int64 股票 ID，以及负周期、零周期、组首和超范围周期。实盘回归在固定数据版本、股票池和策略下比较公开算子调用、特征、原始信号、TopN、成交及净值，另外用新进程配对测量冷启动。

### Windows 原生滚动均值回归

`tests/data/test_native_stock_rolling_mean.py` 对照原 Numba 内核的逐位输出，覆盖只读列、两种股票 ID、短组、空列、非有限值、补偿累加和不同的窗口与最少观测数。回归还检查 DLL 缺失或禁用、数组布局不兼容和其他滚动模式的分派。真实行情配对在两个进程组都启用预编译滞后，只切换滚动均值后端。对照算子、决策与账户结果，记录是否调用 Numba 后端和是否实际载入 Numba 模块，分别测量已有与空磁盘编译缓存下的新进程耗时。

逐股收益 DLL 对照参考实现和 Numba 输出，覆盖开盘或信号日收盘的成交时点、日内往返、T+1 和零分母。真实行情完整产物配对固定已有的滞后与均值 DLL，只切换逐股收益 DLL，并比较决策、账户和逐股明细。 [回归用例](../../tests/portfolio/test_native_positions_and_returns.py)

## 单策略行情快照回归

tests/data/test_batch_panel_inputs.py 从标准会话检查预建视图命中、缺失时回到 Parquet、完整列首次命中、同一进程复用校验与金融结果等价。tests/data/test_panel_hot_store.py 检查文本列及其空值、索引结构、只读映射、受信只读发布和文件变更后的重新校验。视图映射后的候补、成交和净值按同一策略与行情版本配对比较。真实行情性能以包括首次读取数据的会话墙钟为准。

tests/web/test_codex_worker_standby.py 检查待命进程的一次性派发和日志完整性。tests/data/test_panel_native_selection.py 检查批量排序的截止并列、非有限值和逐日计数。tests/portfolio/test_netvalue_invalid_quote_regressions.py 对照逐行和批量报价取值，覆盖正式报价、无行情与滞后估值。

本地受信 CLI 在单次回测上对照节点缓存旁路前后的金融指标和新进程耗时。跨策略评估另做复用测量，比较节点命中和候选结果。

## 常驻增量运行时方案的验收边界

[`V1_RESIDENT_RUNTIME_LUNA_EXECUTION_PLAN_2026-09-09.md`](../architecture/V1_RESIDENT_RUNTIME_LUNA_EXECUTION_PLAN_2026-09-09.md)
是已执行的文件级方案记录，不修改 Pydantic 开关。2026-09-11 的 L21 `full/all` 门禁已完成；Web27 `_004`
仍因资源不足只完成部分 paired case，正式 exact/performance 继续是 `DEFERRED_RESOURCE` / `NOT_MEASURED`。
旧 R0/R3 的前置校准与 1.5x/2.0x 收益要求不再生效。验收责任包括：

- 策略模块保持独立所有权。参考实现只用于冻结两侧源码闭包与工具版本、以策略语义 ID 和参数/输出无损映射对照；
  不自动同步源码、互相导入或抽取跨策略公共公式。金融语义、能力与验证责任不因此放宽，不得用比较投影删除真实差异。
- 节点融合、缓存命中/失效、常驻请求和不同调度必须与固定输入下的完整重算 exact 对照，保留键、行序、OHLCV、
  因果性、信号、TopN、交易与 NAV；声明输出和 mandatory validation 不得被裁剪。
- 节点缓存身份覆盖真实参数依赖、源码闭包、Panel/PIT/sidecar/股票池/窗口及数值语义；不透明扩展默认不做跨请求缓存或融合。
- 常驻输入/缓存占用、所有 worker、源码更新隔离、取消、快照租约和 Windows 映射释放纳入资源与正确性专项测试；
  执行缓存按真实 retained bytes 计账并在替换、eviction、失效与 clear 时回收，静态估算不是 OOM 保证。
- 首次启动、热数据新策略、完全命中、LLM 编辑回放和多任务吞吐分别报告；27 个 Web owner 使用自身冻结的有效配置、
  真实完整输入和独立旧源码 oracle，金融结果 exact、逐项端到端性能不下降，不要求预设加速倍数。
  `INCONCLUSIVE` 或缺输入/资源不能视为通过，`--quick` 和行级抽样都不构成性能证明。
- LLM 回放固定语义修改序列而非同一源码补丁；主性能对照标为旧/新框架及策略表达的联合迁移收益，不冒充源码不变下的纯框架加速。
- `backtest_wall_sec` 是一次完整测量 `_run_single()` 的耗时，包含输出发布；外层 `wall_sec` 还包含子进程、
  staging 与 warmup。已完成的 `_004` 样本可证明局部性能回退，但不能从该总量直接归因；后续协议需保留每次
  `stage_timings_sec` 并对成对样本聚合后再定位。
- 开发期按 G0/G1 执行定向测试与受影响 owner 对照，L18/L20 集成点按 G2 验证全 27 个策略；quick 在指定集成点运行。
  规划器仍输出完整路由，但不默认 `--execute`，完整作者门禁、full_local、覆盖率、类型、全量前端和 release 验收登记到 L21。
- 修改作者接口、模板、能力、工具或作者文档的完整 `llm_authoring_gate` 在 L21 必须执行；开发期专项检查不是其替代通过。
  全部既有 owner/能力保留，六个 canonical 命令、三种 scaffold、结构化产物和 offline 链的覆盖不得删除或用 skip 绕过。
- required CI 和正式门槛持续保留，未知路径先分类；暂缓验收不等于免验。只完成方案或代码时不得声称完整验收通过。

## 边界

- `config/coverage-groups-v1.json` 的六组 statement/branch/combined 棘轮和
  `mypy-v1-progressive.ini` 的渐进类型检查属于工程门禁，不受 `PYDANTIC_VALIDATE` 开关影响。
  INI 是渐进类型检查的路径来源，合同测试核对路径有效、唯一、存在及类型检查设置。
  完整门禁的总覆盖率及分组汇总从 coverage.json 和 grouped-coverage.json 读取。
  渐进清单当前还覆盖 direct broker 的 `execution_contracts`、买卖执行 owner、风险/结果 projector、
  稳定 runner facade，以及 allocation transition owner；`PriceMeta`、执行状态 Protocol、拒绝不改
  fills/现金、pending-exit 和 slot/day 迁移、allocation/broker 结果投影由类型与聚焦合同测试共同锁定。
  coverage inventory 必须对 tracked 产品 Python 文件唯一归组或具名排除；全局 combined 下一目标
  保持 82%，不能用降低现有 75% 门槛替代分组改善。2026-08-07 overall 实测
  statement/branch/combined 为 `85.48 / 70.52 / 81.68`，活动 overall floor 为
  `84.70 / 70.30 / 81.05`；策略组实测 `83.98 / 65.30 / 79.34`，floor 为
  `83.80 / 65.10 / 79.10`。manifest floor 必须与 `tools/_support/validation/coverage_grouping.py` 的独立 V1 精确合同及
  回归测试锚点一致，单独回退任一侧都会失败。
- `docs/agent/CODEX_ONLY_WORKFLOW.md` 中的 campaign、shortlist freeze、sealed holdout、
  Bonferroni 和 engine/protocol 可比性同样属于显式正式研究治理，不属于普通策略生产或 Pydantic
  行级校验。Codex 是唯一主动 agent；默认生产只调用 `tools/codex_strategy.py backtest`，
  `tools/codex_campaign.py` 仅在用户明确要求正式验证时进入。
  sealed protocol 语义 hash 必须在候选 discovery 前预注册，这一门禁也不受
  `PYDANTIC_VALIDATE` 开关影响。当前 campaign 只强制绑定入口策略文件与 sealed protocol hash，
  尚未把依赖闭包、Git tree、resolved config、评价窗口、数据、股票池、engine、任务和目标绑定为联合候选身份；
  runtime 报告中的这些 identity 也未由 campaign 跨 attempt 强制比较。当前 Bonferroni gate 使用的
  日收益正态近似未校准序列相关，因此只能作为治理状态机原型，不能单独作为正式确认依据。
- 配置级语义校验不依赖 Pydantic 开关。`exec_buy_timing=signal_close` 需要显式声明
  `signal_available_at=before_close`，否则会被 `core.contracts.config_validation.validate_config()` 拒绝。
  `after_close + exec_sell_timing=signal_close` 只有在显式开启
  `exec_allow_after_hours_fixed_price_sell=1` 且股票池前缀是非空 `300/301/688` 子集时才会放行；
  这是一种盘后固定价格成交假设，不等价于真实盘后成交保证。
  application 和批量工具会把 `backtest.engines.ENGINE_REGISTRY` 的只读 catalog view 显式传入
  config validator；`src/core/` 不反向 import `src/backtest/`，也不保存第二份 engine ID 白名单。
- 运行时配置校验不要求 TuShare token。`check_trade_calendar` 的完整性检查和 curve/assess 执行日序列
  都来自本地 `trade_calendar.csv`；股票池来自本地 `stock_basic.csv`。默认从 `panel.path` 同目录读取，
  `LOCAL_DATA_DIR` / `SAMPLE_DATA_DIR` 或两个专用 path 环境变量可覆盖。价格 panel 不能替代日历。
  offline smoke 会同时物化价格、股票列表和交易日历 fixture。
- `fixed_rebalance` 的目标数量在开盘价上冻结，订单按 `open`/`close` phase
  顺序执行；`high`/`low` 不能作为成交价，因为它们无法定义可审计的因果执行阶段。
  因此开盘卖出资金可以支持收盘买入，收盘卖出资金不能支持同日开盘买入。
- V1 共享输出根在整个 backtest session 结束前持有进程锁，覆盖清理、结果投影、
  诊断、协议元数据和 generation publish，避免并发运行互相覆盖固定输出文件。
- Artifact schema/generation 校验同样不依赖 Pydantic 开关。frozen `ArtifactSpec` 在 staging/reader
  边界校验显式 catalog key、正向 path rule、cardinality、owner/schema、size 和 SHA-256；这不新增
  行级 Pydantic 模型，也不改变 `v1-schema-v2` manifest 协议。
- panel-native 合同也不依赖 Pydantic 开关。`PricePanel`/`PanelIndex` 在 seal 时验证唯一键、确定性
  排序和 next-row 边界，`ColumnStore`/`FeatureBatch`/`SignalBatch` 验证长度、dtype、列所有权和
  写保护，`QuoteStore` 验证位置与日期 lookup。`ArtifactPolicy.NONE` 不物化报告 DataFrame，`FULL`
  只在 portfolio 完成后投影；两者的财务结果必须完全一致。
- 原生算子的数值与并行合同同样独立于 Pydantic：`tests/strategies/test_native_strategy_profiles.py` 覆盖大数值小波动、
  缺失值、股票边界、日期分组与原生 kernel/graph 契约；`tests/strategies/test_frame_compute_contract.py` 覆盖重叠 builder 的
  copy-on-write 隔离与异常恢复；`tests/backtest/test_plan_cache.py` 覆盖节点身份、顺序、股票分区、single-flight
  和生产入口不写整段 feature/signal 缓存。数值修复必须对照独立参考算法，性能优化仍需保留固定 owner
  的金融结果对照。
  旧 Web 家族共享公式层已退役；日期归约以 NumPy/Pandas 独立 oracle 验证，串并行 exact 覆盖当前目录，
  固定模板另验证真实工作线程执行。旧命名空间继续被策略源码依赖策略拒绝。
  `tests/backtest/test_parallel_integration.py` 使用隔离的本地数据与输出目录，确认并行分支实际执行并比较金融
  payload/digest；不得以执行本机 `main.py` 成功或产生 stdout 代替确定性验证。
- 节点缓存与融合的优化必须保留数组所有权和完整身份：`tests/backtest/test_execution_cache_nodes.py` 覆盖默认
  多节点 warm 复用、64 MiB 字节上限、淘汰/clear 后的结果寿命、dtype 转换与作者输入隔离；
  `tests/data/test_quant_runtime_contracts.py` 覆盖输出边界下的融合、中间列保留，以及身份缺失时的缓存绕过计数。
  有效节点缓存身份仍按节点执行，不把融合结果冒充单节点缓存。诊断性源码快照对照必须绑定改动前源码，
  报告中区分合成内核计时、离线完整回测和 Web27 真实窗口；quick 或小样本收益不得标为正式全量性能通过。
- 共享分阶段调度的专项合同由 `tests/backtest/test_shared_feature_parallel.py` 覆盖：真实 Web stock/date 计划的
  单线程与 2/4 worker exact、股票完整历史与缺失日期、NaN/Inf、dtype、实际多线程执行、warm 缓存复用、
  失败传播，以及原生日期块对独立参考归约的并列排名/大数小波动 exact。跨日期补偿状态不得按固定 halo
  重启；不能把 unknown kernel 或任意自定义 reducer 当成已验证的原生算子。性能对照绑定同一 NumPy/Numba
  版本，先排除 JIT 不可用导致的 Python 回退，再比较实际阶段执行计数；线程数配置本身不构成加速证据。
- 依赖升级验证使用 Numba 0.68.0 / llvmlite 0.50.0，分别核对 NumPy 2.4.6 和 Python 3.12 下的
  NumPy 2.5.3；CI 继续固定 NumPy 2.4.6 以保留 Python 3.11 支持。依赖升级不覆盖旧性能报告，
  新原生后端需重新执行专项 exact、offline smoke 与作者门禁；不能把成功导入等同于结果一致。
- 不完整必需 OHLCV 策略也不依赖 Pydantic 抽样。`panel.incomplete_ohlcv_policy=drop_warn` 是默认兼容
  模式，必须在丢弃前生成含输入/保留/丢弃行数、必需列和有界确定性样本的结构化诊断；`reject` 在任一
  不完整行上失败。全部行无效时两种模式都失败。读取结果通过 DataFrame attrs 暴露诊断，panel builder
  还把聚合诊断写入相邻 manifest，不能静默删除或用 Pydantic 关闭开关绕过。
- `point_in_time_join()` 的 key/date 唯一性、向后 as-of、exact join、必需参考缺失、禁止未来数据、
  多次关联日期对齐及输入行序/行数/OHLCV 不变量有直接测试；`validate_target_weights()` 的现金缓冲、
  单标的上限、换手、重复标的和有限非布尔数值合同，以及 `probe_strategy_behavior()` 的顺序不变性、
  prefix causality 与明确失败诊断，同样不由 Pydantic 行级开关控制。
- TopN 证据要求 `rows >= top`。`rows == 0` 输出 `topn_slice_missing`，`0 < rows < top` 输出
  `topn_slice_incomplete`；二者都非零退出，promotion/full-gate validator 不能把旧的
  `topn_slice_ok` 文本或缺 `top` 的 JSON 当作完整证据。
- 历史 panel-native digest、性能配对和输入 SHA-256 报告属于已完成发布流程的归档证据，不再由当前
  checkout 的工具生成。当前性能验证使用 `perf_smoke.py`、`hotpath_smoke.py`、结构化 profile 和
  `benchmark_quant_runtime.py`；这些检查同样不受 Pydantic 抽样开关控制。
- L15–L20 的 Web/root owner typed runtime 迁移和 fixture 合同已完成；L21 `full/all` 门禁已完成，但 Web27 `_004`
  因资源预检不完整保留 `DEFERRED_RESOURCE`，因此 27-owner 的真实 financial digest 和逐 owner 性能仍未完成。
  一次性迁移捕获、矩阵和证据登记工具不属于生产计算路径；当前 Web owner 合同由
  `tests/web/test_web_strategy_panel_migration.py` 覆盖，不再维护第二套迁移 CLI。
- 外部验证就绪协议同样不依赖行级开关。`docs/validation/external_validation.md` 固定行情快照身份、
  五引擎配对、券商对账、资源测量和三态分类；缺可信输入时只能报告
  `deferred_external_data` 或 `not_production_capital_certification`。
- 策略元信息校验也不依赖 Pydantic 开关。`strategies.spec.get_strategy_spec()` 接受
  `feature_scope`、`use_market_features`、`market_rank_specs`、`market_aggregate_specs`、
  `market_feature_passthrough_cols`，
  并拒绝已移除的 `use_market_rank`、`market_feature_source_col`、`market_rank_ascending`
  等旧单 rank 字段。
  `feature_scope` 只接受 `stock`（默认）或 `cross_section`。`stock` 只允许股票内特征，并通过完整
  panel 与单股输入的特征结果对照执行隔离测试；`cross_section` 允许完整 panel 横截面状态，不要求
  单股等价，但仍必须通过完整 panel 验证、输入顺序不变和 prefix causality。两者都必须保持键、行序
  和原始 OHLCV 不变。
  `use_market_features=True` 时必须至少声明非空 `market_rank_specs` 或 `market_aggregate_specs`；
  `market_aggregate_specs[].agg` 仅支持 `mean/sum/median/count/min/max/std`，输出列不能和源列、
  rank 输出列或 passthrough 列重名。
  策略可选研究契约字段包括 `name`、`hypothesis`、`required_fields`、`universe_assumption`、
  `validation` 和 `expected_market_regime(s)`；缺失这些字段默认只生成 warning，使用
  `python tools/validate_strategy_spec.py --module <module> --strict` 可将缺失项作为失败处理。
  普通策略生产不要求创建或维护研究合同；现有 scaffold 也允许 hypothesis、universe、validation
  和 regimes 保持空值。用户明确要求晋级时才补齐对应字段，首次及后续目标窗口回测都不以此为
  前置条件。
  `required_fields` 只记录研究审计依赖；基础 OHLCV 之外的运行时加载列由 `price_columns`
  声明。V1 panel 公式必须保持 `trade_date/stock_code` 行、顺序和原始 OHLCV；panel 策略返回的
  `FeatureBatch` / `SignalBatch` 必须与 sealed panel 等长且不得覆盖基础列。rolling/shift/pct_change
  必须在稳定的 stock_code 分组内计算。字符串信号、错位条件索引、错误 dtype 和共享可写数组都会被拒绝；
  这些 fail-fast 契约不受 `PYDANTIC_VALIDATE` 开关影响。
  `sort_spec` 引用列在买入候选行上必须是非布尔的有限实数；数字字符串、`NaN` 和正负无穷不会
  隐式转换。策略 guardrail 与 TopN 汇总层执行同一校验，任一层失败都会使本轮回测无效。
  panel 策略的 `feature_scope` 只接受 `stock`（默认）或 `cross_section`：前者要求
  `compute_features` 的特征可由单股历史独立重现，后者允许完整 panel 横截面状态；两者都必须通过
  完整 panel、输入顺序和 prefix causality 验证，并保持键、行序与原始 OHLCV 不变。该字段只描述
  特征所有权边界，不创建备用执行路径，也不会让策略绕过 `FeatureBatch` / `SignalBatch` 合同。
  `app.agent_backtest_service` 写出的 `summary.suggested_decision`、`decision_authority=advisory`
  和 `evidence_policy` 是 agent 导航索引语义，不属于 Pydantic 校验模型；Codex 仍可读取源码、
  日志、CSV、run metadata 和完整协议产物，并在记录原因后覆盖 runner 建议。
  `universe_assumption` 只声明策略适用股票池假设，不负责读取或过滤股票池；运行层会解析实际
  Universe 并写入 run metadata / compiled plan，research audit 会对可验证的 symbols、prefixes、
  `exclude_bj`、`exclude_st` 不一致生成 warning，声明 `universe_locked` 时不一致会升级为 error。
  `STRATEGY_SEMANTICS`、`STRATEGY_DESCRIPTION`、`STRATEGY_LIMITS` 只允许作为 dict 静态声明，不驱动回测执行。
- 旧策略迁移合同也不依赖 Pydantic 抽样。`tools/retired_panel_path_gate.py` 拒绝旧 feature/market
  helper、逐股 fallback、跨模块私有 helper、信号阶段回调 feature builder、框架 market 输出和标准
  signal/finalization 所有权回流；即使 `STRATEGY_META` 含 `dict(PARAMS)` 等非字面量字段，也会独立解析
  rank/aggregate/cross-section 声明。`test_web_strategy_panel_migration.py` 对全部活动 V1 模块执行顺序、
  完整 panel 和 prefix causality 验证，并仅对 `feature_scope=stock` 执行单股特征隔离。
- `STRATEGY_LIMITS` 默认可以为空。显式声明时，`tools/strategy_static_check.py` 对超预算的 rolling
  窗口/次数、df 列赋值数量和 buy/sell 条件复杂度只生成 warning；文件体积、圈复杂度和这些
  advisory warning 都不会阻断 Codex 策略生产。
- `python tools/codex_strategy.py check --module strategy_library.generated.<name>` 默认使用 `draft`
  profile：authoring 发现属于诊断，不会单独阻断真实回测。普通循环无需先独立运行该命令，因为
  backtest 已包含检查并把 security、compile、import、loader、config 和运行结果分阶段落盘。
  draft 中报告的未来数据、标准信号归属、schema、保留列或行情不变量 error 仍会使该轮绩效无效，
  即使回测命令继续执行或指标达标也不能保存为合格策略。
- `full_quality_gate` 报告必须显式绑定 `gate_set`。`required` 是产品 CI 合同，运行
  `tests -m "not external_evidence"`、coverage、类型、authoring 和 Web 发布检查；
  `additional` 是支撑证据合同，运行 canonical perf/hotpath 及带 `external_evidence` marker 的外部验证测试。
  普通 push/PR 不能用 additional 结果替代 required，发布报告使用 `gate_set=all`。
- 代码格式是独立的 required 检查：`active_source_format` 使用固定版本 Ruff 的
  `format --check`；`--include-web-build` 添加 `web_frontend_format`，使用锁定的 Prettier
  `format:check`。规划器分别路由 `python_format` / `frontend_format`，格式配置变更检查两侧。
  formatter 只固定排版；导入排序、命名由 Ruff lint 检查，策略既有 lint 豁免保持，格式检查
  覆盖策略源码。格式通过不能代替 schema、因果性、金融结果或既有质量门禁。
  push/PR 工作流通过完整门禁执行这些检查，不再在外层重复 lint、格式和发布审计。
- 维护性审计的 1200 行/复杂度 30 硬限保持；500 行存量和低阈值复杂度总量改为可见告警，
  指标改善和已消除例外不再因预算过期失败。参考预算不自动改写，也不以提高硬限消除失败。
  模块、工具、测试与公共 surface 数量由 `audit_module_inventory.py --json-out <path>` 自动生成；
  配置仅声明职责、入口归类和显式路径，唯一 owner、缺失/重复/非法路径、导入边界与覆盖率校验仍阻断失败。
- pre-commit 的 `verify_changed.py --staged --ruff-only` 按 UTF-16 命令长度分批检查 staged Python
  路径，避免 Windows 大批量提交超过进程命令长度限制。全部路径仍进入 Ruff，任一批失败即阻断提交；
  分批不修改检查规则、文件范围或 required CI。
  显式文件 lint 使用 `--force-exclude` 遵循现有 Ruff 排除配置；生成策略仍受格式、作者合同和目标回测验证。
  V2/V3 已为仓库外独立项目，旧仓库内轨道路径检查已退役；pre-commit 继续执行上述 staged 检查。
- Web 批量回归直接覆盖 `submit_library_backtest`、队列和独立 worker：名称筛选、日期覆盖、
  preflight、初始化失败与过期租约发布阻断均在现用链路验证。已删除的顺序线程链不再单独维护测试和类型清单。
- Web 缓存发布回归覆盖私有暂存、提交前取消、提交事务内的租约复核，以及旧任务失败后保留新任务的当前代。
  同时覆盖激活提交失败后重试、独立尝试记录的发布失败、目录冷重建的输入复用，以及基准与净值的日期对齐、相同身份重跑发布本轮结果和旧版本按编号读取。
  新增用例覆盖发布后 SQLite 续期写入失败、缓存清理与回切并发，以及详情读取期间发布新代时复用同一份元数据。
  固定调仓回归使用同一份报价和资金验证 `portfolio.allow_partial_fill` 开关对缩量与拒单的影响。
- pytest 在测试模块导入前隔离继承的产品配置和动态 credential 环境键，并把 Web task SQLite 绑定到本次
  basetemp；需要验证环境覆盖的测试必须用 `monkeypatch` 或 `temporary_env` 显式设置，不能依赖宿主残留值。
- 策略生产结果先满足规则类产品边界：使用显式因果公式、描述性统计、排序和布尔条件；不得训练或运行
  机器学习预测器、分类器、拟合评分器或标签训练的 fit/predict 流程。预先训练、在线拟合及将学习得到
  的树/权重写成源码常量，均不能计为合格规则策略；即使绩效达标也不计入用户要求的策略数量。
  这是作者有效性要求，不表示只检查 metadata.strategy_type 或删除第三方 import 就能证明规则身份。
- `python tools/llm_authoring_gate.py` 是独立于 Pydantic 行级开关的长期作者能力门禁。它固定检查
  rule/factor/panel scaffold、权威模板与作者文档、capability 公共表面、`backtest`、`validate`、
  `capabilities`、`fields`、`scaffold`、`check` 六个 canonical 命令、结构化 backtest 产物和 offline
  引擎链，并执行候选 Quant Runtime 的 Feature/Label 隔离、横截面评价和结构化 factor artifact 测试。
  模板、authoring、策略公共 API、静态检查或 Codex 工具变更不得跳过或删除该门禁。
- `python tools/factor_research_gate.py` 是候选因子运行时的专项门禁，固定运行 factor tests、作者 fields
  入口和 token-free benchmark；它当前不接入生产回测、Web 路由或 canonical 性能基线。
- 新策略进入 Web 库前还必须运行 `python tools/strategy_static_check.py
  strategy_library/generated/<name>.py --enforce-independence`。该独立性门禁拒绝完成策略导入，
  要求唯一的 `signal_family` 与 `raw_market_data` 研究基础，并扫描既有 canonical/Web 源码，阻止
  高相似度信号骨架或仅改参数的策略簇变体。
- SoftwareX 论文的主证据是冻结历史测量合同下的真实 Codex 规则策略首次达标轨迹：只修改同一个
  generated 模块，所有轮次保留为 `Invalid / Unmet / Passed`，首次合同有效且所有严格目标通过后停止。
  `protocol_longitudinal_search_20260812.json` 不设置最大迭代数或搜索时间；worker timeout 只隔离基础设施
  故障，不是搜索预算。最终规则源码由 SHA-256 冻结，且 `fitted_model=false`。
- 论文、D4 和 panel-native runner 已从当前源码退役；已发布报告、哈希和投稿材料仍可按
  `research/papers/paper_submission/` 与 `research/papers/chinese_journal_submission/` 中的历史记录核对，但当前 checkout
  不再提供这些实验的重放入口。`output_gc.py` 和 generation prune 默认 dry-run，其清理计划或释放
  空间本身不能替代协议报告、hash 校验或 sealed/promotion 证据。
- `check --profile promotion`、`backtest --promotion` 和 `validate --promotion` 才把严格 authoring 与
  研究合同作为晋级门禁；`research_governance.role=sealed_holdout` 会强制该 profile。draft、legacy
  和 skipped 报告都不是 promotion 证据。`--promotion` 不会反向把默认 diagnostic protocol 变成
  sealed；sealed 调用必须显式提供 role、campaign、candidate 和 protocol，并核对
  `holdout_claimed=true`。`--skip-static-check` 只省略 AST 诊断，仍执行 compile 与源码安全检查。
- `research_governance.campaign_db` 只允许解析到仓库 `output/codex_campaigns/`；显式
  `--campaign-db` 优先于 protocol 值，但受同一目录边界约束。
- 源码安全、敏感配置拒绝和输出目录隔离不受 profile 或 `PYDANTIC_VALIDATE` 开关影响。静态检查
  只保留有限、确定性的源码检查；导入、loader、factory 和运行期 schema 问题由真实框架报告。
- `core.contracts.schema` 只保留 attrs 和 sort helper；信号必需列与方向校验由 `core.frames.schema` 执行。
- pandas-heavy 规范化逻辑在 `core.frames.schema`。
- `core.contracts.validation` 只在校验开关开启且实际调用 `maybe_validate_*()` 时加载 Pydantic 模型。
- `../engine_v2/` 独立项目不参与主项目 Pydantic 行级校验链。
- 策略验真协议窗口必须落在当前数据 manifest 覆盖范围内；默认 full-window 起点使用
  `20240102`，避免早于 Parquet panel 最早交易日。
- `panel-manifest` 审计检查 Parquet panel manifest 的行数、股票数、日期范围、重复键、必要列、
  source 配置 hash 和逐股票覆盖摘要；CLI 还会重算当前 Parquet 实际 SHA-256。
  panel/manifest 缺失、`file_sha256` 缺失或实际内容不匹配都是 hard failure，不是 warning。
- TuShare 更新器在真实行情行上按股票代码和名称生效区间写入当日名称。`exclude_st=1` 使用该名称判断资格。
  `tests/data/test_update_panel_online.py` 验证名称在生效当天应用，并核对全量、增量和修补结果一致。
- Panel manifest 当前为 schema-v3；identity 与行级 Pydantic 校验是两层独立合同：稳定 identity 包含 `dataset_id`、
  `content_sha256`、`semantic_fingerprint`、`source_config_hash` 和 canonical manifest hash；
  `created_at_utc`、绝对路径、输出名和 provenance 不参与 identity。普通 session 可读取 manifest/READY
  缓存身份而不重算整 panel SHA-256。schema-v2 或缺少 nested `source_config` 的旧 manifest 只能
  metadata fallback 并发 warning，不能 freeze 或用于 strict validation/benchmark；snapshot 控制面损坏、
  panel build、promotion/sealed 的严格 validation 和 benchmark `verify-inputs` 仍 fail closed 并执行完整内容 hash。SHA-256 用于复现与
  缓存完整性，不提供签名/HMAC 级恶意篡改保证。
- 当前破坏性框架合同由 `docs/architecture/CURRENT_ARCHITECTURE.md` 维护；已完成计划从工作树移除。
  完整 A/B 协议仍是独立发布证据，不改变当前 Pydantic 行级开关。实现
  必须在计时范围外对 keys、
  行位置、dtype、OHLCV、特征、rank、信号、TopN、成交、账本和净值生成 canonical digest；任一不一致
  都是 hard failure，不能通过打开/关闭 Pydantic、提高性能基线或放宽现有门禁处理。
- 窗口末 `mark_to_market` 的已完成重构计划已清理；当前执行与账户政策见
  `docs/architecture/CURRENT_ARCHITECTURE.md`。本页既有 Pydantic 行级验证合同和 required/full gate 保留，
  阶段精简验收报告不能替代正式发布 evidence。
- `point-in-time` 审计要求 `available_at <= trade_date`，用于因子、财报、行业或股票池快照等
  非价格数据的可见时间检查；缺少 `available_at` 或出现未来可见时间会失败。
- 版本化 PIT 表另用 `pit-dataset` 审计：除上述可见时间外，还检查 `effective_from/effective_to`、
  规范化 key + bitemporal date 唯一性、行序和开放区间；`PitSnapshot` 在显式 root/id/version 下对
  manifest、数据列、行数和 SHA-256 做 fail-closed 校验。空 PIT 配置保持当前 Web/Panel sidecar 身份。

## 工具退役与调用方校验

工具清理同时检查 Python import、动态 worker/子进程路径、CI 调用及现行操作/复算入口。
公开 CLI 的人工使用说明属于有效入口，不能仅凭没有 import 判为死代码；登记表和自动索引本身不作为调用证据。
旧数据库 client/gap、旧 SQLite 补列器和旧日期缓存随退役实现清理，旧实现专用测试一并移除。
当前 `QueryCheckpoint` 的中断、损坏、当日待就绪与协议隔离检查继续覆盖实际查询路径，
字段修复、OHLCV、键/行序及有界合并仍由当前行情回归验证。

模块登记、验证路由和自动索引须同步；未知路径仍 fail closed，作者命令、scaffold 与 offline 门禁保持完整。
已完成实验的一次性准备、无调用方的 pilot worker 与特定诊断可退役；冻结数值分析源码、正式结果和当前稿件/复算入口继续保留。
历史源码按 [Git 取回说明](../archive/README.md)恢复；一次性审计辅助放在仓库外临时目录，不新增到 `tools/`。

## 维护面收敛验证

工具根层只保留命令，内部实现位于 `tools/_support/`；CLI 退出码、输出 schema、验证门槛和资源保护保持。
实验列表/对比合并为 `tools/experiments.py list/compare`；专用策略基准由通用基准的参数组合替代。
验收驱动快照同时登记根入口、内部模块与包初始化文件；历史冻结来源不自动迁移。

工具索引由唯一 inventory 派生，保持入口覆盖并拒绝重复键；见 `test_tools_index.py`、`test_module_inventory.py`。
验证命令和 PIT 审计编排直接由对应 CLI 所有；既有门禁、分批失败码、PIT 格式读取和未来披露拒绝合同保持。
模块、依赖、维护性、默认语法检查和工具索引共用源码发现；Git 的 NUL 分隔路径须保留中文、空格和
已跟踪的忽略文件，排除已删除条目及未跟踪的忽略产物。显式语法检查仍接受指定文件，Git 不可用时
保留文件系统回退。`test_module_inventory.py` 覆盖这些消费者，治理门禁同时执行该组与维护性回归。
离线 manifest 直接复用 `core.panel.identity`，以已有 fixture 身份对照及正式 reader 验证，避免复制波动字段清单。
Web 共用市场状态与回撤实现，输出事务直接使用 `core.runtime.output_lock`；导出、页面和取消/失败恢复合同保持。
配对报告与研究审计的结构整理由 `test_rewrite_acceptance_capture.py`、`test_paper_q2_evidence.py` 验证，
保持协议身份、原始样本、盲评时序、资源保护与金融口径。模块归属、依赖、复杂度及 required CI 门槛不变。
摘要与执行辅助归并须通过摘要、评估权重、现金报价、风险账本及产物发布专项回归；六引擎的 11 个
受支持模式组合以同一离线 fixture 对照完整金融 payload 和输入哈希，逐项 exact。此局部对照不替代
正式全市场及性能验收；导入边界验证实际领域归属，不固定 helper 文件拆分。
期末估值默认值通过真实配置校验入口检查；Web 缓存尝试记录通过实际发布 owner 验证原有身份、错误和
激活标志。共享原子 JSON 写入由行情快照、产物发布及失败恢复回归覆盖。退役路径移出登记与覆盖分组，
现役不变量、覆盖率门槛及 required CI 保持原要求。
generation 编码去重须逐字节对照 manifest、READY 和 current/latest-attempt，保留各自文本或字节写入及原子替换行为；
任务连接清理和失败发布去重须保留事务、租约检查、日志与错误合成顺序。
旧交易窗测试改为调用实际 TradePlan、面板输入和段落报告；公开原始提取保留额外卖后日、段末估值、
缺量补列及异常合同。`select_time` 的日期列/索引优先级与包含端点行为继续验证。
会话通知失败按实际金融内容验证成功结果，允许发布边界返回既有不可变副本；取消和清理断言保留。
共享测试夹具与合并后的热路径测试保留原场景和断言，不以减少测试覆盖换取源码缩减。
产品契约按当前目录逐项检查来源，不固定历史策略数量；模板、原生图与最小样例覆盖退休目录曾承担的
通用能力。并行回归使用可调度的原生图验证真实任务分派，同时保留跨截面与串并行金融 exact 检查。
行情读取须保留 local CSV 新鲜度、L2 来源校验、日期排序、主键唯一性和 OHLCV 完整性合同。
`tests/data/test_market_data_no_database.py` 在独立进程禁止导入 SQLAlchemy/MySQL 驱动并运行真实离线引擎，
同时覆盖单股 Parquet 读取、配置列缺失和全市场可用性一次读取；MySQL 后端及其专属门禁已随代码退役。
附加列使用 `panel.daily_fields` / `PRICE_PANEL_DAILY_FIELDS`；Web 运行配置与缓存身份使用相同键。
成交原始遍历共享后，ledger/Web 仍分别验证日期转换、订单数字后缀排序、
风险成交去重、同日双向成交、数量/价格精度、非有限值及缺失费用，输入帧不可被改写。
共享风控执行须逐入口对照数量、卖后现金与权益、手数容差、拒单、风险事件和日末快照。估值与报价取自各账户。
资金试算直接使用费用计算的现金变动，回归覆盖最小佣金、手数容差、日终估值和成交记录。
净值回退与旧式收益率路径共用持仓、执行标记和日收益内核。风控阈值回归检查净值等于阈值、回撤等于阈值及关闭风控的边界。
关闭风控的离线净值路径仍受运行时导入预算约束，回归同时检查风控模块的按需加载。
净值与现金账本的职责调整须对照完整帧、attrs、dtype、行序、成本与成交账本、计算模式及 JIT 编译和告警生命周期。
旧式收益率扣费的输入来自成交价格列。策略工具失败分支汇合须保留返回与每次产物写入的内容、顺序和 campaign 记录。
持仓投影对照完整 payload 的类型、键/行序和输入帧，覆盖初始资产、费用、显式 None 与日收益回退及空动态持仓。
作者回测反馈直接读取当前 `RunResult` 的 typed payload；single/curve/assess 的正常结果与缺失输出默认值
由 `test_agent_strategy_backtest_tool.py` 覆盖。验证 case 由 service 直接运行，现有会话注入、配置隔离、
指标序列化与错误反馈通过 `test_strategy_validation_service.py`，导入边界检查实际 owner。
批量调度合并须对照子结果 JSON、CSV、checkpoint、完成顺序和中断清理；单 worker 不套用多 worker 的
内存预算或 `KERNEL_THREADS` 覆盖。catalog metadata 复用同时核对完整 payload、字段顺序和状态回退，
只减少同一 snapshot 的重复读取，不放宽输出白名单。
数据更新去除跨模块状态桥后，CLI 覆盖、逐标的重试、token pool、缺口回补及 SQL/upsert 仍通过
`test_update_data*` 的无真实服务合同验证；配置由入口持有，日期查询和接口声明在原有 storage/client 验证。
离线 smoke/owner 捕获去重须核对配置、模式、调用顺序和真实 fixture 金融 digest；保留各自的
策略重载、动态目标政策、产物发布、异常与 reset 作用范围，不用 smoke 成功替代 exact 验收。
任务存储收口须验证列表过滤/顺序、外部取消事务内授权、缺失/过期任务、取消与完成竞态，以及跨实例
幂等预算和旧 worker 拒绝。取消请求不改写 payload 的租约时间，不能借取消动作复活已过期 owner。
旧租约提交进度时须核对任务仍在运行，回归覆盖终态记录与记录已删除两种情况。保存后的元数据更新须核对指定任务已结束。
详情读取、槽位统计、取消、worker 更新和准入发现租约过期时，SQLite 任务记录均写入 `status=failed`。旧过期记录的状态修复保留心跳、结束时间及清理标记。
隔离恢复还须核对容器删除顺序、删除后 owner/名称/running/记录变化与损坏 JSON 的拒绝；追问验证
预检后状态变化、并发 FIFO/序列及 16 条队列边界。事务差分包含真实 execute/commit/rollback/close
事件和注入故障，保留早返回提交、显式回滚与仅关闭的不同政策，不把这些轨迹归一化成同一种清理。
manifest 归并继续核对 JSON 字节、必需/可选产物、hash/CSV 行数阈值、写盘及失败清理顺序；比较器
同时核对完整 findings、字典/列表顺序、数值类型、legacy case、非有限样本与 deferred/fatal 规则。
汇总表 schema 归并须保持 replace 时的 DROP、CREATE、列/主键检查及缺列 ALTER 的 SQL 与事务顺序，
不使用真实数据库写入验证源码结构调整。

## 策略生命周期验证

日常 `web_strategy_drift --current-catalog` 按当前 `config.ini` 发现 owner；信任清单只控制执行准入。
新增、剔除和独立参考漂移仅作诊断，活动条目缺源码、语法/Strategy 声明错误、非法模块或引擎仍失败。
显式 `--check-baseline`/`--update-baseline` 独立处理冻结来源，不与当前目录模式混用；正式配对合同不变。
框架使用 builtin/模板及 `tests/support/strategy_cases/` 的最小能力样例，当前 owner 另作参数化 exact 检查；
不复制完整业务策略，也不要求同名 CLI/Web 公式一致。覆盖目录增删、描述绑定、配置引用、图/hook 和目标仓位。
retired-panel 默认检查模板、builtin/validated、CLI 已配置来源及活动 Web；`--include-drafts` 显式诊断其余草稿。
`verify_changed` 仅对 Git 确认的纯删除改用目录/描述/配置引用检查；未知缺失及新增修改仍要求真实目标回测。
本地格式检查只选本次源码，格式配置变更和 required CI 仍检查全仓。金融不变量始终生效。

## 金融因果性与成交规则专项回归

- `tests/data/test_panel_native_selection.py` 固定信号日输入，改变未来 OHLCV 或删除 next row，要求 TopN 不变。
- 同一专项还以独立全排序核对 `float16/float32/float64/int32/uint64` 的多键 TopN、候选扩展、
  无效值置后及串并行 exact；保留现有 `float64` 转换和股票代码最终破同分语义。排序仅对当前候选行
  转换 dtype，稀疏选择的临时分配不得随无关面板行数增长；内存回归覆盖主键预选与最终稳定排序。
- `tests/backtest/test_execution_quote_contract.py` 覆盖成交阶段、主板/ST/创业/科创/北交所，以及分配、broker、
  cash、风险和 fixed-rebalance 的共同规则；禁止用盘中低价或收盘价决定开盘能否成交。
- `tests/data/test_pit_universe_causality.py` 验证一次性区间对齐、未来记录追加不改历史、缺名称 fail closed、
  串并行横截面资格一致，以及 ST 行的报价和卖出信号保留；broker 与 slot_broker 均覆盖持仓变为 ST、
  开盘跌停阻挡卖出、保留尾部空槽日期后再从完整行情重试退出的端到端场景。
- 旧 TopN 预检配置与全局 ST 注册接口被删除，不保留旧行为。上述正确性修复允许修正历史错误结果，
  不能作为性能重构“旧结果 exact 不变”的证据；修复后的同输入、同路径结果仍须可重复，
  性能 baseline 和 required CI 不得因此放宽。

### 成交量参与率

支持参与率控制的现金账户通过 `backtest.constraints.volume_limited_qty` 限制已按资金和手数算出的股数。
启用时，缺量、非有限值和非正值均对应零容量。单独关闭停牌检查仍执行参与率限制；同时关闭两项检查时，缺量本身不阻止下单。
broker 与 slot 影子账本固定按状态变化、策略成交回放、风控先卖后买、日终估值和费用归集推进。
回归覆盖卖出为回补提供资金、成交量限制、风险事件关联、独立的日终估值与全空仓重入时的槽位资金划转。

```powershell
python -m pytest tests/portfolio/test_risk_buy_constraints.py tests/portfolio/test_risk_recovery_eligibility.py tests/portfolio/test_broker_risk_shadow_ledger.py tests/portfolio/test_slot_broker_shadow_ledger_accounting.py tests/portfolio/test_slot_cash_regressions.py -q
```
跨引擎回归核对成交日期、股数、现金和 `volume_limit` 拒单。命令为
`python -m pytest tests/portfolio/test_quote_exhaustion.py tests/portfolio/test_risk_recovery_eligibility.py -q`。

### 日线 ST 买入资格

普通 panel 的 `exclude_st=1` 以信号日历史名称限制新买入及合资格横截面，并在执行日检查新增仓位。
缺少整列历史名称时读取失败，单行名称缺失时只关闭该行买入资格。显式 PIT 股票池使用可见时间。
验证包含戴帽、摘帽、已有持仓在跌停后卖出、次日开盘失去资格，以及普通与常驻批量路径逐行一致。
普通与批量行情在启用 ST 过滤或使用 PIT 股票池时，都须在封存后保有逐行买入资格。
准备阶段把资格要求传给 `EngineRequest`。要求资格的请求在 `QuoteStore` 缺列或资格数组的类型、行数不符时抛出
`DataValidationError`。风控回补使用成交日资格。`False` 产生 `execution_ineligible` 拒单，要求资格的回补买入
报价缺少布尔 `buy_eligible` 时抛出 `DataValidationError`。卖出按卖出约束执行。
回归对照引擎注册表检查全部支持模式，覆盖 Panel 完整但 `QuoteStore` 缺列，以及 `broker`、`slot`、
`slot_broker` 的减仓、回补、重试和关闭过滤的对照。固定权重调仓使用显式配置的标的。
运行 `python -m pytest tests/data/test_batch_panel_inputs.py tests/backtest/test_execution_quote_contract.py tests/backtest/test_prepared_backtest.py tests/portfolio/test_risk_recovery_eligibility.py -q` 可复现入口与风控合同。

## 动态目标仓位计划的验证边界

[动态目标仓位重构计划](../architecture/DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md)
当前为 `IMPLEMENTING / CLI CURVE + ASSESS, WEB CURVE`。绝对权重、无槽位计划、共享纯特征入口、broker 的
结算/预算、逐日动态执行与实际账本 `assess` 已有定向测试及离线集成覆盖。标准 V1 session/CLI 的支持只限
受限 `curve/assess` 合同。两种模式共用策略声明的实际账户风控，Web 策略库回测使用 `curve`。
运行 `python -m pytest tests/portfolio/test_dynamic_target_risk.py tests/portfolio/test_dynamic_target_cli.py -q`，
可核对收盘观察、下一官方交易日开盘减仓、受阻重试和新目标恢复买入。开关与适用范围见
[实际账户 NAV/DD 风控](../../strategies/templates/reference/target_weight.md#实际账户-navdd-风控)。

- 目标权重、全空仓、不调仓、现金/持仓不变量和时点因果性必须全量校验，不受 Pydantic 行级抽样控制。
- 策略提供通用公式，框架按调仓日计算；账户相关目标必须基于实际成交后的账户，不得用前一目标
  冒充实际持仓，也不能预先用整段历史生成依赖账户反馈的权重表。
- 动态合同显式区分空组合清仓、`None` 不生成新目标、非法输出和函数异常；低总敞口不隐式归一化为满仓。
- `tests/portfolio/test_dynamic_target_weights.py` 覆盖新合同和确定分配，旧 `validate_target_weights()` 保留其
  非空/正敞口及可选归一化语义；`tests/portfolio/test_dynamic_target_weight_plan.py` 覆盖无槽位编译、provider
  互斥、只读配置和特征 prefix causality。二者加入完整作者门禁，不替代原有覆盖。
- `tests/portfolio/test_broker_dynamic_settlement.py` 覆盖仅由真实 fill 更新的可卖数量、当日加仓后的减仓、
  reset、逆序日期拒绝及预算买入。底层 `SimpleBroker` 的 `enforce_t1` 仍是显式 opt-in；direct
  broker runner 会按非日内卖出或 `shift_t1_sell` 执行策略自动启用结算约束。`tests/portfolio/test_dynamic_target_runner.py`
  覆盖官方交易日调度、收盘决策/次日开盘成交、数量冻结、重试、加减仓、清仓、窗口末和 prefix
  causality，并验证 `assess` 使用实际成交账本与终端实际标记处理未平仓库存。
- 现金槽位和两种风控回放按交易日验证可卖股数，使用已结算库存与公司行为锁仓计算实际减仓。
  `tests/portfolio/test_corporate_action_accounts.py` 和 `test_dynamic_target_runner.py` 覆盖目标权重引擎的
  除权估值、应收红利和新增股解锁。换手率以成交额及人民币账户权益核对，并计入风控成交。
- 收盘建仓后下一交易日收盘卖出满足 T+1。禁用日内回转时，末日未结算股份按期末行情估值。
  盘后固定价格卖出同时核验配置板块和本轮实际股票代码。单股结果在诊断中标明未扣费用的信号投影口径。
- `tests/portfolio/test_dynamic_target_orders.py` 覆盖受阻卖出不预支资金、比例缩量后的剩余买单重试、PIT
  新买资格（包括 ST 类状态）在执行日变化时只阻止加仓而不阻止减仓、涨跌停方向性拒单、缺开盘报价、
  T+1、板块手数、最低佣金和现金不足。日终成交量参与率不属于严格开盘路径的已知输入。
- 目标、约束后的执行计划与实际 fills/现金/持仓分别记录；验证 T+1、部分成交、失败重试、新目标替代、
  费用、缺行情估值及窗口末仅估值。未来行情修改不得改变历史目标和成交。
- 声明式分配的缺行情持仓占位行必须保持 eligibility 为布尔 false，不得因拼接空值使整列变为
  object；真实行情行的非法 eligibility 仍须拒绝。`tests/portfolio/test_dynamic_target_context.py` 覆盖三种分配法、
  自定义资格列名、整日缺行情及非法 mask，`tests/portfolio/test_dynamic_target_runner.py` 以手算账本验证缺行情期间
  无成交、沿用账户历史估值及恢复行情后的次日开盘执行，不伪造当前 OHLCV。
- `tests/portfolio/test_dynamic_target_cli.py` 在离线 panel 上验证 `--target-weight-curve` 和
  `--target-weight-assess` 发布的 `portfolio_targets.csv`、`portfolio_intents.csv`、`portfolio_fills.csv`、
  `portfolio_positions.csv`、`portfolio_daily_state.csv`、`target_weight_program.json` 与实际交易段摘要，并验证
  generation catalog 条目。`tests/web/test_dynamic_target_weight_web.py` 另验证 Web reference 的配置/fingerprint、
  目标/实际持仓投影、全现金快照、拒单原因和缓存 payload；它只覆盖 Web 的 curve-only 入口。
- 严格 `next_open` 路径的无交易检查使用开盘阶段可用性；它不得读取 D+1 的最终日成交量。
  `trade_constraints.enable_volume_limit=True` 因需要日终量而由 dynamic preflight、preset 和 runner 拒绝。
- 动态目标权重的配置校验、运行预检和作者配置覆盖共用执行约束。
  `tests/portfolio/test_dynamic_target_preflight.py` 覆盖原始配置有效但准备好的执行策略不符时的拒绝行为。
  `tests/backtest/test_engine_composition_capabilities.py` 验证 Web 可直接生成覆盖参数并保留选定的同类引擎身份。
- 旧五种引擎的受影响行为使用同输入、同配置的 financial exact 回归；新功能使用独立手算账本和
  行为不变量验证。新动态组合不要求与固定槽位产生相同收益。
- 作者公共面和六个 canonical 命令扩展必须保留完整 `tools/llm_authoring_gate.py`；不能以新增示例
  compile/backtest 替代原有 rule/factor/panel、结构化产物及 offline 覆盖。
- 正式性能资源不足可保留 `DEFERRED_RESOURCE` 并继续局部开发，但不得关闭内存保护、把 quick/
  fixture/部分样本当正式通过，或消除历史真实回退。最终发布仍需绑定最终源码的完整必需证据。

## ESWA V4 protocol

ESWA 实验层使用独立的 `tools/eswa_protocol_audit.py`，不把 pilot 输出当作正式金融证据。`role=formal`
要求固定的 candidate-evaluation budgets、objectives、replicates、日期窗口、PIT snapshot、universe
identity、成本模型、primary endpoints 和 multiple-comparison method；任何缺失或 hash 不匹配都阻断
formal run。实验入口、trajectory schema、候选 freeze 和一次性 OOS claim 见
`research/papers/paper_submission/ESWA_EXECUTABLE_PROTOCOL.md`。

## 共享基础实现的成对验证

因子域的键、日期、OHLCV、标签 horizon、store 封存和产物身份校验不采用行级抽样。
`tools/factor_research_gate.py` 持续覆盖作者工具、评价、组合、可视化、研究报告及 Web 只读合同。
因子图表导出直接使用无界面画布，输出内嵌 PNG 的 HTML；回归覆盖四种图表不创建 pyplot 窗口、
不切换调用方后端，并在成功和失败时恢复样式设置，不能依赖桌面 Tk/Tcl 安装使测试通过。
作者回归对八种模板执行参数覆盖后的 scaffold/check/evaluate，验证配置与图参数同步、源码
重新加载和非法输入不生成伪成功结果。组合回归检查追加未来日期不改变历史正交化输出。
报告回归覆盖共同日期配对、HAC 诊断的不足样本状态、跨合同分组、缺失 IC 的日期对齐，以及
失败后旧产物和混合运行身份拒绝读取。HAC p 值仅为未校正的探索性统计，不代替正式验证。
前端因子专项验证多 horizon 分线、日期排序、缺失断线和刷新/路由切换后的过期响应隔离。
分层回归还检查 Q1-QN 的稳定顺序、完整与部分分位日期隔离、成员更替和前瞻标签重叠标记；
暴露回归检查 OLS/WLS/分组 R2、残差、前后相关性、秩亏和严格 JSON 编码；衰减回归检查
参考期、保留率、趋势和半保留阈值。上述研究统计不作为可执行净值或正式样本外证据。

`core.numerics.array_ops` 的确定性分组、稳定并列排名、有限样本 rolling 与拓扑排序由
`tests/data/test_array_ops.py` 及策略/因子专项共同检查。rolling 备用路径使用按股票边界限制的 Pandas
窗口与补偿累积，即使 Numba 不可用也须与原始作者公式逐项 exact；测试覆盖非有限值、组边界与 prefix 因果性。
Web 配对验收的 worker 只从选定源码树解析产品模块，不允许 editable-install finder 从当前 checkout
补入 baseline 缺失模块；导入归属检查使用实际路径包含关系。因子只读配置合同还须与因子运行配置保持
默认值、section 优先级、规范哈希和运行字段一致，Web 不导入因子执行对象。

`core.contracts.factor_authoring.FactorAuthoring` 是结构化服务合同，不是新的数据转换层。
模板与组合 blueprint 必须使用 host 显式注入的服务；模板列表、参数透传、repo root、
脚手架授权、比较响应与原 schema 由 `tests/web/test_factor_templates_api.py` 检查。
该测试与因子 authoring 测试进入完整 `llm_authoring_gate` 的共享因子清单；
`tests/architecture/test_dependency_graph.py` 同时禁止主体反向依赖和三个业务间的实现导入。

费用和风险去重必须保留现金、股数、slot 所有权、部分成交、T+1、缺行情估值和成交约束；
broker 与分段评估共用加权统计，但风险比率来源独立。六种内置 preset 和各自受支持的
curve/assess 组合须与工作区基线成对比较，不能用 owner 的 legacy 测试代替全部引擎。
路由见 `config/change-impact.json` 与 `docs/CHANGE_RECIPES.md`。

### Web 策略报告样本区间

报告读取对应回测记录的 `strategy_meta.validation`（策略模块 `STRATEGY_META.validation` 快照），支持训练字段 `train_period` / `in_sample_period` / `is_period` 和测试字段 `test_period` / `out_of_sample_period` / `oos_period`。区间须为两个有效日期且起止有序；缺失显示“未披露”，错误显示“声明格式无效”。不得用回测区间或净值覆盖区间补填。整体回测指标不作为独立样本外结果。定向回归：`python -m pytest tests/web/library/test_library_reports.py tests/web/library/test_library_health_regressions.py`。


2026-10-28 横截面统一改造：只接受 `cross_section_specs`，旧声明及执行入口删除；存量策略显式迁移原
数学口径。共享样本合同覆盖资格、掩码、缺失、分组、分母、权重和类别暴露。FeatureGraph 日期分块保留
资格掩码，串并行共用计算核。专项测试覆盖并列名次、人口/有效分母、OLS/WLS、类别编码、缺失与秩亏、
依赖顺序、同日边界和 panel 单股只读投影；默认策略保持中性，原生产迭代与停止条件保持。
本轮用户明确采用精简金融验收：在冻结输入、日期、股票池、费用和组合设置下，比较累计收益率和实际
交易段笔数；动态目标权重从实际成交和窗口末标记投影，不能把曲线摘要未采集的零值当作有效计数。
该精简报告不代表完整金融 digest 或正式 release 验收；quick 只验证测量链，性能收益需独立实测。

本轮本地收口证据见 `output/tools/cross_section_runtime_20261028/completion_status.json`。
最终作者门禁 795 项、边界 133 项、Web 回归 764 项通过（Web 另有 2 项跳过），panel 单股端到端
用例确认完整股票池及金融指标保持。未声明横截面的策略不加载可选计算模块，原 139 模块启动预算保持。
锁定依赖 `msgpack` 更新到 1.2.3 后，`.venv` 的 101 包审计为零漏洞。完整本地 quick 门禁通过前 17 项，
仍被本轮开始前已存在的 `capture_web_protocol_pair` 复杂度 41（门槛 30）阻断，不能声明全门禁通过。
此前快照的 29 策略两项金融指标全部一致；最终源码重新冻结在
`output/tools/cross_section_runtime_20261028_final_v3/`，重放仍为 `DEFERRED_RESOURCE`。
资源恢复后运行该目录的 `replay_final.py`，保留 2 GiB 物理内存和 7 GiB commit 启动保护。
同目录保存最终 50.4 万行内核测量原始值：4 线程中位耗时约 0.182 -> 0.131 秒；单线程基线
波动较大，未形成可靠收益结论。这些是内核测量，不是完整 Web 端到端性能验收。

## 持仓证券归属与缺行情估值

2026-11-08 的缺行情修复由 `tests/portfolio/test_quote_exhaustion.py` 覆盖实际 legacy、slot、slot_broker 与
broker 入口：行情提前结束后保留证券和数量；无效卖出价延后到旧证券的有效开盘价；未卖出前禁止复用
其估值；正常换股缺收盘价时使用新证券自己的价格。legacy 的 Python/JIT 必须在同一前置身份校验下
拒绝非法跨证券序列，不能通过把 position 改为零来恢复运行。候选输入无有效成交时不得产生手续费。

现金执行的代码变化不能自行生成待卖出；外来证券的卖出信号不得作用于旧持仓。
费用开启和无费用对照必须分别从原始行情、证券代码和信号数组开始，不能共享执行后改写的数据。
curve 和 assess 传递同一 QuoteStore，覆盖缺行情持仓和真实卖出后的费用、净值及交易段。

broker 的期末交易段使用实际账户快照中的证券、数量与估值价，并标注 `window_end_mark=True`；
其 `卖出日` 为兼容字段中的估值截止日，不表示卖出成交。没有期末标记的独立 fills 重建只返回已平仓
周期；要求期末标记的调用缺少数据时明确失败。历史论文冻结产物仍按各自冻结协议解释，不回写旧证据。

相关回归包括 `tests/portfolio/test_assess_broker_fill_reconstruction.py`、`tests/portfolio/test_assess_broker_mode.py`、
`tests/portfolio/test_slot_cash_regressions.py` 和 `tests/portfolio/test_netvalue_invalid_quote_regressions.py`。
改动还须经规划器选择 offline、perf quick、hotpath quick、定向类型及文档合同验证；quick 不构成性能非回退证明。

后续成交约束补充：`tests/portfolio/test_quote_exhaustion.py` 同时覆盖 legacy Python/JIT、slot、slot_broker 的
普通收盘卖出、next_open 卖出及无效收盘价后的开盘重试。跌停和零量期间不能释放槽位、买入替代证券
或收取卖出费用；连续受阻后只在旧证券恢复可成交的开盘执行一次，之后才允许换股。
`require_next_bar=False` 不能绕过这些检查。执行日 `pre_close` 优先、当日 ST 名称、显式关闭约束的
对照亦须覆盖。JIT 包装器将同一 cfg 传入前置判定，直接调用缺 cfg 时明确失败；纯收益算术用例显式
使用关闭交易约束的 fixture，不以缺失配置代表生产政策。


### 交易评估统计回归

`tests/portfolio/test_dynamic_target_risk.py` 用实际成交复核两次往返的胜率，其中一笔在入场当日收盘触发清仓，次日开盘卖出。窗口首日的加权收益也须使用窗口前决策已经生效的仓位上限。

`tests/backtest/test_assess_weighting.py` 和 `tests/portfolio/test_assess_broker_mode.py` 覆盖现金槽位半仓下的回撤停仓、日内清仓、候补成交和缺少入场日记录的历史日报。`tests/runtime/test_application_assess_summary.py` 用不同交易笔数的两行摘要验证盈利笔数、平均收益和历史字段兼容。字段定义见[交易评估统计口径](../handbook.md#交易评估统计口径)。

### 交易日定时更新与失败回收

`web/daily_refresh.py` 是 Linux 宿主机 supervisor，`web/daily_refresh_worker.py` 是其私有子进程边界，
复用共享维护互斥、正式行情更新器、公开租约 binding 与 Web 回测队列。定时器固定 Asia/Shanghai
20:00，交易所日历 gate 不用工作日近似；行情 manifest 未到目标日时不得进入回测。
`tests/web/test_daily_refresh.py` 覆盖休市/未知日历、跨时区目标日期、更新先后关系、过期行情拒绝、
已更新幂等、当前起点继承、新策略加入、失败策略局部重试、手动取消、已有任务等待超时，以及异常
恢复时按日期和源码/配置一致性复用成功结果。真实隔离 fixture 运行 supervisor 子进程、正式队列及
两个不同 PID 的策略 worker，校验正式 generation、日期、进程退出和槽位回收。

`web/maintenance_common.run_command` 使用单调时钟，同时支持总超时和无输出/进展超时；
终止时清理观测到的完整子进程树和进程组，再等待退出。回归创建另建 session 的子进程并连续
执行两次，确认第一次清理结束后才可重试；失去所有权也终止进程。systemd 的整个 cgroup 清理和
OOM/异常有限重启为宿主机补充边界；配置用 `systemd-analyze verify` 检查。上述 fixture、quick
perf/hotpath 及日历只读探测不代表未来定时触发或真实全市场更新/全量回测已成功。


### Web 研究操作连续性（2026-10-18）

前端专项覆盖生产与 AI 问题草稿的关闭/重载恢复、运行中继续编辑、流式回复的阅读位置保持、桌面非模态分析、Markdown 原始 HTML/危险链接不执行、保存筛选与关注的恢复，以及离开页面后的任务状态同步和完成通知。任务断网保留未知状态，部分成功不标记为全部成功，生产未达标不显示为达标。

`researchPreferences.test.ts` 和 `StrategyAssistantPanel.test.ts` 额外模拟 HTTP 环境缺少 `crypto.randomUUID`，验证保存/更新/删除视图、提问及失败重试保留同一请求 ID；请求 ID 创建失败也应保留问题并释放发送状态。偏好测试模拟存储写入失败，验证新组件挂载不会用旧存档覆盖本次关注与保存的视图。`workspaceTasks.test.ts` 验证延迟响应不能覆盖已完成/取消状态、恢复已移除记录、污染新一轮 AI 分析或在停止跟踪后发布通知。这些模拟交互测试不代表真实 AI 服务或回测执行验收。

目录与任务交互回归还覆盖两层工具栏内保存/恢复筛选、侧栏拖动边界与键盘调整、收起保留选择及刷新恢复；预览不把缺失回撤显示为零。`TaskCenterDrawer.test.ts` 验证排队/资源等待/未达标/失败/完成/取消标签、同步中断时保留旧时间，以及真实 Teleport 下的焦点循环、Esc 关闭和背景恢复。浏览器按 320/390/768/1024/1440px 亮暗主题核对控件横向边界、保存浮层、行内预览和抽屉键盘操作，证据位于 `output/tools/web_interaction_polish_20261106/`；API 为明确标记的模拟响应。

策略对比验证统一日期写入每个策略的 `date_overrides`、成功结束后刷新结果，以及 409 冲突不跟踪为本次提交。日期相同不代表成本、引擎或其他研究配置相同。

净值区间摘要、目录和详情框选及日期编辑器以同一组净值验证首日基准。初始净值为 1、区间从回测首日 0.90 升到 0.99 时，收益为 −1%，最大回撤为 −10%。从后续日期选起时，基准为该日净值。

绩效图日信息由 `chartDayDetails.test.ts` 验证完整序列的相邻交易日收益、初始净值、缺失值、空仓/缺失日期区分、重复股票合并与盈亏按成本加权。部分槽位缺少盈亏时不展示不完整合计，缺少成本时不伪造合计比例。`NetValueChartPanel.test.ts` 验证提示框的盈亏金额/比例、名称转义、日期切换、异步到达后原位刷新、加载失败和版本不一致；`StrategyDetailPage.test.ts` 验证首次请求合并、显式重试以及慢摘要不会覆盖已加载历史。只读真实 API 的桌面/手机浏览器核对与截图位于 `output/tools/chart_day_details_20261106/`，不启动新的回测。

浏览器截图、脚本及报告位于 `output/tools/ux_workflow_20261018/`，检查亮暗主题下的桌面/手机布局与核心操作。策略只读 GET 使用现有服务，生产、AI 与回测提交使用明确的模拟响应；这些证据只证明界面交互，不构成真实策略生产、诊断回测或部署验收。required CI 与既有覆盖率门槛保持不变。

## 主线与服务器集成验证

`tests/web/test_server_panel_online.py` 保留逐交易日下载、进度与缓存场景，`tests/data/test_update_panel_online.py` 覆盖主线完整构建、额外字段与键不变量。`tests/web/test_codex_project_service.py` 与 `tests/web/test_codex_project_session.py` 保留项目会话的内存、计数、恢复和真实 offline 回测，`tests/web/test_codex_service.py` 及原生研究专项继续验证主线入口。普通 hooks 自动编译替代旧的强制手写图断言，低内存公式和只读输入测试继续执行。部署与功能清单见 `docs/architecture/SERVER_MAIN_INTEGRATION_2026-11-09.md`。


## 行情复权配置验证

`panel.price_adjustment` 仅接受 `none/hfq`，默认 `none`；INI、环境变量
`PRICE_PANEL_ADJUSTMENT`、程序覆盖与 Web 策略配置共用同一字段。`hfq` 在股票行情读取边界
按当日 `adj_factor` 转换 OHLC、`pre_close` 及已请求的价格限制列，不使用窗口末因子。
缺列、缺失/非正/非有限因子、无效 `pre_close` 和乘法溢出/下溢都拒绝，不回填或用 1 替代。
因子只在读取时应用，Parquet 与本地 L2 保留原始行情；量、金额、资金流和比例字段不转换。

`tests/data/test_price_adjustment.py` 使用拆股手算样例覆盖价格连续性、跨股票与窗口 prefix/suffix 一致性、
本地与 Parquet 单股、指数保持原口径、异常因子/参考价、原始输入隔离，以及 raw/hfq 往返切换下的
hot view、原始 L2 和批量缓存隔离。显式单股价格缓存统一应用复权，已复权输入不重复乘因子，
与配置相反的口径会拒绝。计算节点身份也包含复权模式，不能从同一原始 snapshot 复用另一模式的特征。
完整离线回测要求拆股原价按因子复权后与连续参考价的金融 digest exact 一致。
配置专项覆盖加载优先级、环境指纹失效、Web override 与结果缓存身份，以及现金股数账本和成交量
参与率约束的明确拒绝。支持范围及使用方法见[复权行情](../configuration/README.md#复权行情)。

## 远程策略发布工具

`tools/publish_strategy.py` 是现有 Web API 的客户端，不新增服务端权限或策略执行入口。
本地包冻结配置、描述和一个自包含 Python 模块，复用 `validate_strategy_package` 及描述 manifest 的源码哈希校验；
校验后的相同字节以固定文件顺序、时间戳和权限生成 ZIP，再经现有上传 API 在服务端复验。
离线 `--dry-run` 不要求网络或令牌。凭据仅通过管理令牌请求头传递，不进入包或发布报告。

离线迁移批次复用同一安装校验。候选目录与回退绑定须指向相同的策略字节及 SHA-256。
打包期间发布绑定发生变化时，将该配置记录为受阻。同一批次再次预备时核对全部写出文件，
发现内容变化时保留原批次并报告错误。 [迁移预备](../../tools/README.md#发布策略迁移预备)

客户端默认拒绝远程明文 HTTP、携带账号/查询参数的基础 URL 和所有重定向；证书校验不关闭。
新策略默认不覆盖，同名更新必须显式指定 `--overwrite`。上传/回测 POST 不自动重试，网络异常保留不确定结果说明。
回测受理后持续使用服务端返回的同一个 task id，核对状态归属与终态；失败或取消不能报告为成功。
等待时限不取消服务器任务，报告保留已知编号和最后进度，供 `--task-id` 查询。
指定 JSON 报告时在轮询前先原子保存受理回执，最终更新同一路径；标准输出保留为单份最终 JSON。

定向回归为 `tests/release/test_publish_strategy_package.py`、`tests/release/test_publish_strategy_client.py` 和
`tests/release/test_publish_strategy_tool.py`，并持续纳入完整 `llm_authoring_gate`。
覆盖源码绑定、可移植路径、大小/符号链接边界、包快照一致性、敏感文件排除、令牌脱敏、鉴权失败、
重定向拒绝、任务归属、失败/超时退出码，以及临时本地 HTTP 服务上的实际上传安装、显式覆盖归档和任务提交/查询。
HTTP 集成中的任务响应为受控模拟，不构成服务器真实行情回测或性能验收。上线前还需验证目标服务器的
HTTPS、管理员令牌、行情完整性、运行环境兼容性和执行准入。

### 本地发布配置切换

迁移保留原生成源码和历史 generation 的绑定证据。发布描述的 `source.original_file` 记录原模块路径。
统一目录审计依据原路径、描述 SHA-256 和源码字节核对迁移副本，并要求验证为同源的发布条目绑定共享模块。
发布名称及旧 CLI 别名解析到配置绑定的源码。`tests/strategies/test_unified_strategy_library.py` 覆盖旧副本识别与共享绑定。

可信部署登记按原路径和原 SHA-256 对照后迁移到新路径，逐项验证 Web 仍选择同类执行端口。
远程上传包持续遵循 `validate_strategy_package`。切换及回退同时验证 CLI 编译计划、Web 目录和当前回测 generation。

Web 输入协议由 `tests/authoring/test_codex_input_policy.py` 核对后端与前端共享样本，`CodexPage.test.ts` 验证新名称固定权重和动态权重预设的选择、模型要求及提交字段，缺少协议时拒绝提交。`tests/web/test_library_owner_patching.py` 验证真实 owner 在异常退出时恢复各自原值，并恢复原先不存在的属性；代理只读，测试通过 `patch_library` 替换真实 owner。组件与请求合同测试不替代真实浏览器、模型或容器验收。

本轮完整运行及修正复验的范围、统计和环境阻断见[六引擎装配扩展收尾记录](ENGINE_COMPOSITION_CLOSEOUT_2026-11-17.md)。原始失败运行与后续复验分开记录，不能合并统计为一次完整门禁通过。
Windows 符号链接九项已在 UAC 管理员 Python 进程中全部通过，四个完整测试文件为 54 项通过；复验前核对文件与目录符号链接的 reparse tag、目标解析和文件内容。权限仅用于验收进程，未修改生产代码、测试安全断言或永久系统设置；原始 JUnit 与命令见该记录的本地权限复验部分。
同一进程的完整作者门禁结果为 1,314 项通过、1 项既有跳过，离线回测 smoke 通过，总退出码为 0。原有全仓库运行和本次本地补验分别记录，远端 CI 仍按用户要求暂缓。

任务展示回归由 `CodexBriefPanel.test.ts`、`CodexRunCard.test.ts`、`PortfolioRulesDemo.test.ts` 与 `CodexPage.test.ts` 覆盖：同语义新预设提交后按能力展示固定条件、阶段和适用指标，`demo_kind` 选择已有演示，未知规则无槽位默认回退。历史请求按已保存字段回显，缺少条件时明确未披露。`tests/authoring/test_codex_input_policy.py` 同时检查演示语义与共享前端样本；不以组件渲染替代浏览器端到端验证。
## 真实行情 profile 口径

`profile_backtest.py --case panel_real` 在读取窗口（含预热期）内按不同股票代码计数。报告的
`requested_stock_count = loaded_stock_count + missing_stock_count`，缺失明细见 `missing_stock_codes`。
`signal_stock_count` 沿用执行模式的原有定义。`stock_count` 保留历史含义，即传给 profile 的股票列表长度。
构建新报告时，`stage_timings_sec` 仅保存秒数，`stage_counts` 保存计数，`stage_bytes` 保存字节数。
`panel_parallel_scratch_bytes` 是调度预算。与旧报告比较耗时时排除已知计数和内存字段。

## 现金分红和送转对账

`tests/portfolio/test_corporate_action_accounts.py` 对 `broker` 和 `slot_broker` 的原始账户及风控账户运行相同的
零税费算例。对账检查登记日资格、现金到账前的购买力、送转股份可卖日期、重复处理和未披露事件；
空事件窗口比较完整金融产物。账户日终满足现金、股票权益市值及应收现金之和等于总权益。
公司行为与真实订单、成交分别审计。字段及支持范围见[配置说明](../configuration/README.md#现金分红与送转入账)。
