# 冻结候选、原生账户执行与独立相似性筛选

作者入口仍为 [AUTHORING.md](../AUTHORING.md)。本页拥有候选产物兼容、公共执行接线及筛选证据合同。
策略公式、横截面和账户语义继续以主框架作者合同为准，没有新增策略语言或账户引擎。

## 公共候选边界

`candidates.FrozenCandidates` 从完成的冻结目录读取 manifest、源码及一个 SQLite 读取快照，
验证来源身份、协议、内容/顺序摘要、结构成员关系与数量，再迭代 `CandidateRecord`。
RunLedger 通过该接口导入任务，不再理解各作者表的专用字段。worker 按明确的作者协议加载源码；
EngineSession 使用实际 execution adapter 构造新的策略及 LoadedStrategyDescriptor。
随后进入原有输入检查、runtime preflight、prepare_backtest、V1 账户执行、提交、报告与恢复链。

三类 payload 保留原含义：schema 1 是固定公式的完整类型化参数；schema 2 是表达式结构和活跃参数；
native 是选择、完整解析参数及装配/合同/计划身份。native 工厂仍自由编写 Python，不翻译成表达式。
每个账户任务独立构造策略和账户上下文。工厂返回仍存活的旧实例会失败。

实际支持 signal panel + curve，固定引擎为 legacy/slot/slot_broker/broker；其他模式、目标权重、
未接通 provider/policy 和 PIT 配置明确拒绝。实际 descriptor 的检查不依赖手填 capabilities。
运行配置、来源、行情或运行时代码/依赖改变后创建新运行，不修改旧身份继续拼接。

原始行情只读复用继续启用。BATCH 的 FeatureBank 和 schema 2 的纯节点缓存保留，完整输入、
上下文、源码及参数依赖进入缓存身份。普通 native hook 逐候选计算；显式纯图及截面节点
按[原生缓存合同](native_cache.md)复用已有节点缓存。StrategyCompilationContext 只复用
无实例状态的编译模板，报告不会把它计为特征缓存命中。

## 计数、参数与版本

`generate-module --count N --variants-per-assembly K` 的 count 始终表示去重装配数，K 默认 1。
候选实例目标是 N×K，manifest 分别记录 requested_count/requested_instance_count，检查点分别记录
assembly_accepted/accepted。参数变体不能补足装配目标。

新库是 `native-module-catalog-v3`，使用 `native-module-program-v2` 身份；MODULE_SPEC 作者协议
仍为 kind=native_composition、schema_version=1。BATCH_SPEC 的 1/2 与 BATCH 候选产物 schema 2
是其他命名空间，数字相同不表示协议兼容。

native 的 describe_selection 必须提供 active_parameters，包括实际使用的特征、决策和政策参数。
默认值也按主框架类型合同校验。参数域先完成类型/范围/有限值和规范化重复校验，之后才进入静态约束。
v3 使用默认 Strategy 的 strategy_parameter_specs 作为公共参数类型来源；所有可能启用的 grid 参数
（包括政策参数）在此声明，工厂实际解析值保持同一套规范类型和参数键。装配是否使用它们由 active_parameters 决定。
仅活跃参数参与公共确定性无放回遍历；非活跃参数固定为默认值，不接受改变其值。
活跃依赖必须由装配选择固定；参数改变装配结构时明确失败，应将这种方法变化建成 choices。
作者声明不构成对任意 Python 的完整依赖证明，需以公式、特征/信号和金融对照验证其真实性。

同装配合法实例不足 K 时整装配不接纳，shortfalls 表保留提案位置、实际合法数、请求数和原因；
rejections 表另存参数静态拒绝。候选表移除了 assembly_id/proposal_index 的单实例唯一约束，改为
装配+variant_index、提案+variant_index 唯一，逐实例保存 description 和编译身份。
参数、实例描述、结构及拒绝内容全部进入摘要。一个装配的候选和游标在同一事务提交，恢复不拼接半装配。

同源码、搜索域、seed、K、运行时和协议下，串行/并行编译及中断恢复的顺序和内容相同。
完成目录才可进入 run；不能向已绑定库追加记录。预算编排采用分轮生成、逐批冻结、逐批执行。

兼容条件如下：

- BATCH 作者 schema 1/2 保持现有 generate/run/resume/replay 入口、参数顺序与身份，候选产物仍为 schema 2。
  更早的 BATCH 候选产物 schema 1 按既有规则保留，在新目录重生成。
- native v2 可只读读取并按原 program-v1 方程重建；来源、摘要、运行时一致才允许 audit/账户执行。
  `read_native(require_current_runtime=False)` 仅供历史内容检查，不授权执行不同运行时的旧库。
- 新生成器只创建 v3。v2 的 generate --resume 必须使用原始工具/运行时；当前版本明确拒绝原地恢复升级。
  保留旧目录、源码和身份，在新目录生成 v3。程序/来源/活跃参数协议改变后身份会改变；对应关系可通过
  原选择和完整参数追溯，不能把新身份写回旧 manifest 或 SQLite 冒充迁移。
- v3 恢复核对完整旧前缀和所有摘要，不重编译旧前缀；audit-module 始终逐实例实际重建编译。

## 规则组织、计算作用域与职责

角色描述使用现有元数据、Operator 和原生工厂，不引入固定阶段流水线。规则不要求包含所有角色，
条件数量与 AND/OR 拓扑由作者决定，执行先后由真实依赖决定。

- 股票池资格在框架 universe/sample 合同拥有；市场准入、入场、退出在相应原生 hooks 或信号公式拥有。
  市场准入默认只阻止新买入；市场恶化时卖出必须显式写成退出条件。
- 特征声明输入、输出和参数。时序按股票内日期排序、保留预热与可用时点；完整日期截面看到明确的
  同日样本。指数/板块序列用现有 reference/timing 合同固定输入与时点。
- 内置排名/中性化的样本、分组、方向、并列、分母、缺失规则归 cross_section_specs；自定义算子的
  同类语义由实际 Operator 回调/说明拥有，scope=date 要求 cross_section，不能在股票分片排名后拼接。
- 先按 sample.mask_col 筛样本再排名，与完整样本排名后在信号筛选是两种接线，保持不同身份和结果。
  评分提供同日优先级，账户政策由 risk_control 等原生声明和账户引擎执行。
- 账户风险状态不是纯特征，不共享策略实例或账户决策。参数变化只复用依赖没有变化的纯计算。
  不新增会改变 NaN、并列或浮点顺序的“等价”化简。

[native_account_demo](../../../research/strategy_lab/workloads/native_account_demo/module.py) 用 BLOCK_NOTES 描述现有函数，
并实际接通样本前筛、正反向排名、中性化、自定义截面、市场准入/显式退出及回撤声明。
这些 notes 本身不授予缓存资格；普通 hook 逐候选计算，显式纯图和截面节点按实际拥有的合同决定缓存资格。

## 运行有效性与按需账户证据

每个候选在账户执行前，用同一编译计划、独立策略实例重算两个完整交易日前缀。
比较有共同主键的派生特征、截面输出、原始买卖掩码和评分。日期、行数和判定随候选及输入上下文保存。
前缀不一致时任务标记为 `invalid`，保留诊断并停止该候选的账户执行。
日期不足、值无法比较、独立外部择时回调未覆盖或历史结果缺证据时，有效性保持未知。
报告只使用有效性通过的已执行结果排名。通过表示所记录前缀的检查结果，正式研究验证需要独立证据。

run/resume/replay 增加 `--export-observations`，默认关闭。该选项进入运行身份，恢复时保持一致。
框架结果层 backtest.result.observations 从最终费用后 sum_net_value 提取日净收益率：首日以初始净值 1
为基准，后续日为相邻净值比减 1。先排序日期、检查唯一键，再分块输出；保留真实零收益，缺失不补零。
筛选窗口从完整序列截取，不重新把窗口首日当初始资本。

框架桥把 256 行一块的压缩 JSON 写入独立 observations.sqlite，提交的任务结果绑定元数据和内容摘要。
SQLite 事务隔离并发写者，失败后未提交到任务账本的证据不会参与筛选。策略 hooks 不写文件。
实际 fills 可用时额外保存日期/股票/买卖方向及 risk fills；不保存全部特征或大型账户中间表。
legacy 未提供 fills 时保持事件未知，不从买入意图推断成交；可使用完整运行的实际分段交易数作为质量提示。
min-trades 在实际 fills 可用时按窗口内不同日期/股票的买入事件计数；否则仅对完整运行使用框架
实际分段交易数。每条选择记录保存计数依据，不能把两者当作完全相同的交易口径。

## 独立筛选与复跑

新增一个命令 screen，原候选库及原运行目录不修改。没有 --enable 时全部保留。
有效性通过的账户才参与相似性计算。显式启用时，已知无效的候选留存诊断并排除，
有效性未知的候选保留为未评估。随后按所选窗口、配置和度量处理精确观测重复与近似冗余。
任何账户执行结果都不复用。全量枚举和金融 exact 验收使用完整原库运行，不带 selection。

```powershell
python -m strategy_lab screen --run <账户运行目录> --output <独立选择目录> --enable --method exact --metric returns --threshold 0.95
python -m strategy_lab screen --run <账户运行目录> --output <另一选择目录> --enable --method lsh --metric returns --threshold 0.95 --pair-budget 100000 --retrieval-budget 1000000 --audit-sample 32
python -m strategy_lab replay --batch <冻结候选目录> --selection <选择目录> --profile <固定profile.json> --output <独立代表运行目录> --export-observations
python -m strategy_lab resume --batch <冻结候选目录> --selection <同一选择目录> --profile <同一profile.json> --output <同一代表运行目录> --export-observations
```

returns 使用严格相同时间轴的日净收益 Pearson 相关性，保留负相关，不比较累计净值水平。
events 使用日期/股票/方向事件集合的 Jaccard 重叠，忽略数量和重复成交，不是成交路径等价。
可显式指定 --start/--end（YYYY-MM-DD）、--min-samples、--min-trades；零方差、样本不足、
缺失/失败/未执行、低交易数、事件未知及时间轴不一致单独标记，未知收益绝不补零。
非完整窗口且缺少 fills 时窗口交易数未知；只有显式 --min-trades 0 才允许放宽该质量阻断。
精确观测重复也只在所选度量、输入、配置和窗口内成立，不称为 Python/策略语义等价。

代表规则可选 --representative first（默认，原候选顺序）或 hash（固定 seed 的候选身份排序），
均不按开发期收益排序。每条只与已经保留的代表直接比较；被剔除的 B 不作为 C 的代表，
因此不会用相似图的连通分量把 A≈B、B≈C 推成 A≈C。

exact 是小规模精算基准；lsh 用固定 seed 的收益符号投影或事件 minhash 在磁盘索引召回疑似代表，
然后精确计算。内存保留最多八条序列和固定大小的 SQLite 缓存，不构造 N×N 矩阵。
pair/retrieval 预算不足时保留候选，标记 comparison_complete=false/status=partial_budget。
--observation-row-budget 默认限制每候选返回/事件总行数为 100000；超限项保留并标记未评估，
不为了满足筛选而截短收益序列。该上限与最多八条序列的缓存共同限制单次分析内存。
LSH 没有无漏检承诺；index_audit 给出确定性前缀样本内精算对数、真实高相似对、召回、漏检和误召回，
不外推全库。所有近似剔除都有直接精算证据，误剔除只相对于所选精确度量评价，不是投资价值判断。

selection.sqlite 保存每条身份、所属原型/装配、保留/代表、类型、度量/分数/阈值、窗口、原因、
质量标记和执行状态。pairs 表保存实际精算对；selection_manifest.json 绑定来源、运行/数据/配置身份、
窗口、资源预算、算法版本及选择内容摘要。独立复跑再次校验选择和冻结库，只导入保留项到新账本。
开发期选择与后续验证分开；选择窗口不能再声称是未参与选择的样本外证据。

## 读取、规模与可移植证据

候选读取/验证归 candidate_catalog 和 native_catalog，生成器复用相同校验；读取不加载编译池。
执行适配器拥有策略构建、预检采样和缓存资源，账户会话不再按作者类型构造缓存。
native 的调度提示按来源及完整参数分组，读取和账本恢复不重新编译每条记录；
audit-module 仍逐条实际重建，worker 仍核验实际合同/计划及完整候选身份。

选择清单以只读 SQLite 事务保存快照，有界页缓存与逐项查询替代全量 Python ID 集合。
新运行身份使用 selection-snapshot-v1 的选择身份/内容摘要/数量，不复制全部 ID。
公开 API 返回的 SelectionSource 需要上下文或显式 close；执行器在所有退出路径释放它。
native 编译传输按每提案 64 条或 1 MiB 序列化记录阈值落临时 SQLite（页缓存 2 MiB），
包括拒绝和合法候选；这是搬运阈值，不限制参数、条件或装配容量。临时文件按所有权及内容摘要校验，
消费后释放；CLI 监督者也清理被终止 worker 的私有临时目录。原有事务、拒绝摘要和实例不足语义保持。

新账本在候选导入的同一事务保存有序任务摘要与数量。该范围按全量、单候选或筛选复跑分别冻结。
report 可按需导出 strategy-lab-receipt-v2，保存只读账本和观测快照、相对工件路径、
实际文件 SHA-256、候选和运行绑定，以及所需运行时摘要。导出和验证都检查任务范围、
最新完成尝试及已声明账户观察的分块内容。历史 v1 可验证原字节和应执行任务数，
结果标记 `task_set_verified=false`。回执处理只读已有运行与候选数据。
仅完整运行可导出。输入变化、缺失、越界路径或绑定不符明确失败。大型输入保持外置，
只有显式 --bundle 才复制 receipt 引用的文件。根目录外的引用会复制进 receipt 私有目录。

```powershell
python -m strategy_lab report --run <完整账户目录> --receipt <新的receipt.json> --artifact-root <工件根目录> --bundle <新的可搬移目录>
python -m strategy_lab report --verify-receipt <可搬移目录>/receipt.json --artifact-root <可搬移目录>
```

可用 --receipt-extra 追加经过确认的基线源码归档或测量文件；拒绝已识别的私有配置和常见密钥文件名。
归档中的内容仍需提供者确认，不能用文件名检查替代秘密扫描，也不要把含凭据的本地配置放进归档。
receipt 验证字节、账本和观察绑定，原 run_manifest 的绝对路径作为原始证据保留。
在新机器运行仍需匹配框架/依赖并创建新 profile/批次/运行，不能修改旧 manifest 伪装恢复。
所有代码/运行时变化继续要求新运行；历史 v2/v3 和 BATCH 产物不原地升级。

## 可复现示例与测量

批量 profile 默认使用单 kernel 线程。显式指定多线程或自动线程时，外层最多准入一个 worker。
同一运行的续跑可调整 worker 数量和内存预算，数值执行配置仍由已绑定的 profile 决定。
单次调用中，第三次领取任务前的内存回收会停止新增 worker。已有 worker 可继续处理任务，
没有可用 worker 时保留待办并返回 `blocked_memory`。

执行 [examples/native_account_workflow.py](../examples/native_account_workflow.py) 可贯通多实例生成、
审计、真实账户运行、中断恢复、精确/LSH 筛选、代表复跑和报告。输入为固定离线合成数据，
默认完整小样本，不构成真实行情或目标设备性能证明。

```powershell
python projects/strategy_lab/examples/native_account_workflow.py --output output/strategy_lab/native_workflow --enable-screen --compare-paths
# 相同来源、环境和配置恢复；资源不足仍保留检查点
python projects/strategy_lab/examples/native_account_workflow.py --output output/strategy_lab/native_workflow --enable-screen --compare-paths --resume
```

生成 measurement.json 记录本次生成 wall/RSS；账户运行 measurement.json 记录整次调用 wall、
采样进程树 RSS 上界和磁盘占用，report 的 timing_totals_sec 单列编译校验、前缀检查、特征、信号、账户与导出。
缓存身份计时为 worker 生命周期累计值，不能逐候选相加。筛选单独记录 wall、RSS、对数和磁盘需求。
原生显式纯图与截面节点的缓存合同、行情注释预算、任务增量计数和固定 1000 候选复现见
[原生缓存与测量](native_cache.md)。普通 hook 保持不缓存；源码/运行时变化使用新批次。
示例同时比较固定同候选/同金融口径的实现路径，以及选择后的实际任务数；少跑任务的耗时变化
不称为相同工作负载的引擎加速。真实行情、目标设备、百万真实账户吞吐与正式性能非回退另行验收。
