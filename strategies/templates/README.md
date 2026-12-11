# 策略作者入口

Status: canonical authoring entry

Codex 编写策略只从本目录开始。默认读本页、[作者合同](CONTRACT.md) 和
[完整能力目录](CAPABILITIES.md)，选定能力后再读对应 reference；已有任务已提供的合同无需重复加载。
默认中性代码起点是 [iterative_template.py](iterative_template.py)。示例公式不代表方法偏好或搜索顺序。
每项能力均有独立参考，入口见能力目录；需要多能力组合时按需读
[复杂信号模板](examples/complex_signal_example.py)、[复杂目标权重模板](examples/complex_target_weight_example.py)
与[完整复杂迭代案例](reference/complex_iteration.md)。这些参考不增加普通任务的必做步骤。

## 默认工作流

无论交付一个还是多个策略，默认均在主仓库按以下步骤逐个迭代。一次要求多个策略时，每个策略使用独立模块，
在同一组固定条件下分别验收。例如，“生产 20 个策略”就按此流程交付 20 个各自达标的模块。

1. 保留用户给定的日期、数据、股票池、引擎、费用、组合设置、目标指标及定义，形成固定回测命令。
2. 继续已有策略，或在开发工作区的 `research/strategies/<name>.py` 创建一个候选。模块名沿用
   `strategy_library.generated.<name>`。产品包没有研究目录时，脚手架写入 `strategy_library/generated/<name>.py`。根据假设和实际输入选择
   特征、截面处理、市场信息与决策用途；在现有描述中简述选择及一个适用替代方案，没有可用替代时说明限制。
3. 自由编写/重写模块的因果规则、辅助函数和代码结构；只实现所选模式的入口。直接数组和 DataFrame
   helper 都可使用；动态目标按其 feature/target 合同编写或按需 scaffold，不从 TopN 信号拼接账户逻辑。
4. 每轮修改后直接运行同一目标回测，先读该轮 `summary.json` 的有效性、目标和诊断。
5. 无效先修复；有效未达标则依据证据继续修改；全部固定目标首次有效达标即停止并保留当前源码与结果。

```powershell
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time <yyyymmdd> --end-time <yyyymmdd> [固定选项]
```

接口不清或输入事实未提供时，可一次查询任务合同。把用户固定的槽位/动态仓位设置也传给相应选项：

```powershell
python tools/codex_strategy.py contract --start-time <yyyymmdd> --end-time <yyyymmdd> --portfolio-engine <fixed_engine> --run-mode <fixed_mode> --json
```

细节按需查询 `contract --capability <id>`，组合疑问用 `contract --compose <id1,id2>`；
沿用固定的模式、引擎、窗口，额外原始依赖用重复的 `--input-field <field>`。Web 对应
`get_contract`、`get_capability`、`explain_composition`、`list_fields`。
默认 `contract` 返回任务约束、输入事实和完整能力短目录。自定义横截面与显式图详情查询
`panel_features`，内置操作 schema 查询 `cross_section`；单项详情不重复通用组合规则。
查询与回测共用 `--panel-path`、`--panel-source`、重复的 `--override key=value` 和
`--target-weight-curve/--target-weight-assess`。查询的 `--run-mode/--portfolio-engine` 是同名配置的便捷选项，
与显式覆盖冲突会报错。日期同时绑定请求与实际配置；`--input-field` 也进入输入检查的请求字段。
能力详情的 `example` 返回同源完整参考代码、输入要求、示例类型及是否匹配当前执行形状。
查询、scaffold、独立 draft check 都不是普通修改的必做前置步骤；当前可定向阅读框架源码。

`contract` 的 `task_brief` 汇总固定目标、实际输入覆盖和所需 hooks；本地查询还返回带
`<strategy_module>` 占位的 `local_argv_template`，填入策略模块后沿用全部固定选项。
查询时可传 `--min-return`、`--max-drawdown`、`--min-win-rate`，不要在后续回测中改变目标。
完整接线仍使用同一响应的 `example`，无需新增一套作者接口。

只有用户明确指定使用“批量策略生产回测子系统”或 Strategy Lab 时，才使用
[Strategy Lab 批量作者合同](../../projects/strategy_lab/AUTHORING.md)。仅指定数量、批量生成或参数扫描时仍走上述默认流程。
在该子系统内进行同源码参数批测时，声明真正影响特征的参数，复用相同输入和特征参数的计算，信号和账户仍独立。
先与不复用路径核对金融结果，再测量端到端时间。普通单策略迭代不增加批次前置步骤。

能力选择不设指标族、排名方向、变换或择时方法的默认优先级。市场信息可用于资格、排序或支持的目标，
不必变成统一买入开关；简单策略也可以充分利用所需能力。策略说明保持简短，不额外建立候选池、
强制迭代日志或对照实验。campaign、promotion、sealed validation 仅在用户明确要求时进入。

## 本地工作区草稿

在仓库根目录使用 `scaffold --draft` 将本地草稿写入 Git 忽略的 `workspace/strategy_drafts/`。
开发工作区的普通候选默认写入 `research/strategies/`。指定 `--output research/strategies/<实验>/<名称>.py` 可直接写入实验组；同名历史源码继续按原模块名定位。独立产品包没有研究目录时，脚手架写入 `strategy_library/generated/`。
本地草稿使用源码路径检查和编译，回测时显式选择本地草稿入口。

```powershell
python tools/codex_strategy.py scaffold --name local_candidate --draft
python tools/codex_strategy.py check --path workspace/strategy_drafts/local_candidate.py
python tools/codex_strategy.py compile --path workspace/strategy_drafts/local_candidate.py
python tools/codex_strategy.py backtest --module workspace.strategy_drafts.local_candidate --allow-outside-generated --start-time <yyyymmdd> --end-time <yyyymmdd> [固定选项]
```

回测仍在运行目录保存源码快照。需要跨工作树继续研究时，可将草稿及对应运行记录一起备份。

## 按需参考

- [数据](reference/data.md)：字段、单位、实际覆盖、缺失和可用时点。
- [横截面](reference/cross_section.md)：内置操作、样本与自定义截面接线。
- [择时与风控](reference/timing_risk.md)：指数/板块、成员过滤及新仓缩放。
- [目标权重](reference/target_weight.md)：实际账户、绝对权重、支持的模式与限制。
- [参数](reference/parameters.md)：类型、覆盖、量纲与生产圆整。
- [反馈](reference/feedback.md)：有效性、阶段诊断、指标、产物与故障定位。
- [运行计划与 native](reference/runtime.md)：仅在解释计划、性能优化或维护时读取。
- [验证边界](reference/validation.md)：作者门禁、真实模型工程验收和显式正式研究入口。

## 代码文件角色

`iterative_template.py` 是默认接口；[native_feature_graph_template.py](native_feature_graph_template.py)
展示 native 接线。`template.py`、`factor_template.py`、`capability_showcase.py` 及 `examples/`
是可选 `REFERENCE_ONLY` 参考/回归夹具，按具体问题查看，不预读全部或照搬投资公式。
默认模板只提供特征与信号入口；选择指数/板块择时的 scaffold 才生成相应 hooks。
固定信号校验由框架信号模块拥有，作者通过 `strategies.api.apply_guardrails` 使用。

## 文档维护

本页拥有默认流程，CONTRACT 拥有作者规则，CAPABILITIES 从注册表生成；专题细节只在对应 reference 维护。
技能、项目手册和旧文档只负责导航。旧根目录说明已变为短导航，历史链接仍可找到当前内容。
能力表更新方式及漂移检查见 CAPABILITIES；金融语义与不变量不能因文档整理而降低。
