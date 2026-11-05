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
  NAV/drawdown 风控、`position_policy`、auxiliary/reference provider、index/board timing 与 membership
  filters、signal grouping 和 `position_size_method` 覆盖均明确拒绝，两个 run mode 都不放宽这些限制。
  Web catalog 的 `target_weight_reference` 是受控 local adapter，只按 curve 合同运行并将目标与实际
  账户分开展示；它不公开 assess。

进度及验证证据见[动态目标仓位重构计划](../../../docs/architecture/DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md)。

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
