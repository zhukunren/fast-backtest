# Engine V2 AI Rule DSL Design

**文档状态**: active design note
**日期**: 2026-05-20
**范围**: V2 rule profile / AI generated portfolio and trading rules

## 目标

V2 的规则模板要达到和 `strategies/templates/template.py` 类似的使用方式：AI 只读取模板本身，就能知道可生成哪些组合规则、交易规则、字段含义、允许值、约束和当前是否可执行。

目标不是让 AI 直接生成任意 Python 交易引擎代码，而是让 AI 生成受约束的 rule profile DSL。V2 再通过 `compile_rule_profile()` 把 DSL 编译成 runtime policy。

## 当前事实

当前已可执行的 long-only 组合规则包含 TopN、逐笔建仓、网格、金字塔加仓、目标权重再平衡和回撤风控减仓：

```text
portfolio.policy = topn_equal_weight
portfolio.sizing_method = equal_weight
portfolio.cash_allocation = buying_power_equal_weight
topn_equal_weight sizing = portfolio_equity / max_positions, capped by live buying power
portfolio.entry_capacity_mode = fixed_slots
portfolio.replacement_policy = exit_releases_slot
```

以及：

```text
portfolio.policy = sequential_entry
portfolio.entry_mode = sequential_entry
portfolio.sizing_method = equal_weight
portfolio.cash_allocation = buying_power_equal_weight
topn_equal_weight sizing = portfolio_equity / max_positions, capped by live buying power
portfolio.add_position_mode = disabled
portfolio.rebalance_mode = disabled
```

`topn_equal_weight` 支持 TopN 等权建仓、最大持仓数、卖出释放槽位、逐笔订单执行和逐笔拒单诊断；它按固定 `max_positions` 槽位分母分配 buying power，例如 `max_positions=4` 时每个新入场候选约 25% 仓位，不按当天实际入选数量放大单票仓位。`score_weighted_topn` 在同一固定槽位预算内按信号分数分配入场预算。`sequential_entry` 支持按信号排序逐笔建仓，每笔使用当下剩余 buying power 重新 sizing。`grid_rebalance`、`pyramid_add`、`rebalance_to_target` 与 `risk_overlay_reduce` 已进入 production compiler，用于表达状态型加仓、目标权重调整和组合回撤减仓。持仓天数、止盈、止损退出已通过 managed exit overlay 进入 production。

## 当前实施入口

AI 规则生成器应优先读取 machine-readable authoring contract：

```python
from engine_v2.rules import build_ai_rule_authoring_contract

contract = build_ai_rule_authoring_contract()
```

CLI 可直接输出同一份 JSON 契约：

```powershell
python -m engine_v2.rules.cli show-authoring-contract
```

该契约是模板的机器可读版本，包含字段说明、允许值、当前可编译状态、draft-only 规则族和示例 rule profile。`src/engine_v2/rules/templates.py` 保留人工阅读注释，`src/engine_v2/rules/schema.py` 和 `src/engine_v2/rules/validators.py` 负责把契约落成可校验边界。

## 设计原则

1. AI 只生成 DSL，不直接修改核心引擎。
2. DSL 必须自描述：每个字段都需要说明、允许值、默认值、约束、编译状态。
3. 编译器只接受已注册、已校验的规则族。
4. 未实现规则可以出现在 AI 模板契约中，但必须标记为 `planned`，不能伪装成 production-ready。
5. 运行时结果必须能回溯到规则字段，例如订单和拒单 metadata 应输出命中的 sizing / capacity / execution 规则。

## DSL 分层

规则模板分为三层：

1. `market`
   市场身份、交易日历、复权和输入字段要求。它不是建仓模式本身。

2. `portfolio`
   组合规则，负责选择、建仓、加仓、减仓、持仓容量、资金分配和换仓。

3. `execution`
   订单执行规则，负责成交时点、订单类型、滑点、手续费、成交量限制、涨跌停、停牌、盘口深度和拒单。

## 组合规则族

第一阶段需要覆盖这些 rule family：

| family | 状态 | 用途 |
|---|---|---|
| `topn_equal_weight` | implemented | 当前默认，TopN 等权建仓 |
| `score_weighted_topn` | implemented | TopN 入场后按信号分数分配 active slot budget |
| `sequential_entry` | implemented | 按信号顺序逐笔建仓，逐笔消耗现金 |
| `signal_passthrough` | partial | 信号直接指定订单数量，主要用于测试和高级策略 |
| `pyramid_add` | implemented | 盈利持仓触发金字塔加仓 |
| `rebalance_to_target` | implemented | 信号触发再平衡到目标权重 |
| `risk_overlay_reduce` | implemented | 组合回撤风控触发减仓 |

## 建议的 AI 生成字段

```python
portfolio = {
    "policy": "topn_equal_weight",
    "entry_mode": "batch_topn",
    "top_n": 4,
    "max_positions": 4,
    "sizing_method": "equal_weight",
    "cash_allocation": "buying_power_equal_weight",
    "allow_position_expansion": False,
    "entry_capacity_mode": "fixed_slots",
    "replacement_policy": "exit_releases_slot",
    "add_position_mode": "disabled",
    "max_add_count": 0,
    "add_sizing_mode": "same_as_entry",
    "reduce_mode": "signal_exit",
    "rebalance_mode": "disabled",
    "managed_exit_mode": "disabled",
    "hold_n_days": 0,
    "take_profit_pct": 0.0,
    "stop_loss_pct": 0.0,
}
```

当前代码已把 `entry_mode`、`add_position_mode`、`max_add_count`、`add_sizing_mode`、`reduce_mode`、`rebalance_mode` 纳入 schema，用于表达 AI 生成的组合规则意图。production compiler 接受当前已实现组合：

```text
policy = topn_equal_weight | score_weighted_topn | sequential_entry | grid_rebalance | pyramid_add | rebalance_to_target | risk_overlay_reduce
entry_mode = batch_topn | sequential_entry | grid_rebalance | pyramid_add | rebalance_to_target
add_position_mode = disabled | grid | pyramid
add_sizing_mode = same_as_entry | fixed_pct
reduce_mode = signal_exit | grid | partial_reduce | risk_overlay
rebalance_mode = disabled | grid | signal_triggered
managed_exit_mode = disabled | hold_n_days | take_profit_stop_loss | hold_n_days_or_take_profit_stop_loss
```

draft-only 规则族可以进入 draft 规则表达，但不能进入 production runtime。

## 已实现字段

当前已进入 schema 且可由 compiler 使用的组合字段：

- `policy`
- `top_n`
- `max_positions`
- `sizing_method`
- `cash_allocation`
- `allow_position_expansion`
- `entry_capacity_mode`
- `replacement_policy`

当前已进入 schema 且可由 compiler 使用的交易字段：

- `execution.timing`
- `execution.buy_timing`
- `execution.sell_timing`
- `execution.lot_size`
- `execution.slippage_bps`
- `execution.volume_limit_enabled`
- `execution.max_volume_fraction`
- `execution.open_col`
- `execution.buy_price_col`
- `execution.sell_price_col`
- `execution.buy_volume_col`
- `execution.sell_volume_col`
- `fees_taxes.commission_rate`
- `fees_taxes.min_commission`
- `fees_taxes.stamp_duty_rate`
- `settlement.sell_cash_settlement_lag`
- `margin.*`
- `short_borrow.*` for long-short runtime

## 实施顺序

1. 增加 machine-readable AI rule authoring contract。
2. 扩展 `portfolio` schema，增加 entry/add/reduce/rebalance 字段。
3. 扩展 validators，禁止 draft-only family 被 production 编译误用。
4. 扩展 compiler，显式编译当前 production 组合并拒绝 draft-only 组合。
5. 增加 `pyramid_add` policy family。
6. 增加 `rebalance_to_target` policy family。
7. 增加 `risk_overlay_reduce` policy family。
8. 把 AI 规则生成入口改为读取 machine-readable contract，而不是硬编码字段。

## 验收

- AI 读取模板契约后能生成合法 rule profile。
- 非法字段和非法组合被 schema/semantic validation 拒绝。
- implemented family 可以被 `compile_rule_profile()` 编译。
- draft-only family 只能生成 draft，不允许进入 production runtime。
- 每个订单、成交和拒单能在 diagnostics 中回溯到关键规则字段。
