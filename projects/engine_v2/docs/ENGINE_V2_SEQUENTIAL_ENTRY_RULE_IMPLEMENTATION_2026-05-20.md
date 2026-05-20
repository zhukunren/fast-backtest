# Engine V2 Sequential Entry Rule Implementation

**文档状态**: active implementation note
**日期**: 2026-05-20
**范围**: `engine_v2.portfolio` / `engine_v2.rules` / AI rule DSL

## 目标

把 `sequential_entry` 从 AI authoring contract 的 planned rule family 提升为 production 可编译规则。

第一版只解决逐笔建仓，不实现逐笔加仓、金字塔加仓、分批减仓或再平衡。加仓与再平衡仍保持 planned 状态。

## 行为定义

`sequential_entry` 的输入仍是同一组 `SignalIntent`：

- `IntentSide.EXIT_LONG` 先处理，用于释放持仓和估算卖出回款。
- `IntentSide.LONG` 按 `score desc, symbol asc` 排序。
- 每个交易日最多处理 `top_n` 个入场候选。
- 每个候选按顺序逐笔 sizing。
- 每笔 sizing 使用当前剩余 `buying_power`，而不是使用交易日开始时的固定预算。

当前 `sizing_method=equal_weight` 在 `sequential_entry` 下解释为：

```text
budget_for_current_order = current_buying_power / remaining_entry_candidates
```

如果前一笔订单因为 lot size、价格或现金不足被拒绝，后一笔会基于未被消耗的最新 buying power 重新计算预算。

## 与 batch TopN 的差异

`topn_equal_weight + batch_topn`：

- 先确定当日 TopN。
- 使用当日开始时的 buying power 作为预算基数。
- 每个候选拿到固定 `1 / selected_count` 目标权重。

`sequential_entry`：

- 先确定当日 TopN。
- 按候选顺序逐笔尝试。
- 每笔用执行前最新 cash state 重新计算预算。
- 订单 metadata 必须记录 `entry_mode=sequential_entry`、`sequential_budget_mode=remaining_candidates_equal_weight`、sizing 前后 cash state。

## Production 约束

production compiler 允许以下组合：

```text
policy = sequential_entry
entry_mode = sequential_entry
sizing_method = equal_weight
cash_allocation = buying_power_equal_weight
add_position_mode = disabled
max_add_count = 0
add_sizing_mode = same_as_entry
reduce_mode = signal_exit
rebalance_mode = disabled
```

以下规则仍不允许进入 production runtime：

- `add_position_mode = pyramid`
- `add_position_mode = allow_same_symbol`
- `rebalance_mode = periodic`
- `rebalance_mode = signal_triggered`
- `reduce_mode = partial_reduce`
- `reduce_mode = risk_overlay`

## 验收

- `SequentialEntryPortfolioPolicy` 能生成逐笔建仓订单。
- 现金不足时生成 portfolio-stage rejection，并带 sizing cash state。
- compiler 能把 `policy=sequential_entry` 编译成 production portfolio policy。
- AI authoring contract 标记 `sequential_entry` 为 implemented。
- planned 加仓/再平衡规则仍被 production compiler 拒绝。

