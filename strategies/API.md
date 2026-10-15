# Strategy Authoring API

Status: active

`strategies.api` 是策略模块唯一允许依赖的公共入口。策略不得从
`strategies.base`、`strategies.factory`、`strategies.templates.runtime`、`core`、`data` 或
`trading` 的实现模块导入作者接口。仓库不提供旧路径转发、别名 shim、双轨解析或静默降级。

## 最小策略合同

`execution_mode` 决定引擎入口：`panel` 用于 V1 `curve` / `assess`，`single` 只接受单票 frame，
`fixed_rebalance` 只走声明式目标权重配置。标准 signal panel 策略都导出零参数 `Strategy`，并实现同一对
公共 hook：

```python
import numpy as np

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "feature_scope": "stock",
        "name": "my_daily_strategy",
        "sort_spec": ["-score"],
        "portfolio_num_j": 2,
        "portfolio_num_i": 2,
    }

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        close = panel.series("close")
        momentum = close.groupby(panel.stock_id_by_row, sort=False).pct_change(20)
        return FeatureBatch(
            columns={"momentum": momentum.to_numpy(copy=False)}
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        momentum = np.asarray(panel.column("momentum"), dtype=float)
        return SignalBatch(
            buy_raw=np.asarray(momentum > 0.1, dtype=bool),
            sell_raw=np.asarray(momentum < 0.0, dtype=bool),
            columns={"score": momentum.copy()},
        )
```

普通 `rule` / `factor` 策略以 `strategies/templates/iterative_template.py` 为唯一默认起点。作者在
一次完整 panel DataFrame 上编写 rolling、shift、指标和条件；框架 sealed panel 已按
`stock_code`, `trade_date` 稳定排序，直接进行 grouped 时序运算。只有独立调用收到未排序输入时
才排序并恢复输入行序，生产路径不重复复制排序完整表。`compute_feature_batch()` /
`compute_signal_batch()` 各只调用公式一次。需要更低开销的数组实现时可使用
`scaffold --profile panel`，直接实现上述数组合同。profile 只决定作者组织方式，不限制算法、模型或辅助代码。

`compute_feature_batch()` 的 DataFrame builder 返回与输入逐行对齐的 `stock_code`、`trade_date`
和派生特征，保留行数与行序；无需带回 OHLCV。若返回任一原始输入列，其值必须与输入一致。
helper 只把派生列投影为 `FeatureBatch`，共享图的 `output_names` 只声明这些派生列及其顺序。
省略返回 OHLCV 不等于允许修改原始行情，框架仍保有完整的只读基础 panel。

策略只返回原始买卖意图，不写 `direction`、最终信号、下一根行情或成交状态。框架统一拥有窗口、
择时、板块、冲突、T+1、可成交预检、TopN、费用、持仓和净值。所有作者合同只从
`strategies.api` 导入；框架实现模块不是稳定作者接口。

`sort_spec` 只能引用策略生成的数值优先级列。所有买入候选行上的排序值必须是非布尔的有限实数；
数字字符串、`NaN` 和正负无穷不会被转换或降级处理。`stock_code` 由框架自动追加为确定性并列键，
不应写进 `sort_spec`。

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

`LoadedStrategyDescriptor.plan` 是所有 V1 策略模式的唯一策略执行计划。panel 模式的 descriptor 计划
必须携带编译后的 `SharedStrategyPlan`，由生产 executor 进一步消费 shared feature plan；single 模式的
计划拥有 `build_single_signals(frame)`；fixed-rebalance 模式只记录目标权重能力。运行时消费 plan，不按
Web、CLI 或源码目录选择包装器，也不提供异常 fallback。直接 `StrategyPlan.compile()` 的作者或测试调用
如果明确省略 graph、kernel 和 shared plan，可以使用 `author_hook_compatibility` 走一次显式 hook 兼容
观察；该标记不会出现在 descriptor-loaded 生产计划的计算替代路径中。`StrategyPlan.to_dict()` 只暴露
schema、owner、hook、阶段和 plan hash，不暴露可变运行时状态。

生产 panel 策略必须在 `Strategy.FEATURE_GRAPH` 绑定共享图，由 descriptor loader 编译为共享特征计划。
普通 Pandas/NumPy 特征 hook 可用 `build_shared_panel_feature_graph(Strategy, graph_id=..., input_names=...,
output_names=...)` 装配；真实输入和全部输出（含顺序、dtype）必须显式声明。默认 `iterative_template.py`
和完整 `capability_showcase.py` 均提供这种装配。信号 hook 消费已物化特征，不重复计算特征。
如果 feature graph 已产生 market passthrough 源列，这些列只归 feature 所有；通过显式
`PLAN_OUTPUT_BOUNDARIES` 将新注入的 rank/aggregate/transform 列归给 market，避免重复归属。
完整写法见 `capability_showcase.py`。

也可直接使用公共 `SharedFeatureGraph`、`SharedFeatureNodeSpec`、`SharedBaseRef`、`SharedFeatureRef`
声明标准运算节点。图中的节点分别声明 `stock`、`date`、`date_group`、`row` 或 `panel` scope；
loader/compiler 负责依赖、因果性与输出校验，runtime 负责执行和调度。
旧版 `FeatureGraph` / `.add()` 仅用于直接作者兼容观察，不能用于 descriptor-loaded 生产回测；
仅实现 `compute_features` / `compute_signals` 而没有共享图同样会被拒绝。不要关闭计划校验或改走 fallback。

```python
from strategies.api import BaseStrategy, SharedBaseRef, SharedFeatureGraph, SharedFeatureNodeSpec, SharedFeatureRef


FEATURE_GRAPH = SharedFeatureGraph()
FEATURE_GRAPH.add_node(SharedFeatureNodeSpec(
    node_id="stock_momentum",
    operation_id="pct_change",
    inputs=(SharedBaseRef("close"),),
    output=SharedFeatureRef("momentum_20", node_id="stock_momentum"),
    params={"periods": 20},
    required_raw_fields=("close",),
    scope="stock",
    lookback=20,
))


class Strategy(BaseStrategy):
    FEATURE_GRAPH = FEATURE_GRAPH
```

`StandardStockKernel` 使用数组/Numba 后端；任意 Python/Pandas 函数不能仅靠修改标志获得稳定 CPU
加速。自定义 kernel 必须保证不访问未声明状态，并且只有真实的非 Python backend 才可声明并行安全。
内置 Numba kernel 使用持久化编译缓存，但每个新进程首次调用仍可能有编译成本；性能比较必须区分
cold-start 与 warm-run，并以端到端 wall-clock 与 exact financial digest 为准。
日期截面的标准 rank/percentile/aggregate 节点可使用 `StandardDateKernel`；需要行业或其他分组时设置
`group_input_name`，使每个完整交易日内的分组计算保持位置对齐。

当多个股票内公式共享同一次数组扫描时，可使用 `NativeStockFeatureKernel`；它要求显式输入/输出列、
固定输出顺序、完整 panel 对齐和确定性 dtype。该 kernel 与 `FeatureGraph` 一起由 runtime 分区和合并，
作者不需要编写线程池、worker、共享内存或数组回填。`strategies/templates/native_feature_graph_template.py`
提供直接作者/native 兼容参考；该参考的旧图需迁移到共享图后才能用于生产 descriptor。
普通规则策略以已装配共享图的 `iterative_template.py` 为默认入口。

旧的 `StockFeatureKernel` 仍可用于单一股票内阶段，但复合策略应使用节点图，不能把横截面节点塞进
股票分区。

作者或 agent 可以通过 `python tools/codex_strategy.py compile --module <module> --json` 查看该计划的
可执行解释。该命令只读取 loader/compiler 结果，不创建第二个执行器，也不会改变策略源码。

## Panel 阶段

引擎看到的 panel 阶段顺序固定为：

```text
read and normalize price panel
-> inject declared PIT auxiliary data and reference series
-> compute_features(PanelView) -> FeatureBatch
-> inject market rank and breadth columns
-> apply declared cross-section transforms
-> compute_signals(PanelView) -> SignalBatch
-> framework signal finalization, precheck and stable TopN
-> portfolio engine and result projection
```

`FeatureBatch` 的每列和 `SignalBatch.buy_raw/sell_raw` 必须是一维、长度等于 panel 行数的位置对齐
数组。基础键、OHLCV 和框架列不可覆盖，共享可写底层数组会被拒绝。横截面变换由
`cross_section_transform_specs` 声明；不要在单票 frame 中伪造市场排名。

`feature_scope` 是 panel 策略的显式特征合同，默认值为 `stock`：

- `stock`：`compute_features` 只允许使用各股票自身的历史行；迁移门禁会把完整 panel 中的单股特征
  与同一股票的独立输入结果对照，执行单股隔离测试。
- `cross_section`：`compute_features` 可以使用完整 panel 的横截面状态，因此不要求单股输入与完整
  panel 子集相同；它仍必须接受完整 panel 流水线验证，保持输入顺序不变，并满足 prefix causality。

两种 scope 都不能改变键、行数、行序或 OHLCV，也不能绕过 `FeatureBatch` / `SignalBatch` 的位置对齐
和只读合同。`feature_scope` 不创建第二条运行时路径。

rule/factor profile 的完整 panel 公式由 batch helper 一次调用并直接产生对齐列；panel profile 直接读取
`PanelView`。两种 profile 最终都走同一个 `FeatureBatch`、
`SignalBatch`、`SelectionBatch` 和 `QuoteStore` 执行链，不存在第二条运行时路径。

`apply_guardrails(frame, buy_cond, sell_cond, sort_spec)` 只校验条件对齐、boolean-compatible 值和买入
候选排序值，返回 `(buy_raw, sell_raw, frame)`；它不写 `direction` 或任何标准 signal 列。
`compute_signal_batch()` 将该 tuple 投影为对齐的 `SignalBatch`，之后的 finalization 完全属于框架。

声明 `FEATURE_GRAPH` 后，`compute_signals()` 必须只消费 graph 已物化的列与框架注入的市场列；不得重新
调用 `_compute_panel_features()` 或任何完整 feature builder。复合策略按 `stock -> barrier -> date/date_group
-> barrier -> signal` 组织；跨日期窗口声明 `halo`，跨股票状态不得放入 stock node。

共享计划的 feature output boundary 按作者声明顺序投影；未导出的中间节点仍可参与节点执行和缓存，
但不会越过 descriptor 的 feature 输出边界。节点缓存以节点身份、参数依赖、源码闭包和输入身份为键，
生产入口不写入 feature/signal 整段缓存。

三阶段列所有权不可互换：`stock` scope 的 feature 阶段只生成股票内特征，`cross_section` scope
可以生成依赖完整 panel 的横截面状态；声明的 `mf_*` 市场源及框架 rank、aggregate 和
cross-section 输出仍由各自所有者生成。signal 阶段可组合这些列形成分数和 raw bool 条件，但不得回调
feature builder、覆盖框架输出、读取未来 next-open，或写 `direction`、`buy_signal*`、
`sell_signal*`、`next_up_limit_ok`。仓库不保留 `_add_features()`、
`_add_market_source_features()` 别名。`tools/retired_panel_path_gate.py` 和活动策略迁移测试共同阻止这些
旧路径恢复。

`ArtifactPolicy` 不是策略能力，也不能改变策略或组合执行。程序化 `run_backtest()` 调用可选择 `none`
或 `full`：`none` 不物化报告 DataFrame，`full` 在组合完成后投影并写盘；两者共享同一
`SelectionBatch`、`QuoteStore` 和 financial result，任何财务差异都是合同错误。

panel、single、fixed_rebalance 是互斥执行阶段。panel 和 `use_market_features` 策略固定读取
唯一 canonical 的 `parquet` 完整 panel；缺少 panel 或所需 hook 会在执行前失败，不会回退到
另一条路径。single 只解析 `build_single_signals(frame)`，fixed_rebalance 不解析信号 hook。

## 类型化参数

参数 schema 和运行覆盖均写在 `STRATEGY_META`：

```python
from strategies.api import resolve_declared_parameters


STRATEGY_META = {
    "strategy_parameter_specs": {
        "lookback": {
            "type": "int",
            "default": 20,
            "min": 2,
            "max": 500,
            "description": "Rolling lookback",
        }
    },
    "runtime_parameters": {"lookback": 60},
}

PARAMETERS = resolve_declared_parameters(STRATEGY_META)
```

未声明的覆盖、错误类型、越界值和非法 choice 都直接失败。resolved parameters 会进入完整合同和
hash，保证同一源码在不同参数下具有不同、可审计的运行身份。

## 生产参数圆整规则

进入生产或 `strategy_library.validated` 之前，所有策略可调参数必须按业务量纲圆整，禁止直接
保留训练搜索生成的高精度小数阈值。收益率和比例按百分比百分点或固定业务步长圆整（例如
`0.04` 表示 4%、`0.085` 表示 8.5%）；归一化指标通常不超过两位业务小数，比例比率通常
保留一位小数，交易日/窗口/数量/金额使用整数，权重和评分系数通常保留不超过两位小数。
圆整发生在信号比较或评分计算之前；只在 UI、报告或 JSON 展示层四舍五入不合格。

圆整是量纲感知的：`0.04` 表示 4% 的小数口径，不能因为规则要求“圆整”而直接截断为整数 `0`。
例外仅限明确的数据单位或数值稳定性需要，并且必须在参数合同或研究证据中记录原因。生产
晋级必须使用圆整后的源码重新完成固定窗口、样本外、成本压力和稳健性验证。

## PIT 与参考序列

公共工具包括：

- `StrategyDataInputs`
- `point_in_time_join()` / `point_in_time_join_many()`
- `align_reference_series()`
- `apply_declared_data_inputs()`

辅助数据必须使用真实 `available_at`，框架只做向后 as-of 或精确日期连接，并验证输出未使用晚于
信号日的信息。声明 PIT 或 reference 输入会强制要求完整 panel 数据源；程序化 batch 调用通过
`strategy_data_inputs` 提供已加载 frame。当前标准
`main.py` session 没有通用数据 provider，因此 bootstrap 不宣称支持该能力；声明后会在
preflight 显式失败，而不是忽略数据合同。

## 组合高级合同

以下公共类型和校验器已经可用于 schema、scaffold、静态检查及独立工具：

- `PositionPolicySpec`
- `PortfolioConstructionSpec`
- `TargetWeightContext`
- `TargetWeightPlan`
- `validate_target_weights()`
- `build_target_weights` hook 合同

现有 V1 signal engines 不消费 `PositionPolicySpec`，配置驱动的 `fixed_rebalance` 也不会调用策略
的 `build_target_weights`。动态策略只能由独立的 `portfolio.engine=target_weight` 消费；未适配的
`position_policy`、辅助数据、择时和板块能力仍在该引擎 preflight fail-closed，不能把策略权重语义
隐式塞进 `fixed_rebalance`，也不能保留两套解释路径。

### 动态仓位基础合同（实施中）

`portfolio_construction.mode="target_weight"` 已支持加载、编译和 `portfolio.engine=target_weight` 的
`curve` / `assess` 执行；执行形状始终为 `panel`，
不填写 `sort_spec`、`top_n` 或 `portfolio_num_j/i`，也不实现买卖信号 hook。特征使用同一
shared feature graph，市场及横截面特征可独立计算。

- `allocation_method="custom"` 需要 `build_target_weights(context)`；`equal_weight`、`score_weight`
  和 `inverse_volatility` 使用声明式 provider，不能同时提供自定义 hook。
- `ResolvedPortfolioPolicy.resolve(cfg.portfolio, construction)` 取账户与策略限制的交集。
  `max_positions=0` 无数量上限；`cash_buffer` 取更严格值并只约束一次总敞口。
- `allocate_target_weights(frame, policy=policy, method="equal_weight", target_exposure=0.3)`
  返回占账户总权益的绝对权重。必需列包括 `stock_code` 和非空 bool 的资格列；评分/波动率列
  由算法决定。并列按股票代码排序，单股上限截断的余量留作现金，全零评分产生空目标。
- `TargetWeightContext.actual_weights` 表示实际账户，`last_target_weights` 表示上次目标。
  `previous_weights` 明确作为后者的兼容字段；二者显式传入时必须相同。账户映射和嵌套参数只读，
  `market_slice` 每次返回隔离副本，构造时拒绝未来行。`positions`、`sellable_quantities`、
  `average_costs`、`mark_prices`、`cash`、`equity` 等数据由执行层提供。
- provider 返回 `{}` 或全零权重表示清仓意图，`None` 表示不生成新目标；非法返回和异常不会被
  转成 `None`。`validate_absolute_weights()` 是框架内部的动态校验器；既有公共
  `validate_target_weights()` 保留非空目标和归一化工具语义。
- 新合同固定 `decision_timing="close"`、`execution_timing="next_open"`、
  `retry_policy="next_session"`。调仓日可为 `daily/week_end/month_end/custom`，自定义日期必须为
  不重复的 ISO 日期。标准 runner 按官方交易日调度、冻结数量、重试，并发布目标、意图、成交、
  持仓、逐日账户与程序 identity 产物；窗口外的后继执行只记录目标而不制造成交。`curve` 投影
  账户净值曲线，`assess` 使用实际 broker fills 和标记账户账本生成交易段评估，不借用 TopN 的
  合成 signal 评估。
- 当前引擎只接受 `portfolio.engine=target_weight`、`run_mode` 为 `curve` 或 `assess`、`after_close` 决策、买卖均为
  `next_open`、`exec_shift_t1=True`、无盘中/盘后固定价执行以及 `force_close_mode=mark_to_market`。
  开盘成交的可交易性只依据该时点有效开盘价；日成交量参与率 `trade_constraints.enable_volume_limit=True`
  因需要日终量而明确拒绝。
  NAV/drawdown 风控、`position_policy`、auxiliary/reference provider、index/board timing 与 membership
  filters、signal grouping 和 `position_size_method` 覆盖均明确拒绝，两个 run mode 都不放宽这些限制。
  Web catalog 的 `target_weight_reference` 是受控 local adapter，只按 curve 合同运行并将目标与实际
  账户分开展示；它不公开 assess。

进度及验证证据见[动态目标仓位重构计划](../docs/architecture/DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md)。

## 当前运行能力

| 能力 | 标准 V1 session | 程序化工具 | 行为 |
| --- | --- | --- | --- |
| 单票时序、TopN、择时、市场 rank/breadth | 支持 | 支持 | 现有 signal engines 执行 |
| panel features / panel signals | 支持 | 支持 | 强制完整 panel 和 `execution_mode=panel` |
| cross-section transforms | 支持 | 支持 | 在 panel signals 前执行 |
| typed parameters | 支持 | 支持 | 加载时解析并写入合同 hash |
| PIT auxiliary / reference series | 无通用 provider | 支持传入 `StrategyDataInputs` | 标准 session preflight 拒绝 |
| position / portfolio / target weight | target-weight curve / assess | schema、绝对权重分配、无槽位计划、动态 runner、CLI 与 Web reference | curve 投影账户曲线；assess 评估实际 broker 账本；Web reference 仅 curve；未适配组合能力 preflight 拒绝 |

当前活动清单为 77 个直接定义的 V1 源码 owner：75 个 panel、1 个 single、1 个 fixed-rebalance。能力审计计数为
76 time-series rules、75 panel features、73 panel signals、40 extra price columns、
30 market features、30 market breadth、23 index timing、13 market rank、1 board membership、
2 drawdown risk、2 portfolio construction、2 target-weight decision 和 1 single signal。73 个信号型
panel 模块接受完整流水线、输入顺序不变与 prefix causality 测试；两个动态目标仓位程序只运行共享
feature 和专用 close-decision/next-open 账本合同。`feature_scope=stock` 的模块还接受单股特征隔离测试，
`cross_section` 模块则验证完整 panel 横截面合同，不宣称单股隔离。
27 个活动 Web 信号策略还在有效本地数据窗口经真实 Web execution chain 全部完成；动态目标仓位
reference adapter 受控 re-export canonical source，不重复计入 direct-class owner，并按独立 curve 合同运行；
它不向 Web 公开 assess。该清单证明现有能力已
迁入唯一运行合同，不表示上表中 fail-closed 的高级能力已获得标准 session provider。

能力注册表描述依赖、输入、hook 和运行前提，不是指标或模型白名单。日线 OHLCV 策略通常已经由
时序特征、市场 rank/breadth、panel、择时、类型化参数和引擎风控覆盖；只有策略确实需要新的
数据所有权或执行语义时，才应增加高级工具。

查询时显式传 `--runtime v1`，使每项记录同时返回当前标准 runtime 的 `status`、缺失能力和原因。
`--available-only` 只隐藏当前 runtime 不可执行的注册项，不代表底层数据一定完整。字段目录与当前
配置请求列分别通过 `fields` 和 `fields --configured` 查看：

```powershell
python tools/codex_strategy.py capabilities --runtime v1 --available-only
python tools/codex_strategy.py capabilities --runtime v1 --id <capability> --json
python tools/codex_strategy.py fields --id <field> --json
python tools/codex_strategy.py fields --configured
```

## 验证入口

```powershell
python tools/codex_strategy.py capabilities --runtime v1 --id <capability> --json
python tools/codex_strategy.py fields --configured
python tools/codex_strategy.py scaffold --name <name> --profile <rule|factor|panel> --runtime v1
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time <yyyymmdd> --end-time <yyyymmdd>
python tools/codex_strategy.py check --module strategy_library.generated.<name>
python tools/validate_strategy_spec.py strategy_library.generated.<name>
python tools/strategy_static_check.py strategy_library/generated/<name>.py --enforce-independence
```

普通单策略循环直接运行固定的 `backtest` 命令；独立 `check` 和 spec validator 是按需诊断，不是
前置门禁。capability 和 scaffold 同样不是普通 OHLCV 策略的前置步骤。scaffold 默认拒绝标准 V1
不可用的能力；`--allow-unavailable-runtime` 只允许为 schema 或自备程序化 runtime 生成源码，
不会使该模块在标准 V1 session 中变为可执行。

当策略需要进入 Web 库或作为新策略集合交付时，必须启用 `--enforce-independence`。门禁拒绝
完成策略命名空间（`builtin`、`generated`、`validated`、`web.strategy_library`）导入，要求
`STRATEGY_META.independence.signal_family` 唯一且 `research_basis=raw_market_data`，并把目标源码
与仓库中既有 canonical/Web 参考的归一化信号 AST 相似度限制在 0.92 以下；参数改名或阈值微调
不能绕过该规则。研究只允许从原始 OHLCV/amount 重新构造信号逻辑。

归一化信号逻辑 token 由 `strategies.independence` 统一提供，静态独立性检查和 Web owner drift 审计共享
同一个实现。Web logic drift 必须在 `config/web_strategy_drift_dispositions.json` 中明确保留、合并或退役，
不会自动用 canonical 源覆盖目录内 owner。

`validate_strategy_module()`、`probe_strategy_behavior()` 和 runtime preflight 均从
`strategies.api` 暴露。不存在第二套 spec validator 或可选 loader fallback。

## 具体 Web 特征公式的所有权

`strategies.api` 保留通用作者、计划和计算合同。以下 Web 家族公式已移至
`web.strategy_features.profiles`，原导出和 `strategies.native_strategy*profiles` 模块路径已移除：

`ACCEPTANCE_OUTPUTS`, `BREADTH_ROTATION_DATE_OUTPUTS`, `BREADTH_ROTATION_STOCK_OUTPUTS`, `build_bulk_rsi_signals`, `COMMON_2021_OPENING_OUTPUTS`, `COMMON_2021_OUTPUTS`, `FRESH_OUTPUTS`, `make_acceleration_feature_graph`, `make_breadth_rotation_feature_graph`, `make_bulk_rsi_feature_graph`, `make_compression_feature_graph`, `make_intraday_feature_graph`, `make_post_burst_feature_graph`, `make_shock_feature_graph`, `make_standard_ohlcv_feature_graph`, `make_trend_repair_feature_graph`, `TREND_MOMENTUM_OUTPUTS`, `TREND_OUTPUTS`。

外部策略如果导入这些家族公式，应更新导入或把公式放回自己的业务源码。
仓库内 27 个 Web owner 仅调整导入与对应描述源码哈希，策略目录、配置、参数和信号语义不变。
源码身份变化会使旧 cache generation 失效，应使用正常重建流程生成当前结果。
通用原生特征构建仍由 `strategies.native_feature_runtime` 提供；共享分组、rolling 参考实现和
排名原语由 `core.array_ops` 提供，不承载家族公式。
