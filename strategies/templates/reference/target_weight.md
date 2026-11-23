# 动态目标权重与组合模式

Status: canonical reference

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

## 动态仓位合同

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
  `position_policy`、auxiliary/reference provider、index/board timing 与 membership
  filters、signal grouping 和 `position_size_method` 覆盖均明确拒绝，两个 run mode 都不放宽这些限制。
  Web 策略库回测和详情采用 `curve`，分别展示目标与实际账户。当前目录中有哪些
  具体策略由 catalog 决定，不保证历史 reference 仍在活动策略库中。

进度及验证证据见[动态目标仓位重构计划](../../../docs/architecture/DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md)。

## 实际账户 NAV/DD 风控

标准会话的 `curve` 和 `assess` 均支持实际账户风控。在 `STRATEGY_META["risk_control"]` 中设置
`enable_nv=True` 启用净值上限，设置 `enable_dd=True` 启用回撤上限。两个开关默认关闭，可单独或同时启用。
框架从已加载策略解析风控配置。标准会话单独传入的风险配置必须与该声明一致。阈值和四档比例见
[风控参数](timing_risk.md#风控参数)。

引擎以每日收盘实际权益计算净值，以实际权益的历史峰值计算回撤。两项同时启用时取更严格的绝对总敞口上限，
同时遵守账户总敞口和现金预算。已经低于上限的策略目标保持原权重。

风控独立于策略调仓频率观察每个交易日：收盘形成风险减仓意图，下一官方交易日开盘经同一个
broker 结算，继续遵守 T+1、手数、费用、缺价和方向性涨跌停约束。未完成的风险卖单冻结数量并重试。
上限收紧时撤销待买意图。上限恢复后，只有新的策略目标才能发起买入。策略主动清仓等更严格目标
保留原含义。因手数、缺价或卖出受阻，实际持仓可以暂时高于上限，不伪造成交或修改账本。

`execution_feedback` 提供 `kind=account_risk` 的只读观察，目标表区分 `requested_weight` 与有效
`target_weight`，逐日账户提供风险状态、上限和实际 NAV。风险订单/成交单独投影，风险事件关联
真实订单 ID；`assess` 使用同一完整账户的实际成交与期末标记，不重放另一套账户。

## 选择入口

可用 `contract --portfolio-engine target_weight --run-mode curve --capability target_weight_decision --json`
按需核对字段和支持范围；`assess` 使用相同动态执行合同。可以直接实现正确的 feature/target hooks，
也可使用 `scaffold --profile panel --capability target_weight_decision`；模板和 scaffold 不限制公式。
参考源码是 [target_weight_reference.py](../../../strategy_library/generated/target_weight_reference.py)。

```powershell
python tools/codex_strategy.py scaffold --name <name> --profile panel --capability target_weight_decision --runtime v1 --portfolio-engine target_weight --run-mode curve
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time <yyyymmdd> --end-time <yyyymmdd> --target-weight-curve
```

`--target-weight-assess` 选择实际账本评估；两个 flag 互斥并拒绝冲突覆盖。固定用户给定的集中度、
总敞口与现金限制；不借更换引擎或成交时点绕过能力限制。
