# 原生可组合模块：实现与历史设计

当前作者入口为 [原生作者指南](../../docs/native_authoring.md)；本目录保留设计背景、参考源码与旧链接。

状态：原生模块生成、逐实例编译审计及公共 signal panel + curve 账户执行已接入。
新 native v3、多参数、旧 v2 兼容、证据导出和相似性筛选见 [候选执行合同](../../docs/candidate_execution.md)。

百万装配路线使用 `scaffold --template native-million`。该自包含工程模块提供 20 个入场条件、
8 个退出、8 个评分及 2 种原生政策，参数固定，原始空间 1,585,920；这些是参考模块自身的设计，
不是框架对算法、条件数量或阶段连接的限制。有效数量仍以实际去重生成和逐条审计为准。

Codex 在一份 Python 模块中编写自定义特征、指标、条件、评分、择时函数及装配逻辑。
组合器选择模块提供的装配方案与参数，调用 `build_strategy(selection, parameters)`，
得到主框架的原生策略实例。指标算法和内部阶段由模块作者决定。

本目录提供原生模块作者材料。`generate-module` 消费 `MODULE_SPEC`，
`audit-module` 从冻结源码逐条重建并重新编译。
`check/contract` 按 BATCH_SPEC 或 MODULE_SPEC 实际分派；`generate` 和 `generate-module` 保留不同生成语义，冻结库共用 `run/resume/replay`。
`authoring_status="ready"` 表示作者已完成源码、允许送入装配检查；容量目标、编译与运行检查的实际结果另行记录，
该标志不代表策略研究有效。

## 文件与阅读顺序

1. [作者指南](authoring_guide.md)：Codex 的必读入口、能力发现、阶段设计与交付步骤。
2. [中性模块模板](../../src/strategy_lab/templates/native_module.py)：`scaffold --template native` 发布的无公式起点；本目录 [同步副本](module_template.py) 供就近阅读。
3. [小型装配参考](reference_module.py)：12 种有效接线，示范自包含计算、依赖检查、横截面及回撤声明。
   [规模参考模板](../../src/strategy_lab/templates/native_reference.py) 由 `scaffold --template native-reference` 发布，可实际生成并审计 1000 组。
4. [Codex 任务提示模板](codex_task_template.md)：可复制到后续模块作者任务。

主框架的 [作者合同](../../../../strategies/templates/CONTRACT.md) 与
[完整能力目录](../../../../strategies/templates/CAPABILITIES.md) 继续拥有接口和金融规则。
本方案只定义模块与组合器之间的装配约定，不维护另一份框架能力清单。

小型参考的 12 种接线是该示例的容量，不是模板接口或组合器的上限。
中性模板不预置投资公式；作者须按目标设计足够的真实函数连接。
规模参考具有 5888 个原始选择，固定参数下已实际接纳并重建 1000 个去重装配。
其中 8 类特征、1—3 个入场条件、AND/OR、4 种退出和 4 种评分均是该参考自己的设计，
不是新模块必须遵守的维度、数量或算法限制。

## 模块向组合器提供什么

`MODULE_SPEC` 是本方案的模块说明，命名空间为 `kind="native_composition"`。
其中的 `schema_version=1` 与现有 `BATCH_SPEC`、候选数据库版本没有对应关系。

- `name/description`：模块目的与实际使用的信息。
- `authoring_status`：`draft` 拒绝执行；完成实现与验证后才改为 `ready`。
- `choices`：作者自定的选择维度及 JSON 可序列化的离散方案；维度名、数量和方案结构可扩展。
- `parameter_grid`：需要展开的类型化参数域；未列出的参数使用原生元数据中的默认值。
  空 choices/grid 分别表示固定装配与固定参数，不制造虚假变化。

模块提供三个装配入口：

```python
accept_selection(selection, parameters) -> bool
build_strategy(selection, parameters) -> BaseStrategy
describe_selection(selection, parameters) -> dict
```

`accept_selection` 只依据方案和参数检查静态兼容性，例如入口条件需要的特征是否存在。
`build_strategy` 解析主框架类型化参数、装配真实元数据和 hooks，返回一个全新实例。
`describe_selection` 提供非空 `assembly` 对象，说明实际参与的函数与连接；
其中 `{"function": "本模块函数名"}` 绑定实际本地函数源码，其他连接结构由作者设计。
生成器不求值这个对象，实际计算与连接始终由 `build_strategy` 返回的原生策略执行。
函数及传递 helper 的结构会绑定源码，函数别名和数值常量差异不增加结构数量。
其余字段说明参数、输入与原生声明；这些仍是作者声明，
还需与编译计划及执行证据核对。未使用的函数、选择值或参数不能增加逻辑计数。

`DEFAULT_SELECTION` 和零参数 `Strategy` 提供一条默认装配，便于主框架直接加载。
默认元数据采用模块级 `STRATEGY_META` 的字面量常量与字典展开，
类内通过 `STRATEGY_META = STRATEGY_META` 引用同一声明，供原生静态检查器读取。
组合器调用工厂时必须检查装配后的实例，不能只检查默认 `Strategy`。

模板中的 `build_metadata/build_features/build_signals` 是一种代码组织示范。
作者可以增加本地函数、类、内部阶段、原生 hooks 或显式图，也可以替换组织方式；
真正需要固定的是装配入口及所选主框架模式的接口。

## 原生加载的最小示例

在仓库根目录、主项目环境中运行：

```python
from projects.strategy_lab.proposals.native_module import reference_module as module
from strategies.api import LoadedStrategyDescriptor

strategy = module.build_strategy(module.DEFAULT_SELECTION, {"window": 20})
descriptor = LoadedStrategyDescriptor.build(
    module_path=module.__name__, strategy=strategy, module=module,
)
print(descriptor.plan.to_dict())
```

这段代码使用主框架的原生加载与编译接口。它不执行回测、不绑定数据或用户配置；
运行时仍须以实际引擎、模式及输入执行 preflight，然后交给主框架正式执行链。
生成器负责冻结原始模块、重建指定装配并编译 descriptor；不为每条候选重复写一份源码。

参考模块的默认装配也可以直接查看原生编译计划：

```powershell
python tools/codex_strategy.py check --path projects/strategy_lab/proposals/native_module/reference_module.py --profile draft --json
python tools/codex_strategy.py compile --path projects/strategy_lab/proposals/native_module/reference_module.py --json
python -m pytest projects/strategy_lab/tests/test_native_module_reference.py -q
```

参考公式只服务于工程接线验证。示例中的 `features/entry/ranking/risk`、函数表、窗口或阈值
均可替换，不构成组合器的算法词汇。`features` 中多选但未被消费的内容会列入
`unused_selected_features`；这些选择不代表新增的有效逻辑。

## 实际生成与审计

在仓库根目录运行以下已实现命令：

```powershell
# 新研究从中性模板编写；完成实现与接线、规划容量后标记 ready，再实际编译与生成核验
python -m strategy_lab scaffold --template native --output projects/strategy_lab/workloads/my_native/module.py

# 规模接线参考：可在新目录实际生成与审计 1000 组
python -m strategy_lab scaffold --template native-reference --output projects/strategy_lab/workloads/scale_example/module.py
python -m strategy_lab generate-module --source projects/strategy_lab/workloads/scale_example/module.py --count 1000 --seed 42 --output output/strategy_lab/scale_example/candidates
python -m strategy_lab audit-module --batch output/strategy_lab/scale_example/candidates

# 百万路线：按实际资源准入采用不超过请求数的编译进程
python -m strategy_lab scaffold --template native-million --output projects/strategy_lab/workloads/million_example/module.py
python -m strategy_lab generate-module --source projects/strategy_lab/workloads/million_example/module.py --count 1000000 --seed 42 --workers 4 --memory-budget-mb 8192 --output output/strategy_lab/million_example/candidates
python -m strategy_lab audit-module --batch output/strategy_lab/million_example/candidates --workers 4 --memory-budget-mb 8192
```

该工作负载的自定义计算全部自包含，采用固定参数；它用于验证模块装配与规模，
公式和有限选择范围可自由替换。`count` 表示按源码支持的有效连接声明及实际原生合同形状去重的装配数。
按目标设计与核验容量的步骤见 [作者指南](authoring_guide.md#按目标数量设计容量)。
默认每装配一个实例，`--variants-per-assembly K` 指定多个合法实例；只展开 describe_selection
声明的实际活跃参数，并提前校验类型和约束。合法实例不足 K 时整装配不接纳并保存 shortfalls。
参数变体不补足装配数量。数值参数、仅改名和声明为未使用的选择不应成为新结构。

`module_source.py` 冻结源码；SQLite 保存方案、解析后的参数、结构、描述、合同与计划 hash；
manifest 同时绑定协议、seed、数量、运行时代码/依赖及内容顺序摘要。
新候选库采用 `native-module-catalog-v3`，逐实例存储参数/描述，并绑定候选、装配、拒绝和不足记录的摘要。
旧库保留其原始版本和运行时证据，不改写身份升级或拼接结果。
`--max-proposals` 可做可复现中断，随后使用相同命令加 `--resume`。
恢复仍验证完整旧前缀的候选、装配及拒绝内容摘要，并检查来源/运行时身份；
不再重复编译旧前缀。完成后 `audit-module` 仍逐条实际重建并编译全部候选。
该恢复检查仍有 O(N) 内容读取成本，不宣称为常数时间。
空间耗尽明确失败；工厂或主框架编译错误终止生成，只有 `accept_selection=False` 被记录为静态拒绝。
`audit-module` 在同一读取事务中逐条重建全部候选、比较身份与实际编译计划，
不以数据库行数替代核验。测量记录给出本次生成 wall 和 20ms 采样峰值 RSS。

`--workers` 控制有界编译池，按提案顺序收集、单写者事务提交；不同进程完成顺序不改变候选库。
进程池只传递声明、标量参数与编译身份，不共享特征数组、信号或账户。
选择域编码与函数来源绑定在冻结模块中预备；主框架只复用不可变的普通 panel hook 编译子结构，
每条候选仍解析实际参数、合同、能力要求并构造自己的执行计划，hooks 绑定到该条策略实例。
自定义图、kernel、single、target_weight 等形状继续走完整编译，不隐式回退。

生成/审计 CLI 默认整任务预算 8192 MiB，`--min-free-memory-mb` 默认保留宿主 512 MiB。
启动准入同时考虑预算、物理可用内存和可测的 Windows commit；运行中每 0.1 秒采样进程树 RSS，
超预算或宿主余量不足会终止本任务拥有的子进程，保留已提交检查点与独立资源失败记录。
资源参数可在恢复时调整，但来源、数量、seed 和语义运行时必须一致。
此机制是准入及周期监测终止，不是内核硬隔离；RSS 求和会保守重复计入共享页，不能当 PSS。

生成与审计没有绑定用户的市场数据、引擎或回测窗口，也没有执行账户回测。
带 `BATCH_SPEC` 的既有 run/resume/replay 不能消费这个原生候选库。

## 身份、数量与缓存边界

完整候选身份应绑定冻结源码、装配方案、解析后的参数、模块协议及运行上下文。
模板中的 `module_selection_identity` 是保留的内部类型化参数，用于把装配选择绑定到原生计划；
它不是结构去重算法，也不能代替候选来源、数据与运行配置的身份。

后续报告应分别统计静态可装配候选、有效连接结构、参数实例及固定数据上的信号/成交/净值行为。
不同选择编号或不同函数名不自动证明新逻辑；无效或未执行候选不计为成功回测。
任意 Python 程序的数学等价性无法由通用静态分析完整判定，去重必须说明其保守口径。
目标数量超过当前有效空间时报告耗尽，不用参数或未使用组件补足。

`CACHEABLE_BLOCKS` 只供讨论未来的显式纯计算复用，本目录没有启用派生结果缓存。
复用必须绑定函数及传递依赖源码、全部实际参数、输入值、键与行序、资格样本、
数据可见时点和固定上下文，且输出无别名、只读、有界；依赖实际账户的决策逐候选执行。
未经新增适配与 exact 验证，不能把本方案声明当作跨候选缓存授权。

## 账户执行与后续扩展

生成侧已有源码冻结与 draft 拒绝、方案枚举、静态兼容检查、实际实例编译、
源码支持的连接身份、SQLite 候选与恢复绑定及完整审计。
当前公共入口已接入固定输入上的 runtime preflight、独立 replay、逐候选账户和资源准入，
限于 signal panel + curve 的 legacy/slot/slot_broker/broker；命令见 [候选执行合同](../../docs/candidate_execution.md)。
不同原生执行形状按各自合同接入；目标权重等不能经普通信号适配器隐式执行。

新增缓存或调度优化前，固定同一输入、候选与配置，对照独立重建路径逐项检查特征、
横截面、原始意图及完整金融 digest exact。真实数据可用性、资源峰值和百万规模吞吐另行验收。
模板、编译和合成 fixture 回归不替代真实行情与目标设备性能验收。
