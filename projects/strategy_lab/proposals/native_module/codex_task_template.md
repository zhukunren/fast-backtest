# Codex 可组合模块任务提示模板

复制以下提示到模块作者任务，填写已有条件；未提供的研究条件保持未确定。
本模板交付自包含模块，组合器接入状态见 [方案说明](README.md)。
复杂策略按[多阶段策略任务](../../docs/codex_task_template.md#多阶段策略任务)设计、回测并核对代表候选。

```text
请为主回测框架编写一份自包含、可供组合器装配出多个原生策略的 Python 研究模块。

先读：
- projects/strategy_lab/proposals/native_module/README.md
- projects/strategy_lab/proposals/native_module/authoring_guide.md
- strategies/templates/README.md
- strategies/templates/CONTRACT.md
- strategies/templates/CAPABILITIES.md
按研究需要读取对应 reference 或主框架源码，不建立第二份框架合同。

已有条件：
- 模块保存位置：<项目内路径>
- 研究主题与可用信息：<已有要求>
- 日期、股票池、数据版本：<已有固定条件；未给出则保持未确定>
- 引擎、运行模式、交易时点、费用、组合约束：<已有固定条件>
- 数量要求及口径：<有效结构 / 参数实例 / 其他；没有数量要求则不补数>
- 资源预算：<已有固定条件>
- 本轮验收范围：<模块设计、原生编译、离线回测或指定真实回测>

先运行 scaffold --template native，在目标路径创建自包含模块，保持 draft。
reference_module.py 的 12 种有效接线只用于理解接口，不能直接承接 1000 组任务。
需要规模接线参考时使用 scaffold --template native-reference；它已验证可生成和审计 1000 组。
这份规模参考的 8 类特征、条件数量和评分方式均可自由改写，不是框架边界或投资方法推荐。
百万任务可按需查看 --template native-million：20 条件、8 退出、8 评分、固定参数的工程参考，
其条件数量和公式仍可自由替换；数量以真实去重接纳和最终审计为准。

自由设计指标、特征、条件、评分、择时和所需的内部阶段、辅助函数及类。
如任务要求多阶段策略，先读 projects/strategy_lab/docs/codex_task_template.md 的多阶段策略任务，按其中要求设计和验证原型。
不使用系统算子库或受限表达式 DSL。所有自定义研究计算和装配代码自包含在该模块中；
使用 NumPy、pandas 与 strategies.api 的公开接口，原生数据与账户执行由框架负责。
充分理解完整框架能力，再选择与研究及实际输入匹配的能力。
不强制凑齐所有能力，不对指标、条件、函数或连接数量设人为上限。

提供 MODULE_SPEC、DEFAULT_SELECTION、零参数 Strategy，以及：
- accept_selection(selection, parameters)：静态兼容性检查。
- build_strategy(selection, parameters)：装配真实原生策略实例。
- describe_selection(selection, parameters)：实际函数、参数、输入、原生声明和未使用选择。
  其中 assembly 为非空有效连接对象，以 {"function": "本模块函数名"} 绑定实际函数源码。
选择维度及其内部结构由你决定。上述是装配入口，不是固定投资逻辑阶段。
采用其他原生执行形状时自行实现相应类和 hooks，不保留不兼容的 signal/TopN 接口。

按目标数量先设计容量。choices 域大小的乘积只是原始上界，
必须扣除兼容性拒绝、同函数别名、无效连接维度、未消费特征和其他重复。
源码需要提供足够多的真实计算或决策连接；参数、数值常量或选择编号不能补足装配目标。
若有效空间耗尽，保留结果并修改同一模块扩充真实逻辑，然后使用新输出目录。
达到目标后用 audit-module 逐条重建与编译，不只查询数据库行数。
选择域应在加载时建立不可变编码索引，不逐候选重建整个域；不在 hooks 中改变选择域或运行时全局状态。
使用 --workers 与 --memory-budget-mb 保留有界调度和资源准入，源代码/运行时改变后必须新建输出目录。

说明所用块的输入输出、单位、scope、窗口、预热、缺失和可见时点。
用原生类型化参数解析实际覆盖。数据缺失、provider 未接通、能力冲突应明确拒绝。
保持因果性、键与行序、OHLCV、不别名和阶段归属要求；每条策略有独立账户和决策状态。

先保持 draft，完成实现与验证后再设 ready。核对合法装配的原生编译、
非法装配拒绝、独立公式结果、前缀因果性与输出所有权；
在本轮约定范围内执行实际回测，区分合成数据与真实数据证据。
报告有效连接、参数实例与行为计数，未使用选择和改名不能用于补足逻辑数量。

交付模块、简短的装配说明与可复现验证记录。
MODULE_SPEC 使用已实现的 generate-module 和 audit-module，生成侧会冻结、去重并实际编译。
使用 check --source ... --profile ... 做源码和执行兼容性预检。
需要真实账户时，使用公共 run/resume/replay 执行已冻结的候选，并核对当次账本与账户证据。
```
