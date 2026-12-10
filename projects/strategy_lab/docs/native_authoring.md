# 原生策略模块作者指南

本页是 native 的当前作者入口；历史方案目录只保留设计与旧链接。

本指南帮助 Codex 自由设计一份可生成多个原生策略的自包含模块。
装配协议与当前接入状态见 [方案说明](../proposals/native_module/README.md)。主框架接口、金融语义与输入输出不变量
以主项目作者资料为准；本指南提供阅读路线和模块设计方法。

## 先理解框架和任务

先读主项目 [作者入口](../../../strategies/templates/README.md)、
[作者合同](../../../strategies/templates/CONTRACT.md) 和
[完整能力目录](../../../strategies/templates/CAPABILITIES.md)。
目录不是指标白名单，也不规定搜索顺序。再按研究需要读取对应专题：

- 输入字段、单位、PIT、参考序列：[数据参考](../../../strategies/templates/reference/data.md)。
- 同日截面、排名、标准化、中性化和样本：[横截面参考](../../../strategies/templates/reference/cross_section.md)。
- 指数/板块择时、成员与账户风控：[择时与风控](../../../strategies/templates/reference/timing_risk.md)。
- 动态目标、实际账户与执行互斥：[目标权重参考](../../../strategies/templates/reference/target_weight.md)。
- 参数声明、默认值、覆盖与单位：[参数参考](../../../strategies/templates/reference/parameters.md)。
- 计划编译、自定义 kernel 和显式图：[运行计划参考](../../../strategies/templates/reference/runtime.md)。
- 运行有效性与阶段反馈：[反馈参考](../../../strategies/templates/reference/feedback.md)。

用户给出固定研究配置时，通过同源查询核对实际状态：

```powershell
python -m strategy_lab brief --profile <固定配置.json> --output <能力简报.json>
python -m strategy_lab check --source <module.py> --profile <固定配置.json>
python -m strategy_lab contract --source <module.py> --profile <固定配置.json>
python tools/codex_strategy.py contract --start-time <yyyymmdd> --end-time <yyyymmdd> --portfolio-engine <固定引擎> --run-mode <固定模式> --json
```

有具体组合问题再增加 `--capability <id>` 或 `--compose <id1,id2>`，原始依赖用
`--input-field <field>`。无固定配置时可不带 profile 获取目录，运行可用性保持未知。
注册的接口、引擎实际支持、当前输入实际提供应分别核对。

主框架已说明：标准 session 没有通用 PIT/reference provider；`position_policy` 当前不由
signal engines 执行。动态目标权重有独立引擎且拒绝若干择时、辅助输入与风控组合。
以当前任务查询和 preflight 为准，不能通过填写元数据或改换固定引擎宣称接通。

## 自由设计模块

先运行 `python -m strategy_lab scaffold --template native --output research/strategy_lab/workloads/<研究名>/module.py`
创建 [中性模块模板](../src/strategy_lab/templates/native_module.py) 的自包含副本，保持 `draft`。
所有自定义指标、辅助计算和装配逻辑写在该文件中；依赖 NumPy、pandas 和主框架
`strategies.api` 的公开接口，不导入其他策略公式或系统算子库。
无须把 Python 函数翻译为表达式 DSL，也无须注册一套系统预先定义的运算符。

自行决定信息来源、变换、方法、条件数量、逻辑拓扑和选择维度。可组合的是
整个计算方案、多个输出的特征块、评分方式、市场条件、目标构建或原生政策配置。
选择维度也可以不对应固定阶段；在 `build_strategy` 内自行完成实际连接。
只需保证返回策略符合所选原生模式。

为每个真正参与的块写清输入、输出、单位、作用域、历史窗口、预热、缺失处理和可见时点。
可使用模板的 `BLOCK_NOTES/PARAMETER_NOTES`，或清晰的函数说明。
这帮助判断两个块能否连接，不能据此限制作者只能使用若干指标。
价格、比例、百分数、基点、金额、成交量和交易日应按实际单位连接；
某一接口接受 number 不意味着跨量纲比较合理。

框架已提供的横截面、风控及执行政策可通过原生声明装配；需要自定义因果算法时
直接在本模块编写。自定义截面使用完整日期样本并声明相应 scope；账户阶段的政策
仍由框架执行。模块不另写费用、撮合、现金、持仓或净值系统。

## 按目标数量设计容量

小型 [reference_module.py](../proposals/native_module/reference_module.py) 只有 12 种有效接线，不能承接 1000 组目标。
理解接口后继续设计自己的模块，不把小参考容量误认为框架能力。
可用 `scaffold --template native-reference` 查看一份已经完成千组生成与审计的
[规模参考](../src/strategy_lab/templates/native_reference.py)；它有 5888 个原始选择，参数网格为空。
该参考的特征与条件组织可以自由替换，不是算法目录或数量上限。
百万规模接线参考为 `--template native-million`，包含 20 个实质不同的条件、8 种退出和 8 种评分，
原始空间 1,585,920，固定一套数值参数；它同样不是指标白名单。

1. 固定数量口径：本流程的 count 是有效函数连接与原生合同形状去重后的装配数。
   参数实例、实际信号、成交和净值行为分别计数。
2. 先设计能产生实际不同计算或决策连接的方案。可改变信息来源、完整特征块、条件拓扑、
   评分、市场状态用途或原生政策；维度由研究假设和实际数据决定。
3. 原始选择容量为各 choices 域长度的乘积，只是上界。依赖不满足、函数别名、数值变化、
   单条件下无效的 AND/OR 选择、未消费特征及其他重复，都会减少有效数量。
   原始容量低于目标时先扩充真实逻辑，不能通过新增编号、窗口或阈值补数。
4. 源码检查和原生编译通过后，可以按目标数量运行生成；需要分段时使用
   `generate-module --count <目标> --max-proposals <本轮提案数>`，并用相同来源和 seed 加 `--resume`。
   未扫描完全空间的部分结果只表示当前已接纳数量，不能当作完整有效容量。
5. 耗尽时保留实际数量与拒绝/重复记录，回到同一模块增加真实函数或连接。
   修改源码后使用新输出目录；不得改写旧账本身份继续拼接候选。
6. 达到目标后运行 `audit-module` 逐条重建与编译核对，并分别报告计算过的特征、
   决策实际读取的特征和已执行能力。达到装配数量不自动证明研究方法广度或经济独立性。

选择域在模块加载时预先编码为不可变索引，之后不要在工厂或 hooks 中修改 MODULE_SPEC 的域。
并行编译用 `--workers` 请求上限，实际数量受内存准入约束；顺序和内容必须与单进程一致。
推荐分别在新目录验证 1 万、10 万、百万目标，固定源码与 seed；百万阶段持续运行并写检查点，
异常时恢复。恢复会读取完整内容摘要，不会重复编译前缀，最终全量审计不能省略。

中性模板的空 choices 表示固定装配；draft 状态会拒绝生成。
它不承诺开箱即有 1000 个策略，作者需要完成上述容量设计。

## 按原生模式装配

普通 panel 信号策略使用特征和原始意图入口；模板展示这种形状。
指数/板块择时等通过该模式支持的原生 hooks 与元数据装配。
需要动态目标权重时，根据目标权重参考编写独立的原生类，
使用 feature/target 合同并去掉 signal hook、TopN 槽位和排序元数据。
单股或声明式固定再平衡也采用各自原生接口。

同一个模块可以提供多个模式的类，由工厂选择，但兼容性必须显式检查；
工厂不能把不兼容的 hooks 一并继承后留给运行器猜测。
模块内任意函数组织都可以，组合器只枚举作者公开的方案、调用装配入口并验证实际实例。

`build_metadata` 根据选择只生成实际启用的声明。类型化参数使用原生解析器，
拒绝未知覆盖、不合法类型、范围与非有限值。
`accept_selection` 检查缺失依赖、输出冲突和静态不兼容参数；
行情或绩效不能参与生成阶段的接纳判断。

保持 `DEFAULT_SELECTION` 可复现，默认 `Strategy` 为零参数类。
默认元数据使用模块级 `STRATEGY_META` 的纯字面量常量及字典展开，
类内通过 `STRATEGY_META = STRATEGY_META` 引用，以通过当前主静态检查器；
工厂返回实例的实际元数据再由主框架解析、编译与 preflight。

## 保持计算与阶段正确

每次 shift/rolling 前按股票内 `trade_date` 排序，在临时视图计算并映回原位置。
保持完整输入键、行序与 OHLCV；预热或缺失保留明确的有效性，不能删行或补成有效信号。
新数组与输入等长，不与输入或已有特征共享可写存储。信号只消费已有特征，
不重新调用完整特征构建。原生横截面在特征后执行，前一阶段不能读取后一阶段输出。
完整要求与样例以主作者合同为准。

对引用实际账户的目标决策，使用框架提供的账户上下文；不缓存该决策，不跨候选共享状态。
`CACHEABLE_BLOCKS` 只是可复用性说明，当前提案没有执行这些缓存声明。

## 验证与交付

先验证默认与各类合法装配能通过主框架解析和编译，并明确拒绝缺依赖、非法参数与占位实现。
实际运行前使用固定配置和输入执行 runtime preflight。
在小型确定性数据上核对独立计算结果、股票边界、预热、缺失、前缀因果性、输入未改写及输出所有权；
再走主框架实际回测链。公式、接线与默认装配填写完成后才把 `authoring_status` 改为 `ready`，
允许进入装配编译与数量核验；该标志本身不是验证结果。失败时修复同一模块，并按来源身份规则使用新输出目录。

在 `describe_selection` 的非空 `assembly` 对象内，用 `{"function": "local_function"}`
引用实际本地函数，并写出有效连接。对象形状由作者决定，生成器不解释投资公式；
连接声明须与工厂实际接线一致。未使用选择不放入有效连接。

交付一份模块及简短说明：有哪些有效方案、实际函数和原生能力如何连接、需要哪些数据、
哪些装配已编译或运行、哪些仍未接通。`describe_selection` 列出实际参与的函数与参数，
未使用的选择不算新增逻辑，参数变化与固定数据上的行为差异分别记录。
编译通过不等于回测有效，也不证明收益或经济独立性。

使用 `generate-module` 生成原生装配，`audit-module` 逐条冻结重建与编译审计；
它们保留独立生成协议；完成的 v2/v3 冻结库通过公共 `strategy_lab run/resume/replay` 执行。
v3 的 --variants-per-assembly 独立展开活跃参数，数量、摘要及恢复条件见
[候选执行合同](candidate_execution.md)。固定输入、preflight、独立 replay、缓存与资源预算继续核验；
作者门禁与本地检查按仓库 AGENTS 和变更规划器执行。
仅用户明确要求时进入 promotion / sealed validation。
