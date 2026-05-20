# Engine V2 Rule Profile Validation

**文档状态**: active validation note
**日期**: 2026-05-20
**范围**: AI generated rule profile DSL / `engine_v2.rules`

## 校验分层

V2 规则模板当前没有使用 Pydantic model 承载，而是使用 `RuleProfileSpec` dataclass 加显式 validator。校验入口分三层：

1. `validate_rule_profile_schema()`
   校验字段是否属于 `RULE_PROFILE_SECTION_KEYS`、枚举值是否合法、数值类型和基础组合约束是否合法。

2. `validate_rule_profile_semantics()`
   校验跨字段语义，例如 `max_positions >= top_n`、`fixed_slots` 必须搭配 `exit_releases_slot`、long-only 不能启用 short borrow。

3. `compile_rule_profile()` / `enforce_runtime_surface_approval()`
   校验 production runtime 只接受已实现 rule family。planned rule family 可以作为 draft DSL 表达，但不能进入 production compiler。

## AI Rule DSL 字段

`portfolio` section 当前允许 AI 表达这些组合规则字段：

- `policy`
- `entry_mode`
- `top_n`
- `max_positions`
- `sizing_method`
- `cash_allocation`
- `allow_position_expansion`
- `entry_capacity_mode`
- `replacement_policy`
- `add_position_mode`
- `max_add_count`
- `add_sizing_mode`
- `reduce_mode`
- `rebalance_mode`

当前 production 可编译组合为：

```text
policy = topn_equal_weight | sequential_entry
entry_mode = batch_topn | sequential_entry
sizing_method = equal_weight
cash_allocation = buying_power_equal_weight
add_position_mode = disabled
max_add_count = 0
add_sizing_mode = same_as_entry
reduce_mode = signal_exit
rebalance_mode = disabled
```

`sequential_entry` 已进入 production compiler。`pyramid_add`、`rebalance_to_target`、`risk_overlay_reduce` 等 family 已进入 authoring contract，但状态仍是 `planned`。它们可用于 AI draft 表达，不可进入 production runtime。

`topn_equal_weight` 的 production sizing 语义为固定槽位等权：单笔入场目标预算使用 `portfolio_equity / max_positions`，不是 `buying_power / 当天实际入选数量`，同时仍受 live buying power 上限约束。`sequential_entry` 保持逐笔建仓语义，按剩余候选数量逐笔分配当前 buying power。

`execution` section 当前允许 AI 表达这些执行时点字段：

- `timing`: 全局兼容字段，production 通常保持 `next_open`
- `buy_timing`: 当前 production 只支持 `next_open`
- `sell_timing`: 当前 production 支持 `next_open` / `signal_close`

真实 V1 parity 需要的根配置语义为 `buy_timing=next_open`、`sell_timing=signal_close`、`shift_t1_sell=true`。V2 production 已能通过规则模板表达买卖侧 execution timing；`RunSpec.execution_timing=NEXT_OPEN` 仍保留为全局兼容字段和 interleaved runner 校验项。后续 parity 校验应继续覆盖卖出日 off-by-one，并把剩余差异重点放到 V1 `round_robin` fixed-slot identity / slot ledger。

为兼容旧的 `cn_a_share_cash_v1` 快照，新增的 AI DSL 字段在 validator/compiler 中有 production 默认值。新生成模板必须显式写出这些字段；旧快照缺省时按上述 production 可编译组合补默认。

## 机器可读契约

AI 生成器应读取：

```python
from engine_v2.rules import build_ai_rule_authoring_contract

contract = build_ai_rule_authoring_contract()
```

CLI 等价入口：

```powershell
python -m engine_v2.rules.cli show-authoring-contract
```
