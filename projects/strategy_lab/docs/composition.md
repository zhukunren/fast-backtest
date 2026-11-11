# 结构策略生成

批量作者入口仍为 [AUTHORING.md](../AUTHORING.md)。本模式将逻辑结构作为生成目标，
支持自定义指标表达式、买卖条件、布尔连接与评分公式；不以数值参数变化补足结构数量。
所有金融执行继续使用主框架 panel signals + curve 适配器。

## 入口与数量

显式选择参考 scaffold（这些公式没有方法优先级，也不是算法白名单）：

~~~powershell
python -m strategy_lab brief --output output/strategy_lab/brief.json
python -m strategy_lab scaffold --template composition --output projects/strategy_lab/workloads/research/batch.py
python -m strategy_lab check --source projects/strategy_lab/workloads/research/batch.py --profile <固定profile.json>
python -m strategy_lab generate --source projects/strategy_lab/workloads/research/batch.py --count 1000000 --variants-per-logic 1 --seed 42 --output output/strategy_lab/research_candidates
python -m strategy_lab run --batch output/strategy_lab/research_candidates --profile <固定profile.json> --output output/strategy_lab/research_run
python -m strategy_lab report --run output/strategy_lab/research_run --csv output/strategy_lab/research_run/summary.csv
~~~

`BATCH_SPEC.schema_version=2` 的 `--count` 是**静态接纳、规范化去重后的逻辑结构数**。
`--variants-per-logic K` 独立指定每种结构的合法参数实例数，默认 1；总实例数为 count × K。
schema 1 参数批次保持原语义，count 仍为参数实例数，不接受 K>1。
缺少真实 profile 时可生成和采样编译，不能声称已经验证输入、市场回测或吞吐。

`generate --resume` 必须保持源码、seed、目标结构数和每结构实例数。
`--max-proposals` 限制本次检查的原始结构提案数，事务保存游标、结构、实例与内容摘要。
空间不足明确 exhausted；条件交换、重复条件和额外参数实例不会用来填满结构目标。

## 定义合同

一份冻结、自包含的 batch.py 包含 BATCH_SPEC、OPERATORS 和 Strategy：

- BATCH_SPEC：schema_version=2、name、description、capabilities、parameter_grid、search。
- Strategy 继承 `strategy_lab.api.CompositionSignalStrategy`，声明主框架 STRATEGY_META；
  不覆盖 adapter 的构造、特征、信号、缓存生命周期，也不注入 FEATURE_GRAPH。
- OPERATORS：自定义名称到 `strategy_lab.api.Operator` 的映射；回调函数在同一源码中定义。
  内置数值/比较/布尔算子不能覆盖；扩充公式不需要修改通用生成器。
- 可选 accept_parameters：仅接收当前结构实际使用的只读参数，不访问行情或绩效。

参数按主框架 strategy_parameter_specs 声明类型和范围。未设置 grid 的参数使用默认值。
`composition_identity` 为执行计划绑定的保留参数名，不可自行声明。

search 包含 buy、sell、score 三个表达式以及 rules 映射。
buy/sell 必须产生 bool 数组，score 必须产生数值数组。规则是非空的候选表达式列表，
引用必须无环；这是本次搜索的有限空间，不对框架指标数、条件数或函数数量设固定上限。
生成器按容量解码表达式树，使用固定 seed 无放回排列原始结构，无需先物化全部候选。

表达式支持：

~~~python
{"field": "close"}                       # 必须声明于 required_fields，真实输入仍须验证
{"constant": 0.0}                        # 精确执行与绑定；数值变化不增加结构数
{"param": "threshold"}                   # 已声明的 int/float 参数
{"ref": "momentum"}                     # 引用 search.rules 内的产生式
{"op": "greater", "args": [expr1, expr2]}
{"op": "mean", "args": [expr], "params": {"window": {"param": "window"}}}
~~~

规则的所有备选项必须返回同一种类型。
field 当前接收实际数值列，字符串/bool 不会被静默转换成数值；其他字段类型需要显式增加适配。
内置接线算子包括数值运算 add/subtract/multiply/divide/abs/negate，
有限值比较 greater/less/greater_equal/less_equal/equal，以及 all/any/not。
除零或中间非有限值可以继续传播；比较将非有限值视为 false。最终评分非有限的行禁止买入，
评分替换为有限的 0；sell 仍取原始退出意图。缺数据不会被补成字段或有效行情。

自定义算子示例：

~~~python
from strategies.api import stock_rolling
from strategy_lab.api import Operator

def mean(context, inputs, parameters):
    return stock_rolling(inputs[0], context.stock_ids, parameters["window"])

OPERATORS = {
    "mean": Operator(("number",), "number", mean,
                     parameter_names=("window",), scope="stock"),
}
~~~

回调接收只读输入数组和只读参数；context 提供对齐的 stock_ids/date_ids/eligible/row_count。
回调只返回等长一维 number 或 bool 数组，不读取外部运行参数、账户、文件、网络或可变全局状态。
date scope 需要 feature_scope=cross_section，看到完整日期样本；分组、样本、排名方向、并列和
缺失处理由实际自定义公式明确实现并验证。声明 scope 不等于已证明因果性。
本模式通过显式 date 算子接线，额外 cross_section_specs 不属于该 adapter；不能静默忽略。

## 身份、缓存与恢复

结构规范化包含布尔结合、交换、重复、恒值、双重否定、补集和直接吸收；
大于/小于的对偶形式统一，已知自比较假条件被消除。恒假 buy 提案不计入接纳结构。
结构身份保留输入、角色、算子和连接，忽略参数数值、命名、类型和共享绑定关系。
数值字面量与显式参数同样归为数值槽；算子标量选项不因写成 literal 而增加结构数。
不同计算方法须表示为不同算子/表达式，而不是借 scalar method 参数增加结构数量。
布尔常量在规范化后的启用/停用逻辑中保留；所有实际取值仍完整绑定实例与来源。
加法、乘法和相等比较的操作数排列在结构计数时归为一组；可执行数值树保留原运算顺序。
其余数值表达式不进行可能改变浮点/缺失语义的代数重写。
这不是一般公式语义等价证明，也不证明经济独立。
同一回调和相同类型/参数/scope 定义的多个算子别名也归为同一结构，不以重命名算子补数。

候选 payload 为 `{"logic": {"buy": ..., "sell": ..., "score": ...}, "values": {...}}`，
存储在既有 candidates.parameters_json 内；每个候选可以独立重建。
logics 表另存结构身份、规范化表达式和提案位置。两张表分别绑定内容/顺序摘要，
恢复和运行前核对结构成员关系及每结构实例数。执行计划的类型化参数绑定完整实例身份，
同一通用 adapter 下的不同结构不会共用错误的执行计划身份。
生成保留主键和唯一约束；查询辅助索引在完成时批量构建，降低百万次随机索引更新的写入开销。
生成与目录校验的 SQLite 主数据库页缓存配置为 128 MiB，候选逐条处理，索引排序可使用临时文件。
页缓存提示上限不等于进程总内存上限，总资源需求仍按实际峰值评估。

特征阶段计算数值/自定义子树，signal 阶段组合比较、布尔关系和最终评分。
相同子表达式在同一冻结源码、固定输入与上下文内按节点复用，缓存有字节数与条目数上限。
只将选中表达式需要的特征投影到本轮 panel，返回数组隔离，不共享账户状态。
worker 回收后缓存重建；不承诺跨 worker 或任意外部策略的派生结果共享。

## 独立复跑与观测

~~~powershell
python -m strategy_lab replay --batch output/strategy_lab/research_candidates --candidate-id <candidate_id> --profile <固定profile.json> --output output/strategy_lab/replay_one
~~~

replay 复核原始候选库，只将选中候选导入新运行账本，通过相同常驻 worker、内存保护和账户执行。
该运行恢复时用 resume 并再次传同一个 --candidate-id；更换选择会触发身份拒绝。

report/coverage 的 diversity 分别统计源内结构、原始 buy/sell+数值评分输出、净值路径，以及引擎
提供时的实际 fills 路径（排除订单/成交/任务等管理 ID，保留股票、槽位等交易身份）；
同时保留无买入意图、无成交和缺证据数量。
原始评分指纹不是排序或交易等价证明；净值相同也不能证明交易相同。未物化 fills 的引擎保持未知。
结构不同不自动意味着行为不同，更不证明样本外独立。所有正式研究与绩效验收仍遵循主合同。
