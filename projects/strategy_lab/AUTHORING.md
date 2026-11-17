# Codex 批量作者合同

本页是 Strategy Lab 批量定义、模板和工具调用的唯一作者入口。
普通单策略继续使用主仓库 [策略作者入口](../../strategies/templates/README.md)；
金融语义与输入输出不变量以 [主作者合同](../../strategies/templates/CONTRACT.md) 为准。
本页新增同源码 owner 内、显式特征参数驱动的批量特征复用合同，不放宽因果性或账户隔离。

用户要求由 Codex 自由编写、再由组合器装配的自包含原生模块时，先读
[原生可组合模块方案](proposals/native_module/README.md) 及其作者指南、中性模板和任务提示。
该方案由模块自行定义特征函数与装配规则；下文 OPERATORS/search 的既有结构批次不是它的算法限制。
原生模块使用 `generate-module` 生成有效装配，`audit-module` 逐条冻结重建与编译核验；
中性起点为 `scaffold --template native`，规模接线参考为 `--template native-reference`。
百万接线参考为 `--template native-million`；原生编译池采用确定性顺序、单写者，CLI 有整任务内存准入及进程树监测终止。
v3 原生库恢复核对完整候选/装配/拒绝/不足内容摘要，不重复编译旧前缀，最终 audit 仍逐条重建全部候选。
旧 v2 保留原始字节与身份，生成恢复使用原工具/运行时，不原地升级。
先按目标设计足够的真实有效连接；小型参考的 12 种接线不支撑千组任务，参数变体不能补数。
count 按源码支持的连接与原生合同形状去重，参数变体以 --variants-per-assembly 独立指定，默认 1。
生成/审计保留 generate-module/audit-module，完成冻结库共用 run/resume/replay 的真实账户链。
固定输入 preflight、完整实例身份及恢复继续有效，生成条数不能记为已完成回测。
新 native v3、旧 v2 只读兼容、活跃参数和独立筛选合同见 [候选执行](docs/candidate_execution.md)。
原生纯图的跨候选缓存沿用主框架 FeatureGraph 合同；普通 Python hook 保持逐候选计算。
输入身份、时序标准差自由度、行情预算与固定同候选测量见[原生缓存与测量](docs/native_cache.md)。

## 接收任务

先固定用户给出的日期、股票池、数据版本、引擎、费用、交易时点、组合设置和数量。
明确数量是逻辑结构、参数实例还是实际行为。schema 1 的 count 为去重参数实例；
schema 2 的 count 为静态接纳、规范化去重后的逻辑结构，参数实例数通过 variants-per-logic 另计。
不存在的输入不能补零，未接通能力不能通过生成字段伪装实现。

指标、方法、规则族、评分方向和市场信息用途不设默认优先级。模板公式只是接线示例，
可依据研究假设自由重写因果公式。模板不是算法白名单，也不限制指标、条件或函数数量。

## 逻辑生成与参数展开

先运行 `python -m strategy_lab brief` 获取完整同源能力、字段口径、配置 schema 和接线。
已有固定条件时传 `--profile`；已有结果时重复传 `--run` 查看配置与实际观测覆盖。
无固定 profile 时先完成通用工具或公式草稿，不把示例配置、当前机器资源或合成 fixture 当作用户研究条件。

Codex 自由选择信息、变换、资格、买卖和评分结构。schema 1 的不同公式分别维护自包含批次；
schema 2 在同一冻结算子库内组合不同表达式结构，采用独立的 CompositionSignalStrategy 适配器。
不沿固定指标清单、规则族、排名方向或复杂度顺序生成，不把能力目录顺序当搜索顺序。
覆盖缺口可提示尚未研究的接线，但不要求凑齐每个能力，也不限制自定义因果时序或横截面公式。
“无预设偏好”不宣称对所有可能公式具有统计均匀分布，也不证明收益独立。

既有 BATCH_SPEC 的默认 scaffold 为无公式的 neutral 起点；完成 hooks 后才能生成候选。
parameter_grid 可为空，表示一条固定公式；有真实可调参数时才展开参数域。
先报告源码/公式分组数量，再报告每组参数候选数量；不把百万个参数组合称为百万种已独立验证的逻辑。
公式语法分组只是归一化 AST 的诊断信号，不能替代输入、信号、交易行为和正式独立性检查。

## 结构搜索作者交付

需要大量不同逻辑时采用 [结构策略生成合同与示例](docs/composition.md)。batch.py 声明
schema_version=2 的 BATCH_SPEC（search/rules、parameter_grid）、同源 OPERATORS，以及
仅维护主框架元数据的 Strategy(CompositionSignalStrategy)。回调使用显式只读数组和参数。
生成器改变指标表达式、条件拓扑、买卖角色与评分结构，保留结构身份、完整实例身份和来源身份。
只展开所选结构实际使用的参数；空间耗尽、类型不匹配或未接通能力不能用参数变体补足目标。
组合适配器自行管理特征/信号生命周期；常规 hooks、FEATURE_GRAPH 的约束不能绕过。
同一冻结库下允许按纯算子节点和完整依赖身份复用，不跨账户共享状态。
report/coverage 分开给出结构、原始信号、净值及可获得的实际 fills 指纹；缺失证据保持未知。
`replay --candidate-id` 从冻结候选库重建并独立执行，仍受原输入、版本和内存保护。

## 作者交付

schema 1 每次研究创建或修改 workloads/<研究名>/batch.py，保持源码自包含：

1. BATCH_SPEC：schema_version、name、description、capabilities、parameter_grid、feature_parameters。
2. Strategy(BatchSignalStrategy)：零参数构造由基类负责；声明 STRATEGY_META。
3. 静态方法 build_features(panel, feature_parameters) 返回 FeatureBatch。
4. compute_signals(self, panel) 返回 SignalBatch，用 self.parameters 读取完整只读参数。
5. 可选 accept_parameters(parameters) 返回 bool：仅根据参数拒绝不合理组合，不读取行情或绩效。

策略类型与 helper 从 strategies.api 导入，批量基类从 strategy_lab.api 导入。
数组/DataFrame 公式均可使用；直接数组可调用公开的 native helper。额外已支持 hooks
仍依主框架合同实现。不要覆盖基类的 __init__、compute_features、bind_feature_bank，
也不要注入另一份 FEATURE_GRAPH 绕过当前适配器的特征生命周期。
需要新的执行形状时应新增并验证适配器，不能静默忽略。

## 参数与确定性

每个 grid 参数都必须在 strategy_parameter_specs 中声明类型、默认值及合法范围或 choice。
参数值为有限的 bool/int/float/string；不允许 NaN、Infinity、重复域值和未知覆盖。
默认值同样进入实际候选身份。量纲遵循主框架参数合同；基点、比例和整数交易日不要混用。

schema 1 的 feature_parameters 必须完整列出特征函数需要的可变参数。该函数仅收到这些参数，
不能读取信号参数、模块全局运行参数、账户状态或外部可变数据。
其余参数可控制买卖条件、信号阶段评分及支持的 hooks。
schema 2 由选中表达式自动推导参数和算子依赖，不声明 feature_parameters。
固定常量随源码哈希绑定；更改源码后创建新生成批次。

生成器按稳定参数名和确定性混合进制/无放回排列生成。相同源码、参数域、seed 和协议，
中断恢复后得到相同候选顺序。不同参数不保证经济逻辑或收益独立，报告应据实说明。

## 特征与横截面

输入已按股票和交易日对齐。rolling/shift/pct_change 不得跨股票、使用负向 periods 或中心窗口。
特征只新增与输入等长的一维数组；不能删除预热行、重排键、改写 OHLCV、资格掩码或框架列。
build_features 返回 FeatureBatch；工具隔离并封存特征输出，缓存有界且只读。

横截面统一使用主框架 cross_section_specs，或合法的自定义 panel 公式。
排名必须声明样本、方向、并列、分母、分组和缺失语义；横截面节点看到完整同日样本。
feature 阶段不能读取稍后注入的横截面列，signal 阶段不能再次调用完整特征构建。
查看 [横截面参考](../../strategies/templates/reference/cross_section.md)。

SignalBatch 中的 buy_raw/sell_raw 是原始意图，不是实际成交。
评分必须是有限实数；如果评分直接使用特征数组，返回 feature.copy()，
避免与既有列共享存储。费用、T+1、涨跌停、仓位和净值由主框架执行。

## 支持与输入证据

运行 contract --source ... --profile ... 获取主框架当前能力目录与所选能力的组合解释。
注册表可用不代表本批数据可用。行情字段、指数、板块、行业和可见时点要按实际输入核验。
实际策略描述还会通过主框架运行时 preflight；遗漏 capabilities 声明不能绕过未支持政策的拒绝。
批量择时的指数/板块输入必须预先物化到固定本地目录；缺失或未冻结输入不在线补取。
初版运行器支持 signal panel 的 curve：legacy、slot、slot_broker、broker。
目标权重、single、fixed_rebalance 及未接通 provider/policy 不属于这个适配器的执行形状。
不能改变用户指定引擎来消除错误。

原始行情复用和特征复用分开计数。特征复用仅限同一冻结源码 owner、相同输入、
相同特征参数和固定上下文。信号和账户逐候选执行；显式纯图及框架截面节点仅在完整缓存合同
成立时复用，实际命中单独记录，不能由编译模板命中推断。

## 工具流程

以下 BATCH_SPEC 生成入口保持兼容。原生自包含模块按 native scaffold → 容量设计 →
generate-module → audit-module 生成冻结库，之后共用步骤 4–6 的账户、恢复及报告入口。

1. 先 brief，再默认 scaffold 建立中性源码；panel/cross_section 仅为可选参考。
2. check --source ... --profile ...：直接源码诊断、样本参数编译、能力兼容性检查。
3. generate --source ... --count ... --seed ... --output ...：schema 1 生成参数实例；schema 2 按去重结构计数，variants-per-logic 另计参数实例。
4. run --batch ... --profile ... --output ...，中断后用 resume。
5. report --run ... --csv ...：读取账本并流式导出摘要。
6. coverage --run ...：查看源码/公式分组、配置能力、实际阶段与横截面方法证据；可反馈到下一轮 brief。
7. 如需独立相似性选择，在 run 时显式 --export-observations，再 screen --run ... --output ...；
   只有 screen --enable 会剔除近似冗余。replay --selection ... 在新账本独立执行保留代表。
   不带 selection 的原运行继续枚举全部候选；开发期选择数据不作为样本外证据。

check 没有执行所有参数的真实回测，也没有证明全部自定义公式的前缀因果性。
显式未来调用、schema、行序、信号归属或 OHLCV 不变量错误必须修复；
即使某次收益高也不得当作合格结果。保持源码、数据、配置和运行时的身份绑定。

源码或有效固定配置变化后创建新批次/运行，保留失败原因。
源码执行使用同一份已检查、已哈希的 UTF-8 文本，不使用时间戳字节码缓存。
生成产物 schema 2 绑定数据库 fingerprint、内容和顺序摘要；旧 schema 1 需在新目录重生成。
框架代码、依赖或数值环境在运行中变化会终止该批次；不得通过重写 run_manifest 拼接不同版本的结果。
内存准入不足保留待办；不要关闭保护、删除失败记录或以缩小真实工作负载宣称性能通过。
仅用户明确要求时进入 promotion / sealed validation。

## 高速回测边界

先固定一批逻辑和参数，再利用已有按特征组调度、常驻 worker 和只读原始行情复用。
schema 1 影响 build_features 的变量必须进入 feature_parameters；schema 2 的节点依赖由表达式推导。
信号阈值变化可以复用相同特征，不能省略真实依赖来制造命中。
原始行情、特征计算、输入身份哈希、框架横截面、信号与账户时间分别观察，不能把缓存命中等同整轮加速。
缓存计数是 worker 生命周期累计值；不能逐候选相加重复统计。

对于总预算 8 GiB、9 核的目标设备，worker 预算和数量由同一真实工作负载的峰值决定。
默认 6 GiB 私有预算并不意味着能启动 9 个 worker；保留主进程、共享映射、临时数组和系统余量。
通过 `--memory-budget-mb 8192` 固定整批预算，`--workers 9` 只表达请求上限；
准入还受 worker 私有预算、宿主可用内存和进程树 RSS 上界约束，resource_policy 记录实际采用的预算。
真实吞吐在目标设备比较相同输入/源码/候选和金融 exact 后给出，不通过缩小工作负载或关闭保护达标。
