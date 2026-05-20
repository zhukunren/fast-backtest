# Engine V2 Fixed Slot Sizing Implementation

**文档状态**: completed implementation note  
**日期**: 2026-05-20  
**范围**: `engine_v2.portfolio` / `engine_v2.execution` / `engine_v2.rules` / root real-data semantic gap

## 背景

真实三窗口复测中，V2 `topn_equal_weight` 与 V1 TopN 信号已经对齐，但 V2 出现 `portfolio_sizing_gap`：

| 窗口 | V2 portfolio sizing skip | 典型缺失 |
| --- | ---: | --- |
| 2025-03 | 1 | `2025-03-13 688386.SH` |
| 2025-04 | 1 | `2025-04-29 300765.SZ` |
| 2025-05 | 4 | `2025-05-13 300923.SZ/301008.SZ/301066.SZ`, `2025-05-23 301070.SZ` |

逐笔建仓复测没有消除这些 skip，说明问题不是同日多笔 entry 的预算分摊顺序。

## 根因

V2 原来的 `TopNEqualWeightPortfolioPolicy` 使用：

```text
target_weight = 1 / selected_count_for_that_day
```

当某个交易日只有 1 个入场候选时，V2 会把这只票按 100% buying power 建仓。真实策略元数据是：

```text
portfolio_num_j = 2
portfolio_num_i = 2
top_n = 4
max_positions = 4
```

V1 legacy 组合语义更接近固定 4 个槽位，每个槽位约 25% 资金。V2 一票满仓后，后续 V1 已成立的交易段在 V2 中被 portfolio 阶段 `insufficient_cash` 拒单。

## 实现

本轮只修复 `topn_equal_weight + batch_topn` 的默认 sizing 语义：

```text
target_weight = 1 / sizing_denominator
sizing_denominator = portfolio.max_positions
```

补充修正：固定槽位的预算基准必须是组合权益，而不是剩余 buying power：

```text
target_budget = portfolio_equity / portfolio.max_positions
budget = min(target_budget, live_buying_power_remaining)
```

原因是 V1 legacy slot 是独立槽位净值合成。若 V2 在已有持仓时用剩余 buying power 再乘 `1/max_positions`，会把后续新槽位压低到约 `remaining_cash / max_positions`，例如已有 1 个 25% 槽位时，后续每笔只得到约 18.75% 资金，而不是固定槽位应有的约 25%。

改动点：

- `EqualWeightSizingPolicy` 新增可选 `denominator`。
- `TopNEqualWeightPortfolioPolicy` 新增可选 `sizing_denominator`。
- `PortfolioContext` 新增 `equity`，interleaved runner 从最新 ledger snapshot 注入。
- `topn_equal_weight` 固定槽位 sizing 使用 `context.equity` 作为目标预算基准，并继续用 live buying power 做现金/结算/保证金上限。
- `compile_rule_profile()` 对 `topn_equal_weight` 传入 `sizing_denominator=max_positions`。
- `sequential_entry` 保持逐笔语义，不使用固定槽位分母。

## 复测结果

复测输出目录：

```text
.tmp_v2_fixed_slot_sizing_compare/
.tmp_v2_equity_slot_sizing_compare/
```

三窗口 `topn_equal_weight` 结果：

| 窗口 | V1 TopN | V2 entry intents | V2 buy orders | portfolio sizing skip | primary |
| --- | ---: | ---: | ---: | ---: | --- |
| 2025-03 | 5 | 5 | 5 | 0 | `ledger_or_net_value_gap` |
| 2025-04 | 3 | 3 | 3 | 0 | `ledger_or_net_value_gap` |
| 2025-05 | 6 | 6 | 6 | 0 | `ledger_or_net_value_gap` |

这证明本轮已把“V2 少建仓”收敛掉。剩余 gap 已下沉为净值/账本口径差异，后续应继续核对成本、卖出日、结算和 V1 slot net-value merge 语义。

## 后续归因

权益基准槽位补丁在真实 baseline 三窗口的结果：

| 窗口 | V1 final | V2 fixed cash-slot final | V2 equity-slot final | 结论 |
| --- | ---: | ---: | ---: | --- |
| 2025-03 | 1.068072 | 1.075252 | 1.075158 | 基本不变 |
| 2025-04 | 1.016840 | 1.011438 | 1.015354 | 明显收敛 |
| 2025-05 | 1.032038 | 1.035625 | 1.043335 | 偏差扩大 |

这说明固定槽位预算基准确实是一个问题，但不是剩余性能差异的唯一主因。

当时发现的更大剩余差异来自执行时点和槽位身份：

- 当前根配置是 `buy_timing=next_open`、`sell_timing=signal_close`、`shift_t1_sell=true`。
- V1 legacy 的交易段显示卖出按 signal close 语义，例如 `301008.SZ` 在 2025-03-04 买入、2025-03-05 卖出。
- 修复前 V2 production 的 `RunSpec.execution_timing=NEXT_OPEN` 只有单一时点，卖出也会推到下一交易日开盘，例如同一笔在 V2 fill 中为 2025-03-06 卖出。
- V1 净值合成是多个独立 slot 的净值平均，且 `slot_assignment_mode=round_robin`；V2 仍是全局账户账本，缺少可复现的 slot identity / slot equity。

因此后续顺序应先实现 V2 side-specific execution timing（buy next_open + sell signal_close），再实现 V1-compatible fixed-slot ledger / slot assignment。

## 2026-05-21 补充：side-specific execution timing

V2 production 现已支持买卖侧执行时点拆分：

- `execution.buy_timing=next_open`
- `execution.sell_timing=signal_close | next_open`
- `cn_a_share_cash_v1` 默认模板显式写出 `buy_timing=next_open`、`sell_timing=signal_close`

撮合层对 `sell_timing=signal_close` 的卖单使用信号日 bar，并按 `close` 列作为默认成交参考；组合 sizing 层同步使用同一卖出时点估算回款，并在买入侧继续按 next open 估算成本。类默认值仍保留 `next_open/next_open`，以维持旧 shadow / unit case 的兼容性；通过规则模板编译进入 production runtime 时才采用 A 股默认 side-specific timing。

完成该补丁后，剩余真实 parity 差异的优先方向转为 V1-compatible fixed-slot identity / `slot_assignment_mode=round_robin` / slot equity ledger，而不是继续调整单账户 TopN 权重。

## 验证

```powershell
python -B -m py_compile src\engine_v2\portfolio\sizers.py src\engine_v2\portfolio\order_builder.py src\engine_v2\rules\compiler.py
python -B -m pytest tests/test_portfolio_policy.py tests/test_rule_profile_compiler.py -q
python -B -m pytest tests/test_execution_policy.py tests/test_portfolio_policy.py tests/test_rule_profile_templates.py tests/test_rule_profile_compiler.py tests/test_rule_profile_ai_contract.py -q
python -B D:\tmp\run_v2_sequential_compare.py --output-dir D:\项目\急速回测_重构版\projects\engine_v2\.tmp_v2_fixed_slot_sizing_compare --json-out D:\项目\急速回测_重构版\projects\engine_v2\.tmp_v2_fixed_slot_sizing_compare\comparison.json --max-records 10
```
