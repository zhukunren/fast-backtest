# 运行计划、native 与性能

Status: canonical advanced reference

仅在解释计划、优化或维护运行时时读取；普通策略不要求手写图。

## 加载生命周期

`load_strategy_descriptor()` 是加载后的唯一事实源：

```text
import module
-> instantiate Strategy
-> parse CompleteStrategySpec once
-> resolve typed parameters once
-> derive hooks and StrategyRequirements
-> compile one immutable StrategyPlan
-> publish LoadedStrategyDescriptor
-> runtime preflight
-> execute
```

`LoadedStrategyDescriptor.contract` 持有完整合同。`spec`、`risk_control`、`advanced` 和
`parameters` 是该合同的只读投影；runner、metadata 和 `strategy_spec.json` 使用同一个合同及
`contract_hash`，不会再次从模块拼装配置。

受信批量 loader 可显式传入 `StrategyCompilationContext`，在同一冻结来源内复用有界、不可变的
普通 panel hook 编译子结构。每条实例仍解析实际参数/合同/能力要求并编译自己的 StrategyPlan，
feature hook 重新绑定到本实例，不保留另一候选的策略对象、派生数组或账户状态。
自定义 graph、kernel 和其他执行形状按完整原生编译处理；该优化不是执行模式回退。
相同截面 schema 可复用不可变 IR，实际执行仍创建独立的列存储与诊断。
计划身份采用嵌套规范 JSON，内存计划的输出键采用稳定顺序；不同进程 hash seed 不改变同一合同的身份。

`LoadedStrategyDescriptor.plan` 是所有 V1 策略模式的唯一策略执行计划。panel 模式的 descriptor 计划
必须携带编译后的 `SharedStrategyPlan`，由生产 executor 进一步消费 shared feature plan；single 模式的
计划拥有 `build_single_signals(frame)`；fixed-rebalance 模式只记录目标权重能力。运行时消费 plan，不按
Web、CLI 或源码目录选择包装器，也不提供异常 fallback。普通 hook 与显式共享图都在加载阶段编译；
直接 `StrategyPlan.compile()` 也遵循相同规则。准备回测和单股执行要求显式传入已加载计划，不会临时补编译。
`StrategyPlan.to_dict()` 只暴露 schema、owner、hook、阶段和 plan hash，不暴露可变运行时状态。

需要节点调度时使用 `SharedFeatureGraph`，它是唯一受支持的图合同。节点声明完整输入、输出、scope、
lookback 和纯计算约束；框架决定合法的并行分区。普通策略 hook 不会因资源配置被强制并发。

```python
from strategies.api import SharedBaseRef, SharedFeatureGraph

FEATURE_GRAPH = SharedFeatureGraph()
FEATURE_GRAPH.add(
    node_id="stock_momentum",
    operation_id="pct_change",
    output_name="momentum_20",
    inputs=(SharedBaseRef("close"),),
    params={"periods": 20},
    scope="stock",
    lookback=20,
)
```

将图赋给策略类的 `FEATURE_GRAPH`；策略仍须提供模式要求的 hook。自定义公式使用显式 batch kernel，
无需增加图转换层。旧 `FeatureGraph` / `FeatureNodeSpec` 作者别名和旧波次执行器已经退役。

`StandardStockKernel` 使用数组/Numba 后端；任意 Python/Pandas 函数不能仅靠修改标志获得稳定 CPU
加速。自定义 kernel 必须保证不访问未声明状态，并且只有真实的非 Python backend 才可声明并行安全。
内置 Numba kernel 使用持久化编译缓存，但每个新进程首次调用仍可能有编译成本；性能比较必须区分
cold-start 与 warm-run，并以端到端 wall-clock 与 exact financial digest 为准。
日期截面的标准 rank/percentile/aggregate 节点可使用 `StandardDateKernel`；需要行业或其他分组时设置
`group_input_name`，使每个完整交易日内的分组计算保持位置对齐。

当多个股票内公式共享同一次数组扫描时，可使用 `NativeStockFeatureKernel`；它要求显式输入/输出列、
固定输出顺序、完整 panel 对齐和确定性 dtype。该 kernel 与 `SharedFeatureGraph` 一起由 runtime 分区和合并，
作者不需要编写线程池、worker、共享内存或数组回填。`strategies/templates/native_feature_graph_template.py`
提供可运行参考；普通规则/因子策略仍以 `iterative_template.py` 为默认入口。

旧的 `StockFeatureKernel` 仍可用于单一股票内阶段，但复合策略应使用节点图，不能把横截面节点塞进
股票分区。

作者或 agent 可以通过 `python tools/codex_strategy.py compile --module <module> --json` 查看该计划的
可执行解释。该命令只读取 loader/compiler 结果，不创建第二个执行器，也不会改变策略源码。

## Native Graph 使用边界

先用默认模板完成一条正确的完整 panel 回测；只有 profile 明确是股票内纯计算、Panel 足够大且
`KERNEL_THREADS=1` 与 native graph 的 raw signal/financial digest 已经 exact 一致时，才迁移
`FEATURE_GRAPH`。常用股票内 rolling、shift、pct_change 可使用 `StandardStockKernel`；多个相关数组
公式可以封装为 `NativeStockFeatureKernel`，但 kernel 必须只读取声明的只读输入，并返回固定顺序、固定
dtype、与 panel 行一一对应的输出列。

复合策略的推荐结构是：

```text
stock-local time-series node(s)
    -> barrier
same-date date/date_group node(s), when required
    -> barrier
compute_signals / pure signal kernel
    -> framework selection, portfolio, broker and NAV
```

跨股票或跨日期状态不能放进 stock 节点。date 节点必须看到完整交易日截面；跨日期 rolling 必须声明
`halo` 或使用等价的前缀状态。信号函数只能消费已经物化的特征和框架注入列，不得再次调用 feature
builder，否则会重复计算、覆盖输入列，或改变结果所有权。

## 迁移与验收

1. 固定同一 Panel/PIT、配置、窗口、股票池和 execution policy，先保存迁移前 digest。
2. 为每个节点写清 `inputs`、`outputs`、`scope`、`lookback`、`warmup`、`halo`、`backend`、
   `deterministic` 和 `parallel_safe`；输出列只保留后续信号/市场阶段真正需要的列。
3. 先比较 feature、market/rank、raw buy/sell 和 candidate priority；再比较 selection、orders、
   fills、positions、cash、equity、trades 和 metrics 的 semantic digest。
4. 结果 exact 通过后，使用相同 workload 交错测量 1 worker 与 2/4 workers 的端到端 wall、backtest
   wall、RSS/USS/working set 和阶段耗时。`--quick` 只验证命令链，不构成性能通过。
5. 任一 financial digest 变化、节点边界不清或 working set 退化时，回到顺序路径或修正 Graph，不能
   通过放宽比较容差、缩短窗口或删除候选行来验收。

## 生命周期与产物边界

每个策略独立保存公式、函数与派生数组。普通 hook 每轮重算；显式图缓存绑定策略 owner、完整源码、
合同、计划及输入身份，缺少来源身份不缓存。不同策略不得共享派生结果。图只投影声明的 feature 输出，
中间节点不越过输出边界；缓存命中不会省略 signal 计算。
`ArtifactPolicy` 是报告物化政策，不是策略能力。none/full 共享相同金融结果；准备后计算不写盘，
结果投影和发布由会话所有。当前系统架构见 [运行时架构](../../../docs/architecture/CURRENT_ARCHITECTURE.md)。
本文的代码块是接口片段；完整可运行的 native 参考为 [native_feature_graph_template.py](../native_feature_graph_template.py)。
