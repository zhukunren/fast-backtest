# 策略作者合同

Status: canonical authoring contract

本页继续拥有通用金融和输入输出不变量。用户明确指定使用批量策略生产回测子系统（Strategy Lab）时，
仓库内 [Strategy Lab 批量作者合同](../../projects/strategy_lab/AUTHORING.md)
补充其 BatchSignalStrategy 接口与同源码 owner 的显式特征参数复用，以及
CompositionSignalStrategy 在同一冻结公式库内的类型化结构生成和纯节点复用；
普通独立策略模块的接口、来源隔离和缓存约束保持本页定义。

本文是策略作者的唯一接口与行为合同。工作流见 [README](README.md)，完整能力索引见
[CAPABILITIES](CAPABILITIES.md)。参数详情和实际模式可用性以同一运行时的 `contract` 查询为准。

## 编码范围

生产对象是确定性日线规则策略：因果指标、描述性统计、评分、比较、排序和买卖条件。
公式、辅助函数、类、指标与条件数量不设人为上限；模板提供接口，不限定投资方法或代码结构。
波动率、相关性、β、历史趋势斜率及同日描述性 OLS/WLS 可以用于规则；不训练或运行标签拟合的
收益/胜率预测器、分类器、树、神经网络或在线拟合模型。预训练、嵌入学习后的权重也不改变该边界。

策略接口只从 `strategies.api` 导入。每个策略的指标、公式和辅助函数自包含在自己的模块中，
不导入其他策略或公共策略公式包。当前可定向阅读框架源码，但内部实现模块不是稳定作者 API。

## 执行模式与入口

模块导出零参数 `Strategy(BaseStrategy)`，只实现所选模式需要的入口：

- 普通信号 `panel`：`compute_features(PanelView) -> FeatureBatch` 与
  `compute_signals(PanelView) -> SignalBatch`，用于 `curve` / `assess`。
- 动态目标仍是 `panel`：`portfolio_construction.mode="target_weight"`，提供 `compute_features`；
  内置分配读取特征，`allocation_method="custom"` 额外提供 `build_target_weights(context)`。
  不提供 signal hook、`sort_spec` 或 TopN 槽位元数据。只走 `target_weight` 引擎的 `curve` / `assess`。
- `single`：仅提供 `build_single_signals(frame)`，接收单股规范化行情并通过公开 helper 生成信号帧。
- `fixed_rebalance`：只读取声明式权重配置，不调用策略的动态目标权重或信号 hook。

模式之间不做隐式回退。普通模板的完整 panel DataFrame 公式由 `compute_feature_batch` /
`compute_signal_batch` 各调用一次；也可直接实现数组 hooks。两种组织方式进入同一运行合同。
普通 hooks 自动编译，无需手写 `FEATURE_GRAPH`；显式图见 [运行计划与 native](reference/runtime.md)。
动态模式完整字段和限制见 [目标权重](reference/target_weight.md)。

## 元数据

`STRATEGY_META` 可以定义在模块或 `Strategy` 类内；可引用先定义的纯字面量常量、使用字典展开。
静态解析不执行函数或任意表达式。加载器继续验证最终实际合同。

| 字段 | 类型与含义 |
| --- | --- |
| `strategy_contract_version` | 字符串 `"2.0"` |
| `execution_mode` | `panel` / `single` / `fixed_rebalance` |
| `feature_scope` | panel 显式声明 `stock` 或 `cross_section` |
| `name` | 策略名称字符串 |
| `required_fields` | 全部真实输入依赖的列名数组 |
| `price_columns` | 基础字段外要加载的源列；额外依赖须同时出现在 `required_fields` |
| `sort_spec` | 普通信号策略的同日优先级列，如 `['-score']` 表示降序 |
| `portfolio_num_j/i` | 固定槽位维度，TopN 为二者乘积；不另写冲突的 `top_n` |
| `risk_control` | 可选引擎风控对象，见 [择时与风控](reference/timing_risk.md) |
| `cross_section_specs` | 可选横截面操作数组，见 [横截面](reference/cross_section.md) |
| `strategy_parameter_specs/runtime_parameters` | 类型化参数及覆盖，见 [参数](reference/parameters.md) |
| `portfolio_construction` | 动态目标配置对象，与普通 TopN 槽位互斥 |

`STRATEGY_SEMANTICS`、`STRATEGY_DESCRIPTION`、`STRATEGY_LIMITS` 若声明都必须是对象。
`hypothesis` 可写说明字符串；`universe_assumption` 必须是对象，例如 `{"source": "runtime"}`，
其中 `filters` 若提供也必须为对象。`expected_market_regimes` 是字符串数组。
`validation` 是可选对象，`train_period/test_period` 若提供须为各含两个日期的数组。
普通迭代不要求补齐正式研究合同；自然语言说明放在假设或描述中的字符串值里。

## 输入、作用域和位置对齐

完整 panel 已按 `stock_code, trade_date` 稳定升序排列，股票/日期主键唯一。基础列为
`trade_date, stock_code, open, high, low, close, volume`；日期为无缺失 datetime，代码为非空字符串，
OHLCV 为规范化数值。额外字段的单位、缺失和可用时点见 [数据合同](reference/data.md)。

- 任何 rolling、shift、pct_change 前保持股票内日期顺序；DataFrame 路径使用股票分组或等价数组边界。
- `feature_scope="stock"` 的 feature 只读本股历史；框架随后仍可执行完整日期截面的声明式操作。
- feature 自己读取其他股票时使用 `cross_section`，同日使用完整有效截面，历史窗口保持前缀因果性。
- 每个输出数组是一维、与输入等长并按原位置对齐；不删除预热行，不改变键、行序、OHLCV 或框架列，
  不返回与输入共享的可写存储。可以返回空 `FeatureBatch`。
- DataFrame hook 的条件 Series 使用实际输入索引；不要假定 RangeIndex 起点，也不要重建索引掩盖错位。
- `panel.universe_eligible` 是可选一维 bool 掩码。None 表示没有附加资格过滤，使用已解析股票池的全部行；
  不能直接把 None 转成 bool 数组。按需显式传给 DataFrame 公式，不假定存在普通资格列。

```python
mask = panel.universe_eligible
eligible = np.ones(panel.row_count, dtype=bool) if mask is None else np.asarray(mask, dtype=bool)
```

统计样本可以筛选，结果必须回填全部原行。自定义公式可复用 `CrossSectionSampleSpec` 和
`cross_section_sample_mask`；内置能力不是公式白名单。

## 阶段与所有权

普通信号路径：行情 → 已提供的 PIT/reference 输入 → 自有特征 → `cross_section_specs`
→ raw 买卖意图与优先级 → 框架过滤、TopN、组合、broker、费用与净值。
动态路径：行情 → 特征与横截面 → 收盘实际账户上的绝对目标 → 下一官方交易日开盘执行。

feature 不读取稍后阶段才注入的列；声明式横截面输出不能被自有列覆盖。signal 消费已有特征，
组合条件和排序分数，不回调完整 feature builder。DataFrame signal hook 必须返回
`(buy_cond, sell_cond, frame)` 三元组；不从 DataFrame 的标准信号列推断意图。数组返回形状为：

```python
FeatureBatch(columns={"feature_name": aligned_values})
SignalBatch(buy_raw=aligned_bool_buy, sell_raw=aligned_bool_sell, columns={"score": aligned_score})
```

`buy_raw=True` 只表示候选资格，`sell_raw=True` 只表示退出意图；`sort_spec` 不代表仓位权重。
买入候选的排序值须为非 bool 的有限实数；不接受数字字符串、NaN、正负无穷。
框架自动追加股票代码作为并列键，不把 `stock_code` 写进 `sort_spec`。

panel 策略不直接写 `direction`、`buy_signal_raw`、`sell_signal_raw`、`buy_signal`、`sell_signal`、
`next_up_limit_ok`。条件应从逻辑表达式产生；不要把任意字符串强转 bool 或用索引重建绕过校验。
single 使用公开 `finalize_signals` 等 helper 完成其标准帧合同。

交易窗口、next-bar 可成交性、停牌/无量/涨跌停、T+1、冲突处理、现金、持仓、费用、风险状态及净值
属于框架。择时和板块成员过滤只阻止新买入；净值/回撤风控缩放新仓，均不等于卖出意图。
策略 hook 不启动 CLI、子进程、网络请求或写运行产物，不实现第二套撮合/账户状态机。
禁止负向 shift/pct_change、中心窗口、未来窗口或决策时点尚不可知的数据。

## 能力与证据边界

接口存在、当前引擎接通、数据实际提供是不同条件。未知或缺失输入不补成零，不通过更改固定条件绕过。
PIT/reference 的程序化 API 已有合同，标准 session 无通用 provider；`position_policy` 也不由现有
signal engines 执行。动态目标是明确接通的独立组合模式，其不支持的能力组合仍会拒绝。

`run_valid` 表达本轮有效性，`targets_met` 表达有效运行的目标判断；`ok/completed` 只说明执行完成。
失败、缺失值、实际成交和建议字段的解释统一见 [反馈](reference/feedback.md)。
跨策略不共享派生特征或计算结果；显式计划的来源/缓存身份及验证方法见
[运行计划](reference/runtime.md) 和 [验证边界](reference/validation.md)。
