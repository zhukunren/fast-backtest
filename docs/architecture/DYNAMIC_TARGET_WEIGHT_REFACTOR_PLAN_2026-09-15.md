# 动态目标仓位能力与执行引擎重构计划

状态：`SUPPORTED_SCOPE_IMPLEMENTED / NAV_DD_IMPLEMENTED / VALIDATION_PAUSED_AT_USER_REQUEST`
制定日期：2026-09-15
规划时源码：`main`，`57068d224f6a39af03a630bccf234f0116b101a5`；规划开始时工作树干净。
适用范围：当前完整 V1 工作区的组合构建接口、执行链、策略工具、结果及 Web 接入。

2026-11-14 保存断点：NAV/DD 实际账户适配、目标/实际分离、风险订单重试和风险事件按执行顺序
投影已实施；风险专项 **15 passed**，标准 CLI curve/assess 接入及完整作者门禁已执行通过。
用户要求暂停测试并提交推送，第 12 轮 full/all 因此中止，W10/W11 未获得的完整或外部证据不补记通过。

基础合同、无槽位编译、纯特征入口、broker 结算/预算、逐日执行和 `target_weight` curve/assess preset 已实施。
2026-11-13 已按用户本轮要求实现实际账户 NAV/DD 风控；标准 CLI 支持 curve/assess，Web 组合结果仍按
curve 展示。具体活动策略由当前 catalog 决定，历史 reference 不保证仍在库内。本文保留完整目标方案和
历史实施记录；当前实现事实仍以
[`CURRENT_ARCHITECTURE.md`](CURRENT_ARCHITECTURE.md)、
[`strategies/API.md`](../../strategies/API.md) 和实际源码为准。
实施从规划时的 `57068d22` 继续，接手时已有四个策略合同文件的未提交初稿；未覆盖这些初稿或其他用户变更。

## 1. 目标与最终形态

策略作者和 LLM 编写一套可重复执行的选股、资金分配公式，框架在约定的调仓日提供因果数据和
实际账户状态，调用公式、校验目标、生成差额订单并维护账本。作者无需逐个交易日填写股票及权重，
回测期间无需调用在线 LLM。

最终产品形态固定为：

| 层次 | 交付 | 职责 |
| --- | --- | --- |
| 用户配置 | 可选的“动态目标仓位”模式 | 选择一次组合方式，保存可复现的 resolved config |
| 策略能力 | `portfolio_construction`、`target_weight_decision` | 声明规则或实现 `build_target_weights(context)` |
| 引擎入口 | 新内置预设 `portfolio.engine=target_weight` | 调度目标计算、账户反馈和调仓；最终支持 `curve/assess` |
| 共享执行基础 | 现有 broker、费用、交易约束、手数与估值组件 | 订单、成交、现金、实际持仓和净值的唯一事实来源 |

`target_weight` 现为第六个内置预设，不是外部引擎插件。等权、评分加权、逆波动率和
自定义公式共用此入口，不为每一种分配算法增加引擎。

现有五种引擎保留各自金融语义。`fixed_rebalance` 继续从配置取权重，不隐式调用策略 hook；
两种权重模式可共享具有相同语义的调仓基础组件。`single` 不表示组合回测，明确拒绝动态权重模式。

## 2. 当前事实与本轮边界

### 2.1 规划时核对的接入缺口

| 当前文件或边界 | 当前事实 | 实施要求 |
| --- | --- | --- |
| `strategies/portfolio.py` | 已有 context、plan 和校验器；拒绝空组合及零敞口，默认配置会归一化 | 定义现金、全空仓、实际账户和不调仓合同；保留已有独立工具的既定含义 |
| `strategies/advanced.py` | 组合 mode 混合了 TopN 与分配算法；已有现金、单股及换手参数 | 新正式路径区分“决策方式”和“分配算法”，只形成一份有效配置 |
| `strategies/spec.py` | `sort_spec`、`portfolio_num_j/i` 为普通策略要求，TopN 为两者乘积 | 目标模式不再要求槽位元信息；信号策略继续原有校验 |
| `strategies/authoring/requirements.py`、`app/runtime_bootstrap_service.py` | 标准环境尚不承诺目标权重运行能力 | 根据选定引擎及真实执行支持计算 capability，禁止全局无条件放行 |
| `strategies/protocol.py`、`strategies/plan_lowering.py` | 可发现权重 hook；主 panel 合同仍围绕 feature/signal/selection | 将因果特征和逐次权重 provider 编入 descriptor-owned plan |
| `backtest/engines/registry.py` | 规划时目标权重绑定 `requires_strategy=False`、仅 curve 和 rebalance 产物 | 将决策类型、来源、支持模式及结果类型解耦，并验证合法组合 |
| `backtest/decisions/contracts.py` | 已有静态权重及日期 schedule；没有逐日账户反馈程序合同 | 显式携带动态程序，逐次产生目标快照 |
| `backtest/broker/runner.py` | `max_positions<=0` 回退为槽位乘积 | 动态入口使用独立持仓上限语义，不修改旧 broker 的默认行为 |
| `backtest/static_allocation.py` | 固定权重调仓使用开盘冻结数量和共享 `SimpleBroker` | 抽取真实共用的数量与执行职责，避免复制整套资金循环 |
| `backtest/execution_state_machine.py` | 仅拥有日期/阶段顺序，各 policy 负责账户变化 | 不能把共享 dispatcher 当成已经统一的账户执行实现 |
| `backtest/broker/engine.py` | 持有现金、仓位及成交记账；`sell()` 本身不等于完整 T+1 预检 | 查清并补齐可卖数量来源及调用边界，验证加减仓下的结算语义 |

规划依据当前 `tools/*.py`、`backtest/fixed_rebalance_runner.py` 和 Web 目录级策略源码布局。
不套用其他工作区中工具迁移或源码合并后的路径及验收结论。

### 2.2 纳入范围

- 动态持股数量、不等权、现金与全空仓、已有持仓加减仓。
- 声明式分配规则与自定义公式，统一目标权重和执行合同。
- 当前标准 panel 特征、横截面、已支持市场数据能力的复用；股票池资格不依赖未来成交结果。
- 因果账户视图、订单生命周期、交易限制、结果和 Web 展示。
- CLI、六个 canonical Codex 命令、rule/factor/panel scaffold、能力查询和长期作者门禁。
- 受影响职责的必要去重、配置与模式解耦、可复现验证和性能证据。

### 2.3 独立保留的后续事项

本轮不包含在线 LLM 每日推理、实盘下单、杠杆/做空/衍生品、分钟级调仓、通用优化器平台或
全仓库目录重排。现有未运行的 `position_policy`、通用 PIT/reference provider 不因新增权重引擎
自动获得支持；未接通的组合必须在 preflight 明确拒绝。

现有风控若会改变持仓，必须有经过验证的动态引擎适配才能声明兼容。新策略止盈止损库不是本轮
默认交付。普通策略研究仍按 draft 工作流执行，不引入 campaign、promotion 或 sealed 前置条件。

## 3. 作者合同与组合语义

### 3.1 两类规则，共用一个执行入口

新正式路径使用 `portfolio_construction.mode=target_weight`，算法选择为独立字段
`allocation_method`：`custom`、`equal_weight`、`score_weight`、`inverse_volatility`。
这些是拟新增的配置合同；W01 必须同步 schema、解析、文档和校验，不能只改示例。

- `custom`：策略实现 `build_target_weights(context)`，返回 `Mapping[str, float] | None`。
- 内置方法：策略声明候选资格列、必要的 score/volatility 列、目标总敞口及组合限制；框架运行确定的
  分配函数。需要动态市场状态时，可在自定义 hook 内调用同一公共分配函数。
- 每个策略只有一个有效目标 provider。内置 provider 与自定义 provider 冲突时在启动前拒绝。
- 纯特征继续沿用现有 panel/Feature DAG；目标模式不要求为了通过 loader 编写虚假的买卖信号。
  候选资格是组合输入，不再生成第二套拥有交易含义的 buy/sell 指令。
- 分配逻辑不局限于上述内置算法；自定义公式保留完整表达能力。策略不得自行记账或写入框架持仓。

### 3.2 目标快照

| 返回值或行为 | 规范含义 |
| --- | --- |
| `{"AAA.SZ": 0.18, "BBB.SZ": 0.12}` | 两股分别占账户总权益 18%、12%，计划现金为 70% |
| 非空目标中未出现的已有持仓 | 目标数量最终归零，实际卖出仍受约束 |
| `{}` 或所有值均为零 | 有效全空仓目标；取消旧买入目标并计划卖出持仓 |
| `None` | 本次不生成新目标，允许漂移；已有未完成订单按已声明的重试规则处理 |
| 函数异常、错误类型或非法数值 | 本轮 Invalid，不能解释为不调仓或沿用成功目标 |
| 目标中的股票不在当前可新买资格内 | 不允许新建/增加仓位；已有持仓保留估值和减仓权利，原因进入诊断 |

权重按总权益计，动态路径不做隐式满仓归一化；`cash_target=1-sum(weights)`。
拒绝布尔、数值字符串、NaN/Inf、负权重、规范化后重复股票以及超过有效总敞口的目标。
目标映射只是意图，不能写入实际持仓，也不能把未成交资金视为已经投资。

已有固定配置与独立校验工具的归一化行为有回归合同。动态入口必须显式选择上述语义，
不能全局翻转现有默认值。必要的公共 API 演进应显式版本化并直接更新消费者，避免长期双义解释。

### 3.3 约束及配置的唯一来源

运行层账户限制来自 `portfolio` 配置；策略可声明更严格的组合预算。解析时取单股、总敞口和
数量上限的有效交集，现金下限取更严格值，形成唯一只读 `ResolvedPortfolioPolicy`（拟新增）。
重复现金参数不得在分配时和买入时连续乘两次；无效或无法同时满足的显式配置启动失败。

- 新模式 `max_positions=0` 表示不设数量上限，不回退到 `portfolio_num_j*i`。
- 声明式方法按确定的规则处理单股上限；首版截断后剩余资金留现金。重新分配余量必须显式选择，
  不作为隐藏行为。全零评分或无有效候选产生全现金；必需列缺失和非法输入使运行失败。
- 自定义 hook 返回绝对权重，超限目标直接拒绝。作者可显式调用公共分配 helper 满足限制。
- 目标换手为 `0.5 * (sum(abs(target-actual)) + abs(target_cash-actual_cash))`，比较同一决策时点的
  实际漂移后权重，首次建仓也计入；超限默认拒绝。实际成交换手另按成交额统计，两者不混用。
- 账户因价格漂移或卖出受阻暂时超限时，允许计算减仓目标；买入不得扩大已有违规风险。
  不能因超限而虚构已卖出，也不能把风险校验器变成可任意替换策略的资金分配器。
- 已适配的强制风控优先于普通目标买入；风险约束后的有效目标和原因必须记录。风险减仓撤销
  冲突的待买订单，恢复必须经过当时风险规则和新决策，不能自动补回旧目标。

### 3.4 策略可见上下文

扩展 `TargetWeightContext`，以只读合同提供：

- `decision_date/as_of`、计划执行日期和交易阶段，均由官方交易日历决定。
- 因果 feature 视图、候选资格与当前持仓所需行情；不暴露未来行、可写完整 panel 或完整 QuoteStore。
- 实际现金、总权益、持仓数量、可卖数量、决策时点估值和实际权重；浮盈亏从真实成交成本计算。
- `last_target_weights` 和 `actual_weights` 使用不同字段；现有 `previous_weights` 不再同时承载两种含义。
- 已解析策略参数、有效组合约束和有限的执行反馈。

账户与结算状态由执行层拥有。作者使用纯函数；不依赖模块级可变状态，不在策略内维护另一份
现金/仓位账本。返回值与上下文引用都必须防止跨日期、跨回测的可写共享。

## 4. 时点、订单与金融执行

### 4.1 首版执行协议

首版完整交付采用“收盘后决策、下一交易日开盘执行”。每日/每周/每月/指定日期均表示决策日：
周/月模式在该周/月最后一个交易日收盘后决策，下一交易日开盘执行。其他时点组合在真实实现和
验证前明确拒绝，不能借用旧 fixed-rebalance 的配置宣称兼容。

```mermaid
flowchart LR
    A[当日已完成的行情与因果特征] --> C[构建只读决策上下文]
    B[当日收盘后的实际账户] --> C
    C --> D[策略公式或声明式分配函数]
    D --> E[校验并记录目标快照]
    E --> F[下一交易日开盘冻结目标数量]
    F --> G[先卖后买与实际成交记账]
    G --> H[收盘估值和执行差异]
    H --> B
```

开盘数量根据已冻结的目标权重、该执行阶段可用价格与交易前权益计算一次。
开盘价可以用于该阶段的数量准备，不回传给前一日决策；当日 high/low/close 不参与开盘选股或数量计算。
成交限制严格调用共享的阶段报价合同；依赖日线成交量等事后字段的成交模拟假设只在执行层应用并
记录，不反馈为决策时点已知的流动性信号。

预热数据仅用于起始日之前可见的公式计算和首个有效目标。没有可用前序决策时账户先保持现金。
终止日之后的订单不执行，窗口末按市值估值，不制造强制卖出或虚假退出交易。

### 4.2 从目标到成交

1. 目标与实际持仓取股票并集；所有列表及并列处理稳定排序，不能由 set/dict 的偶然遍历决定成交。
2. 用同一份交易前权益冻结数量，保留 `decision_id/target_id`；先规划减仓，再规划加仓。
3. 卖出受可卖数量、停牌、跌停、成交量和手数限制。A 股手数使用 `trading/lot_rules.py`，
   不把所有板块硬编码成 100 股；T+1 以实际成交日期及官方交易日为依据。
4. 仅已发生的卖出成交增加买入可用现金；预计卖出收入不算现金。费用、滑点及最低佣金纳入可负担数量。
5. 资金不足时先按各股票正向资金缺口同比例缩量，再用共享费用/手数算法确定可负担数量，
   以股票代码稳定排序处理余量；剩余不足一手资金留现金。不能由偶然迭代顺序让首股吃完资金。
6. 每笔实际 fill 只记账一次，现金、股数、成本和可卖数量随 fill 更新；目标差异和拒绝原因单独记录。
7. 持仓涨停/跌停或没有当日成交数据时仍在账本中。估值使用阶段允许价格或明确标记的最后已知价格；
   无可用历史估值的非零持仓失败，不能按零价值丢弃。

新增结算数量跟踪必须由同一成交事件生成；不能仅调用 `SimpleBroker.sell()` 就宣称 T+1 已覆盖，
也不能为了新模式维护与 broker 独立漂移的影子现金。

### 4.3 未成交、重试与调仓频率

- 首版明确 `retry_policy=next_session`：未完成差额在后续交易日开盘重试，直到被新目标覆盖或窗口结束。
- 只重试原订单未成交差额；已完成的周/月目标不因价格漂移每天重新平衡。
- 新目标在其生效阶段撤销被替代目标的剩余订单，按当时实际账户重建差额。`None` 不替换旧目标，
  空映射会替换为清仓目标。缺少次日行情不能删除持仓或把目标标记已完成。
- 重试前重新检查实际数量、可卖数量、现金和风险；每个原始目标数量及剩余数量可追踪，
  重复调度不得重复成交。风控和其他已发生的 fill 要冲减或取消冲突差额。
- 订单有当日执行尝试和跨日意图两种身份；报告保留父目标、尝试次数、remaining 和终止原因。

## 5. 实现结构与模块职责

以下新增路径是拟定的职责位置，W00 核对当前 owner 后落位；不能用薄 wrapper 或整文件复制代替复用。

| Owner | 现有/拟新增位置 | 边界 |
| --- | --- | --- |
| 作者合同 | `strategies/portfolio.py`、`strategies/advanced.py`、`strategies/api.py` | context、目标和组合配置；不持有 broker 对象 |
| 确定分配函数 | 新 `strategies/portfolio_allocation.py` | 内置规则及可被自定义公式调用的纯函数；不读未来行情、不执行交易 |
| 加载与编译 | `strategies/spec.py`、`protocol.py`、`descriptor.py`、`plan_contracts.py`、`plan_lowering.py` | 根据决策方式编译 features/provider，解除槽位依赖 |
| 会话接线 | `app/runtime_bootstrap_service.py`、`backtest/orchestration/mode_runners.py` | 配置、能力与模式验证；按官方日历建立执行请求 |
| 引擎注册 | `core/enums.py`、`backtest/engines/registry.py`、新 `backtest/engines/target_weight.py` | 明确来源和结果类型；preset 只编排，不复制账本 |
| 动态程序合同 | `backtest/decisions/contracts.py` | 新 `TargetWeightProgramDecision` 包含已编译特征/provider 与身份，每次产生目标计划 |
| 目标执行 owner | 新 `backtest/target_weight/` | runner、context、数量计划、未完成意图及诊断；每项有真实职责 |
| 共享交易基础 | `backtest/broker/`、`backtest/costs.py`、`backtest/constraints.py`、`trading/` | 资金、fills、交易约束、结算数量和手数算法 |
| 结果与评估 | `backtest/result/`、`backtest/evaluation/`、`backtest/artifacts/` | 实际成交驱动的 curve/assess、schema、manifest 和 identity |
| 产品接入 | `tools/codex_strategy.py`、`tools/agent_strategy_backtest.py`、`web/holdings/`、`web/frontend/` | 可选模式、实际持仓和目标差异展示，不再次计算策略公式 |

引擎注册的 `decision_kind` 表达目标意图；决策来源明确为 `config` 或 `strategy`，支持模式、是否需要
策略和执行产物通过注册合同一致性检查。不得单纯删除当前校验条件而放行所有组合。

动态请求携带“可以逐次调用的程序”，不是预先算好的整段目标权重表。实际持仓依赖在日序列中求值；
纯特征可继续并行和缓存。新路径不得先走 TopN/slot allocation 后再改权重。

复用先从费用、手数、预检、数量准备、结算和 fill 记账的现有 owner 入手。只有确实具有同样语义的
固定再平衡片段才抽取共用；现有引擎的卖买顺序和数量冻结规则保持其基线，不强行统一成新协议。

## 6. 性能、资源与基线

### 6.1 内存不足时继续推进

既有运行时计划的代码阶段和正式验收分别登记。当前源码中的历史 L21 记录包含本地 full/all
通过，也包含 Web27 `_004` 部分样本性能回退及资源不足；不能概括为“只差内存、性能已无问题”。
参考 [Luna 执行记录](V1_RESIDENT_RUNTIME_LUNA_EXECUTION_PLAN_2026-09-09.md)。

W00 重新核对报告与源码身份；其他 checkout 的 full gate 或 exact 报告不能直接作为本轮基线。
既有正式性能证据未补齐不阻止本轮代码开发，但不能标记旧重构 DONE，也不能据此发布性能通过声明。

- 本地以小型离线场景、单进程、有限线程验证代码和金融语义，不同时运行多组重测试。
- 按变更面运行 G0/G1；快速性能诊断只证明测量链，不证明正式性能非回退。
- 正式协议保留原窗口、股票池、全部 owner、paired 次数、RSS 和资源保护。低于门槛时记录
  `DEFERRED_RESOURCE`，没有资源变化不循环重跑。不能关闭保护、提高容差或缩小协议后声称通过。
- 若原协议不能恢复，正式重跑使用新报告目录，不拼接身份不同或被中断的样本。
- 正式测量可在资源充足且具有相同冻结输入的机器进行；不把配置远端机器或上传私有数据作为自动前置动作。

### 6.2 两条结果比较关系

| 比较 | 用途 | 条件 |
| --- | --- | --- |
| 原冻结运行时基线 → 其对应待收口候选 | 保留既有重构验收责任 | 源码可恢复、协议身份一致；解释历史真实回退 |
| 本轮实施前源码 → 本轮最终源码 | 证明本轮改动不损坏五种旧引擎 | 相同输入、配置、旧策略和执行语义；金融结果 exact，正式性能按原协议 |

若一个最终候选可以覆盖两项比较，应在报告中分别标明两个参考版本和比较结论，不能用第二项通过
抹掉第一项。新动态功能没有旧实现，其正确性使用手算账本/独立参考与行为不变量验证，不要求与
固定槽位产生相同收益。只在时点、目标、费用及限制完全相同的受控场景做 fixed-rebalance 成对检查。

### 6.3 新路径资源预算

共享完整 panel 与只读 feature store，不为每个交易日复制全部历史或完整市场 DataFrame。
context 只暴露截至当前时点需要的截面和账户字段；逐日账户状态串行，纯特征并行。
账户相关目标不进入仅按源码/行情 hash 命中的全局缓存；不同初始资金、成交、约束和参数必须隔离。

分别测量 feature、target calculation、order planning、execution、reporting 的耗时和进程树峰值 RSS。
测试从小输入扩大日期和股票规模，定位额外内存随必要特征、持仓、交易和产物增长的原因，避免新增
“交易日数 × 完整历史”的复制。量化性能阈值在 W00 的冻结协议中登记，沿用现行非回退规则；
后续不得根据候选结果放宽门槛。新功能的真实容量预算单独记录，不冒充旧功能加速收益。

## 7. 可执行工作包

依赖顺序：`W00 → W01 → W02 → W03 → W04 → W05 → W06 → W07 → W08 → W09 → W10 → W11`。
首个端到端里程碑为 W05，最终功能验收为 W10，正式证据收口为 W11。实际进度见第 9 节。
主实现及核心审查建议使用 GPT-6 Astra；规则冻结后的局部文档、配置和示例任务可使用 Luna。
本计划不要求自动启动子代理；按同一职责顺序逐项执行即可。

### W00：绑定现状、基线和变更面

- [ ] 保存实施起点 commit、实际 diff/新增文件、Python/依赖、panel/PIT/sidecar、配置与已有证据身份。
- [ ] 核对旧 Web27 冻结输入及待收口候选是否可恢复；登记已有回退和资源待验项，不重写历史报告。
- [x] 运行规划器；核对 descriptor/plan、batch、broker/static allocation、五引擎注册及主入口边界；新增路径均有验证分类，动态 session 尚不声明可用。
- [ ] 固定本轮旧行为基线和小型可手算 fixture；确认新增路径将被 `config/change-impact.json` 分类。
- [ ] 登记风险适配范围、资源预算与证据目录 `output/tools/dynamic_target_weight/<run_id>/`。

退出条件：基线可辨识且可重放的部分已验证，无法重放项有具体原因；没有以未知路径或历史通过代替本轮证据。

### W01：冻结公开合同与配置规则

- [x] 在 `strategies/portfolio.py` 明确 `{}`、`None`、零权重、实际/上次目标及隔离 context；动态绝对权重校验位于 `strategies/target_weights.py`。
- [x] 在 `advanced.py`、`config/models.py`、`config/sections_trading.py`、`core/config_validator.py`
  落实决策 mode、算法字段、调仓日、执行时点、重试规则与唯一有效限制。
- [x] 覆盖现金不归一化、单股/总敞口/数量、含现金和首次建仓的换手、重复股票、无效类型和配置冲突。
- [x] 保持固定配置与独立 helper 的既有合同，动态调用明确选择新合同。

退出条件：所有边界都有可执行的正反例；新的校验允许全空仓但不放过非法输入。

### W02：作者入口与编译计划解耦

- [x] 更新 spec/protocol/plan 合同并由现有 descriptor 消费；动态模式拒绝槽位和 signal 元信息，custom 与内置 provider 互斥。
- [x] 复用因果特征、横截面与已支持市场特征，编译 provider 的输入依赖和配置身份；新增纯特征 batch 入口，不提前调用账户公式。
- [x] 更新 `RuntimeEnvironment` 和 bootstrap，按所选引擎计算能力可用性；未支持组合仍 fail closed。
- [x] 新增程序决策合同；完整 panel 特征与账户驱动目标分阶段执行，不事先生成账户相关 schedule。

退出条件：可加载并编译无槽位的动态策略；现有 signal/fixed/single 合同及 prefix causality 均保持有效。

### W03：共享交易基础与结算职责收敛

- [x] 审核 broker、static allocation、costs、constraints 和 lot_rules；共享 phase quote 投影抽到 `backtest/portfolio_quotes.py`，固定路径直接复用。
- [x] 明确唯一 fill 记账入口、可卖数量来源、部分成交和可负担数量计算，补足 T+1 增减仓场景。
- [x] 复用 broker 的成交记账和可负担数量，新增 opt-in T+1 与独立买入现金预算；未复制资金循环或添加 fallback。
- [ ] 用五种旧引擎受控输入验证成交顺序、资金、手数、费用和净值没有变化。

退出条件：新执行 owner 可复用完整交易基础；每个被改动旧消费者有可复现的行为等价证据。

### W04：逐次上下文、目标与订单生命周期

- [x] 建立决策日/执行日调度、只读账户视图、目标校验和开盘冻结数量。
- [x] 实现先卖后买、资金缺口缩量、目标差异记录和受阻持仓估值。
- [x] 实现跨日剩余意图、新目标替代、`None`、全空仓和终止日处理。W07 接入实际账户风控后的待买撤单与重试见
  [目标权重风控合同](../../strategies/templates/reference/target_weight.md#实际账户-navdd-风控)。
- [x] 覆盖确定性、重复调度、失败恢复和两次会话隔离。

退出条件：从预设公式到实际账户反馈的小型日序列闭环通过独立账本核对。

### W05：注册引擎并打通 CLI 首个闭环

- [x] 注册 `target_weight` 的明确来源、curve/assess 能力、结果类型和 lazy factory；其他组合明确拒绝。
- [x] 接通 `app/runtime_bootstrap_service.py`、`backtest/orchestration/mode_runners.py`、引擎请求及结果。
- [x] 从现有 `tools/codex_strategy.py backtest` 正式入口运行同一个小型动态策略的 curve/assess 合同。
- [x] 产出结构化 `summary.json`、目标、订单、fills、实际持仓和净值；assess 另产出实际账本交易段摘要，不由独立旁路脚本替代主链。
- [x] 运行完整作者门禁、offline 链和集成点 quick；记录缺资源项。

退出条件：无需手工逐日权重、无需在线 LLM、无需槽位元信息，主入口完成“公式 → 目标 → 成交 → 下一次账户”。

### W06：声明式分配与策略工具

- [x] 实现等权、评分和逆波动率纯函数，指定分母、零评分、上限截断和剩余现金规则。
- [x] 让自定义公式调用同一 helper；候选 eligibility 与排序优先级使用因果数据。
- [x] 更新 capabilities、scaffold、静态检查及 rule/factor/panel 生成逻辑，禁止为新模式生成占位槽位或假信号。
- [x] 新增可运行参考示例及作者 API 说明；更新完整 showcase 的真实能力声明。
- [x] 六个 canonical 命令全部验证新能力与冲突诊断；完整作者门禁保留原覆盖并扩展。

退出条件：声明式与自定义入口表达同一规则时目标一致，工具声明与真实可执行能力一致。

### W07：风险、账户反馈与关键执行场景

- [x] 接通实际账户 NAV/DD 上限；冲突买单撤销、限制解除及新目标恢复有可追踪事件。收盘观察、下一开盘执行，风险成交与事件关联。
- [x] 验证部分成交后的再次分配、持仓变为 ST/不在新买股票池、受阻清仓和价格漂移超限。
- [x] 验证缺行情、涨跌停、无量、成交量限制、板块手数、最低佣金和现金不足组合场景。
- [x] 未适配的 `position_policy` 或其他高级配置保持 preflight 拒绝，能力清单准确列出范围。

退出条件：目标不会绕过交易/风控约束，实际账户与所有执行反馈一致。

### W08：账本评估、结果与缓存身份

- [x] 用实际 fills、费用现金流与终端实际持仓标记投影 `assess`，覆盖多次加减仓和未平仓库存标记；不得把目标
  或合成成本价当作成交。
- [x] 注册完整的 `curve/assess` supported modes；禁止以旧固定持仓段估算新模式交易。
- [x] 记录每次目标和每日实际仓位、现金、目标/实际换手、集中度、偏离与原因、父目标和订单关联。
- [x] 扩展 schema、manifest、输出 writer/reader、generation identity 与 Web cache projection；模式、公式、约束、调仓及重试配置进入身份。
- [x] 不把目标表当持仓表，不按目标收益生成净值；旧 artifact 由既有版本规则读取。

退出条件：curve、assess、fills、费用和实际持仓相互可核对，缓存不能混用不同组合规则的结果。

### W09：Web 与产品入口

- [x] 添加 checked-in `target_weight_reference` Web owner，配置一次性声明动态组合合同；不兼容组合仍由 session preflight 拒绝。
- [x] 更新 Web 配置白名单、catalog 描述、任务输入 fingerprint、缓存 identity、持仓投影和 metadata。
- [x] 页面展示目标与实际仓位、现金、绝对偏离和结构化拒单原因；动态模式不显示槽位汇总/筛选控制。
- [x] 在当前 Web 目录级源码合同下接入；local strategy source 独立实现，缓存只绑定目录内源码和动态执行合同。
- [x] 用 backend fixture、cache payload/metadata、catalog/loader 和前端详情 fixture 验证配置到展示链。

退出条件：checked-in reference 可以配置、回测并查看动态组合，已有策略库和任务缓存行为保持基线。通用 Web
策略创建/编辑器不在本工作包范围；新增策略仍须显式提供同一受限合同。

### W10：功能与本地质量收口

- [ ] 完成第 8 节全部正确性场景和五引擎受影响回归；运行最终作者门禁与规划器的自动检查。
- [x] 更新 inventory、依赖边界、coverage/type 清单、文档索引、handbook、API 和 validation 合同。
- [ ] required CI、类型、覆盖率、前端及适用完整质量门禁通过；资源缺口如实登记。
- [ ] 检查没有新增重复账本、隐式目标解释、额外在线 LLM 调用和旧路径导入负担。

退出条件：功能正确性及应执行质量检查全部有证据；正式性能若待资源，状态保持 `CODE_COMPLETE /
PERFORMANCE_DEFERRED`，不能写 `RELEASE_READY`。

### W11：正式资源证据与最终关闭

- [ ] 在资源满足的环境按冻结协议补齐旧引擎 Web27 exact、逐 owner wall/RSS 非回退和历史回退解释。
- [ ] 对新模式运行声明工作负载的真实容量测试，报告目标计算、执行与结果写出成本。
- [ ] 绑定最终代码与输入身份生成 required/additional/full release 证据；历史报告不得替代当前版本。
- [ ] 完整更新验证记录、剩余限制和产品边界，所有必需项通过后标记 `DONE`。

退出条件：功能、质量、旧行为和正式性能证据齐全；`INCONCLUSIVE` 不算通过。

## 8. 验证矩阵与执行命令

### 8.1 必须覆盖的行为

| 验证面 | 最小行为集 | 证据方式 |
| --- | --- | --- |
| 作者/配置 | 无槽位策略、custom/内置互斥、六命令、非法 mode、参数冲突 | 合同测试和正式入口小型回测 |
| 现金/目标 | 30% 敞口保留 70% 现金、全零/空组合、不调仓与异常区分 | 确定数值断言及现金账本 |
| 因果性 | 修改未来 OHLCV/特征不改历史目标与 fills；追加未来样本不改前缀 | prefix、输入不变量、分阶段价格测试 |
| 动态持仓 | 持股数超过旧槽位数仍有效；加仓、减仓、清仓、价格漂移 | 独立手算场景，实际数量与权益核对 |
| 交易约束 | T+1、各板块手数、ST/PIT 资格、停牌、涨跌停、无量、参与率 | 共享执行合同及组合级回归 |
| 可负担性 | 卖出受阻、最低佣金、部分买入、现金缓冲只生效一次 | 逐笔费用/现金与正向缺口缩量核对 |
| 生命周期 | 剩余订单重试、新目标覆盖、None、重复调度、窗口末 | 事件顺序与不重复 fill |
| 风险/估值 | 风险减仓不被旧目标补回、受阻持仓继续估值、缺报价标记 | 实际账户与风险事件成对核对 |
| 评估/发布 | 加减仓成本、assess 已实现统计、目标/实际分离、cache identity | 账本投影、artifact reader/writer、Web 链 |
| 旧行为 | 五种引擎、受影响策略、同配置 financial exact | 冻结输入基线/候选对比 |
| 资源 | 小输入内存、逐日无完整历史复制、真实 wall/RSS | 本地诊断与独立正式 paired 报告 |

手算参考应独立于生产分配 helper；不能用同一实现生成 expected 再断言相等。
测试不得通过放宽金融 digest、删除旧用例或只验证有输出使结果变绿。

### 8.2 当前可用命令

每个工作包先输出实际变更面的计划，再执行相关 G0/G1；未知路径补分类，不当作免验：

```powershell
python tools/verify_changed.py
python tools/verify_changed.py --paths strategies/portfolio.py backtest/engines/registry.py
```

已存在的起始回归组可复用；实施时在对应组加入新行为测试，不能认为这些旧测试已覆盖新功能：

```powershell
python -m pytest tests/strategies/test_target_weight_contract.py tests/backtest/test_engine_registry.py tests/portfolio/test_fixed_rebalance_runner.py tests/portfolio/test_static_allocation.py tests/portfolio/test_static_allocation_execution_edges.py tests/backtest/test_execution_state_machine.py -q
python tools/llm_authoring_gate.py
python tests/test_offline_smoke.py
python tools/perf_smoke.py --quick
python tools/hotpath_smoke.py --quick
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

作者公共面变化必须运行完整 `llm_authoring_gate`；不能以单个示例回测替代。quick 在 W05 及后续
真实集成点运行，新变化或失败才重复。完整 required CI 和发布门禁不降级；本轮既有 L00–L21
临时节奏只按其授权范围使用，不自动变成本功能永久延后检查的规则。

正式窗口资源可用时执行 W00 核对后的 Web27 冻结协议；当前记录中的命令形态如下，路径和身份必须
先验证，不能无条件重用旧报告：

```powershell
python tools/rewrite_acceptance.py --web-protocol output/tools/resident_luna_20260909_l00_001/web27_protocol.json --baseline-root output/tools/resident_runtime_r0_20260909/baseline_source --candidate-root . --cases cold warm --paired-runs 3 --json-out output/tools/dynamic_target_weight/formal_001/web27_g2.json
python tools/full_quality_gate.py --profile full --gate-set all --include-web-build --include-topn-slice
```

上述正式命令在资源与冻结输入满足时执行，不因缺内存反复启动。基础组件的局部回归与 quick
不能代替完整动态链或正式性能接受证据。

## 9. 状态、交接与停止条件

| 工作包 | 代码状态 | 验证状态 | 证据 |
| --- | --- | --- | --- |
| W00 | `PARTIAL` | 起始 62 项小型回归通过，规划器无未知路径 | HEAD `57068d22`；既有 Web27 protocol/baseline 仍存在，完整新基线冻结待续 |
| W01 | `IMPLEMENTED` | 目标/现金/限制/上下文单测 | `tests/portfolio/test_dynamic_target_weights.py`；实际执行入口使用同一合同 |
| W02 | `IMPLEMENTED` | 无槽位 provider、互斥、JSON 身份、特征 prefix causality | `tests/portfolio/test_dynamic_target_weight_plan.py`；descriptor-owned dynamic plan 进入动态 mode runner |
| W03 | `IMPLEMENTED` | 旧 broker/fixed 路径及新结算/预算单测 | `tests/portfolio/test_broker_dynamic_settlement.py`；共享 broker 支持动态 T+1 和买入预算 |
| W04–W05 | `CLI CURVE + ASSESS IMPLEMENTED` | 动态 runner、preflight、离线 CLI 集成 | `tests/portfolio/test_dynamic_target_runner.py`、`tests/portfolio/test_dynamic_target_preflight.py`、`tests/portfolio/test_dynamic_target_cli.py`；标准 CLI 支持 curve/assess，Web reference 仍仅 curve |
| W06 | `IMPLEMENTED / AUTHORING TOOLS` | 等权/评分/逆波动率、零评分、截断留现金、scaffold 与静态检查 | 同一 helper 被 custom 作者与内置 provider 使用；无假 signal/slot 元数据 |
| W07 | `IMPLEMENTED / NAV_DD_LIVE_LEDGER` | 原有 T+1、资格、限价及重试覆盖，加实际账户 NAV/DD、逐日观察、冲突买单撤销和新目标恢复 | `tests/portfolio/test_dynamic_target_risk.py`、标准 CLI curve/assess；未适配的 provider、timing、position_policy 继续拒绝 |
| W08 | `IMPLEMENTED / LEDGER ASSESS + CURVE ARTIFACTS` | 实际 fills、费用现金流、终端持仓标记、targets/intents/positions/program generation 与缓存身份 | `tests/portfolio/test_dynamic_target_runner.py`、`tests/portfolio/test_dynamic_target_cli.py`；Web projection 仍仅 curve，正式容量/性能证据属于 W11 |
| W09 | `REFERENCE WEB IMPLEMENTED` | `tests/web/test_dynamic_target_weight_web.py`、frontend detail fixture、catalog/loader/cache 合同 | 仅 checked-in reference；非通用动态策略编辑器 |
| W10 | `PARTIAL / LOCAL GATES` | 定向回归、作者门禁、offline、inventory 与前端 typecheck | required CI/full quality/coverage/release 仍按正式流程 |
| W11 | `SCOPE_CHANGED / RELEASE_EVIDENCE_SEPARATE` | 历史冻结 Web29 最终累计收益率 29/29 PASS | 2026-10-27 用户停止本轮性能验收；完整金融、容量及性能不据此记为通过，正式发布仍需其适用证据 |

### 2026-09-16 CLI Curve/Assess 实施记录

- 新增 `ResolvedPortfolioPolicy`、严格绝对权重校验和确定分配函数；总敞口不隐式归一化，现金限制
  取交集，`max_positions=0` 不读取槽位。上下文区分实际权重/上次目标并隔离嵌套数据。
- descriptor 编译动态 provider，shared plan 的动态嵌套配置只读且可 JSON 序列化；保留普通
  panel/single/fixed 合同。`run_target_weight_features()` 只执行已有 feature/market stage。
- broker 的 `enforce_t1=True` 由同一真实 fill 更新当日未结算买入数量；默认 False 保持旧调用语义。
  `buy(cash_budget=...)` 只限制实际可用资金，不改写账户现金。动态 runner 已以官方交易日驱动日期轴。
- 所有新路径已被 `verify_changed` 分类；新增目标/编译测试进入完整作者门禁，原有 canonical
  命令、rule/factor/panel、因子及 offline 覆盖保留。
- 起始回归为 62 passed；扩大后的目标合同/编译/结算/旧引擎/并行链回归为 171 passed。
  本次证据目录为 `output/tools/dynamic_target_weight/foundation_20260915_001/`，最终检查结果在交接时补记。
- 旧正式报告仍为 `output/tools/resident_luna_20260911_web27_004/web27_g2.json`：51 个 case
  deferred，已完成样本有真实性能回退，不能称为正式通过；本次没有重跑或覆盖该报告。
- `target_weight` 已注册为第六个内置 engine，并通过标准 session/CLI 进入 `curve/assess`。动态 runner 使用
  官方交易日、收盘实际账户 context、下一开盘数量冻结和跨日意图重试；输出目标、意图、成交、持仓、
  逐日账户与 program identity artifacts，并由 generation catalog 登记。`assess` 从实际 fills、费用现金流和
  终端实际持仓标记构建交易段摘要，不以目标或合成成本价伪造平仓。
- 当前 preflight 只允许 `after_close -> next_open`、T+1、`mark_to_market` 窗口末估值且无风险覆盖。
  严格开盘成交只使用开盘阶段可用性，不读取 D+1 日终量；`enable_volume_limit=1` 在 preflight、preset
  和 direct runner 均拒绝。`single`、风险覆盖、`position_policy`、auxiliary/reference、择时/板块/membership、
  signal grouping 和 position-size 覆盖仍未适配，必须明确拒绝而非降级。
- Web reference 通过同一 session route 执行并发布版本化 `dynamic_portfolio`：目标、实际持仓、现金、偏离和
  订单受阻原因彼此分离；缓存 identity 绑定动态执行约束与目录内源码。页面不再将其显示为
  TopN 槽位策略。
- 下一批完成 W00 剩余输入身份/基线冻结，并扩展风险等独立工作包；在每项有完整金融合同与验证前不扩大
  动态 runtime 支持面或将 Web reference 扩展到 assess。

实施后逐项拆开此表，记录实际改动、命令/结果、证据路径、已知问题和下一工作包。每个报告绑定真实
源码和输入；不要求策略研究每轮创建新的治理项目。

代码实现和正式资源验证使用独立状态字段。仅资源不足时保留具体待验项并继续可独立完成的工作；
发现因果性、schema、现金/持仓不变量或旧行为漂移时，先修复受影响实现，不能以资源原因跳过。
收敛的停止标准是职责明确、无重复账本、合同可验证、入口完整和必需证据齐全；不追加无关重构。

正式实施后的最终交付必须包含：策略公式示例、可复现运行配置/命令、完整目标/订单/实际账户产物、
旧行为回归、资源状态，以及当前真实支持和拒绝的能力组合。

### 2026-09-16 W07 边界与清单同步记录

- `tests/portfolio/test_dynamic_target_orders.py` 追加执行日 PIT 新买资格变化、资格恢复后的剩余买单重试、
  非新买资格持仓仍可清仓、跌停卖出受阻后的重试，以及受阻卖出恢复后按真实现金只补未成交数量。
  资格只限制加仓，不绕过已有持仓的减仓/清仓权利；严格开盘路径继续拒绝日终成交量参与率。
- `config/module_inventory.json` 与迁移清单同步为 77 个 direct strategy owner（75 panel、1 single、
  1 fixed-rebalance）。两个动态目标仓位程序在迁移统计中显式计数，并跳过旧 signal panel
  pipeline，改由动态 target-weight 专项账本回归覆盖；这不是把其解释为 TopN/slot 策略。
- 本地证据目录为 `output/tools/dynamic_target_weight/w07_20260916_001/`：动态目标仓位定向回归
  173 passed；文档、inventory 与 Web reference 合同 26 passed；策略清单/漂移合同 87 passed；
  完整 panel migration runtime 为 75 passed、4 skipped（single、fixed-rebalance 和两个动态程序）；
  `llm_authoring_gate_final.json` 的 authoring contracts 与 offline backtest 均为成功；
  module inventory 审计为 `python=1064, tools=123, strategies=77, tests=352`。Ruff 与
  `git diff --check` 无新增格式错误；quick perf/hotpath 仅证明测量链可用，未构成正式性能验收。
- W07 仍是 `PARTIAL / RISK PENDING`：NAV/DD risk overlay、`position_policy`、高级 provider/
  timing/membership、日终成交量参与率和 Web assess 没有因为上述回归而放开。W10/W11 的 required
  CI、完整质量/覆盖率、正式容量与 Web27 paired wall/RSS 证据仍需独立关闭。

### 2026-09-17 W08 独立 Web reference 与动态估值收敛记录

- Web `target_weight_reference` 由目录内完整源码实现，移除根 `strategy_library` 导入、
  `canonical_source` 配置、缓存双源码 identity 和健康检查豁免；它与 CLI reference 保持独立 owner。
- 动态账户估值只查询实际持仓的 phase quote，首次买入复用调仓前 mark，后续买入才重算实际账户；
  持仓、现金、T+1、费用和风险限制的账本合同不变。
- owner 清单更新为 78 个直接源码（76 panel、1 single、1 fixed-rebalance），其中 Web 28 个
  （27 signal、1 dynamic target-weight）。独立实现不以源码相似度作为金融等价证明。
