# Engine V2 Rule Profile Validation

**文档状态**: active validation note
**日期**: 2026-05-20；更新：2026-05-31
**范围**: AI generated rule profile DSL / `engine_v2.rules`

## 校验分层

V2 规则模板当前没有使用 Pydantic model 承载，而是使用 `RuleProfileSpec` dataclass 加显式 validator。校验入口分三层：

1. `validate_rule_profile_schema()`
   校验字段是否属于 `RULE_PROFILE_SECTION_KEYS`、枚举值是否合法、数值类型和基础组合约束是否合法。

2. `validate_rule_profile_semantics()`
   校验跨字段语义，例如 `max_positions >= top_n`、`fixed_slots` 必须搭配 `exit_releases_slot`、long-only 不能启用 short borrow。

3. `compile_rule_profile()` / `enforce_runtime_surface_approval()`
   校验 production runtime 只接受已实现 rule family。draft-only rule family 可以进入 schema authoring surface，但不能进入 production compiler。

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
- `grid_step_pct`
- `grid_add_pct`
- `grid_reduce_pct`
- `pyramid_step_pct`
- `pyramid_add_pct`
- `rebalance_tolerance_pct`
- `risk_drawdown_pct`
- `risk_reduce_pct`
- `managed_exit_mode`
- `hold_n_days`
- `take_profit_pct`
- `stop_loss_pct`
- `trailing_stop_pct`
- `cooldown_after_exit_days`

当前 production 可编译组合为：

```text
policy = topn_equal_weight | score_weighted_topn | sequential_entry | grid_rebalance | pyramid_add | rebalance_to_target | risk_overlay_reduce
entry_mode = batch_topn | sequential_entry | grid_rebalance | pyramid_add | rebalance_to_target
sizing_method = equal_weight
cash_allocation = buying_power_equal_weight
add_position_mode = disabled | grid | pyramid
max_add_count = 0 for disabled, positive for pyramid, non-negative for grid
add_sizing_mode = same_as_entry | fixed_pct
reduce_mode = signal_exit | grid | partial_reduce | risk_overlay
rebalance_mode = disabled | grid | signal_triggered
managed_exit_mode = disabled | hold_n_days | take_profit_stop_loss | hold_n_days_or_take_profit_stop_loss
trailing_stop_pct = non-negative number, 0 disables trailing stop
cooldown_after_exit_days = non-negative integer, 0 disables same-symbol cooldown
```

`score_weighted_topn`、`sequential_entry`、`grid_rebalance`、`pyramid_add`、`rebalance_to_target` 与 `risk_overlay_reduce` 已进入 production compiler。`signal_passthrough` 等 draft-only family 仍可进入 authoring contract，但不可进入 production runtime。

`topn_equal_weight` 的 production sizing 语义为固定槽位等权：单笔入场目标预算使用 `portfolio_equity / max_positions`，不是 `buying_power / 当天实际入选数量`，同时仍受 live buying power 上限约束。`score_weighted_topn` 仍先取 TopN，但按正 signal score 分配当前 active slot budget。`sequential_entry` 保持逐笔建仓语义，按剩余候选数量逐笔分配当前 buying power。`grid_rebalance` 第一版为 long-only 状态型规则：无持仓先建基础仓；已有持仓时，当前价低于 `cost_basis * (1 - grid_step_pct)` 加仓，高于 `cost_basis * (1 + grid_step_pct)` 减仓，未触发阈值则在 portfolio 阶段记录 `grid_no_trigger`。`pyramid_add` 只对已有盈利持仓加仓，当前 close 达到 `cost_basis * (1 + pyramid_step_pct)` 后按基础槽位预算的 `pyramid_add_pct` 加仓，并受 `max_add_count` 限制。`rebalance_to_target` 根据当日入选 TopN 生成等权目标，超过 `rebalance_tolerance_pct` 后发出增持或部分减持订单。`risk_overlay_reduce` 在 interleaved runner 注入的组合回撤达到 `risk_drawdown_pct` 后，对现有 long 持仓按 `risk_reduce_pct` 减仓，同时保留显式退出信号优先级。

`managed_exit_mode` 是组合规则外层退出 overlay，在每日组合构建前读取真实持仓上下文并追加 `exit_long` intent：`hold_n_days` 按交易日持仓天数退出；`take_profit_stop_loss` 使用同日 close 与持仓 `cost_basis` 判断止盈/止损；`hold_n_days_or_take_profit_stop_loss` 任一条件触发即退出。`disabled` 时 `hold_n_days/take_profit_pct/stop_loss_pct` 必须全部为 0。`trailing_stop_pct` 是独立 overlay，正数时使用 `PositionLot.open_date` 至 `context_trade_date` 的最高 close 作为 trailing high，触发时写入 `managed_exit_reasons=("trailing_stop",)`。`cooldown_after_exit_days` 是独立入场过滤 overlay，正整数时根据 `PortfolioContext.metadata["last_exit_dates_by_symbol"]` 拒绝冷却期内同标的 `long` intent，并生成 `reason_code="cooldown_after_exit"` 的 portfolio 拒单。

`execution` section 当前允许 AI 表达这些执行时点字段：

- `timing`: 全局兼容字段，production 通常保持 `next_open`
- `buy_timing`: 当前 production 只支持 `next_open`
- `sell_timing`: 当前 production 支持 `next_open` / `signal_close`

真实 V1 parity 需要的根配置语义为 `buy_timing=next_open`、`sell_timing=signal_close`、`shift_t1_sell=true`。V2 production 已能通过规则模板表达买卖侧 execution timing；`RunSpec.execution_timing=NEXT_OPEN` 仍保留为全局兼容字段和 interleaved runner 校验项。后续 parity 校验应继续覆盖卖出日 off-by-one，并把剩余差异重点放到 V1 `round_robin` fixed-slot identity / slot ledger。

`fees_taxes` section 当前允许 AI 表达这些交易成本字段：

- `commission_rate`: 非负佣金率
- `min_commission`: 非负单笔最低佣金，0 表示不启用最低佣金
- `stamp_duty_rate`: 非负印花税率

`min_commission` 已进入 schema、compiler、broker manifest、portfolio sizing 现金预估和 execution fee model。默认 `cn_a_share_cash_v1` 模板保持 `min_commission=0.0`，避免改变历史 V2 回测结果；复刻当前根项目 V1 默认交易成本时应由 AI override 或根配置显式设置为 5.0。

为兼容旧的 `cn_a_share_cash_v1` 快照，新增的 AI DSL 字段在 validator/compiler 中有 production 默认值。新生成模板必须显式写出这些字段；旧快照缺省时按上述 production 可编译组合补默认。

## 机器可读契约

`build_rule_capability_registry()` 是规则能力清单的 canonical 机器可读入口，包含可输出 section、portfolio family、字段状态、字段说明和 production 约束；`build_ai_rule_authoring_contract()` 会嵌入该 registry，并补充生成器需要的示例与全局约束。schema / semantic / compiler 仍是最终执行校验边界，registry 只描述可生成能力，不替代 runtime validation。

AI 生成器应读取：

```python
from engine_v2.rules import build_ai_rule_authoring_contract, build_rule_capability_registry

registry = build_rule_capability_registry()
contract = build_ai_rule_authoring_contract()
```

CLI 等价入口：

```powershell
python -m engine_v2.rules.cli show-authoring-contract
```

## 生成后 runtime smoke

AI 生成的 V2 规则模块不直接进入主回测。固定闭环为：

1. LLM 只输出 JSON overrides。
2. `V2RuleGenerator` 合成 `RuleProfileSpec`，并通过 schema / semantic / compiler 校验。
3. `ai.cli --v2-rule` 写出单文件规则模块。
4. 默认执行 `run_rule_profile_smoke()`，在 deterministic synthetic market 上完成 portfolio -> order -> execution -> accounting 链路。

命令入口：

```powershell
python -m ai.cli --v2-rule --name score_weighted_exit --request "按分数加权买入Top4，持仓10天或止盈15%或止损8%卖出。" --v2-rule-validation-json-out output/tools/score_weighted_exit_rule_smoke.json
```

已有规则模块可直接进入验收矩阵：

```powershell
python tools/v2_rule_acceptance_matrix.py --rule-module strategies.templates.v2_rule_template --json-out output/tools/v2_rule_acceptance_matrix_with_template.json
```

`--rule-module` 接受可 import 模块名或仓库内 `.py` 路径；loader 会拒绝包含 `trade_function`、`Strategy`、`generate_intents` 等信号策略入口的文件，避免把信号策略误当交易规则模板。

## V2 signal 策略生成校验

V2 signal 策略与交易规则分离。规则生成仍只允许 JSON overrides；signal 生成允许 LLM 输出受限 Python module，但必须满足以下边界：

- 必须导出 `STRATEGY_META`、`build_panel_features(panel)`、`build_v2_signals(panel)`。
- 不允许定义 `class Strategy`、`trade_function`、文件/网络/进程相关导入或明显未来函数，例如负向 `shift()`。
- `build_v2_signals(panel)` 至少返回 `trade_date`、`stock_code`、`side`、`score`，且 `side` 使用 `long` / `exit_long`。
- 合成验收通过 `tools/v2_signal_acceptance_matrix.py` 完成，它会加载模块、构造 synthetic panel、转换为 `SignalIntent` 并检查排序、side 与 numeric score。

命令入口：

```powershell
python -m ai.cli --v2-signal --name ma_volume_signal --request "MA5大于MA10，且成交量全市场排名前20%时买入；MA5跌破MA10时卖出。" --v2-signal-validation-json-out output/tools/ma_volume_signal_smoke.json
python tools/v2_signal_acceptance_matrix.py --strategy strategies.templates.v2_panel_strategy_template --json-out output/tools/v2_signal_acceptance_matrix.json
python tools/v2_strategy_rule_validation_pipeline.py --signal-strategy strategies.templates.v2_panel_strategy_template --rule-module strategies.templates.v2_rule_topn_equal_weight_template --skip-real
```

`tools/v2_strategy_rule_validation_pipeline.py` 是 signal+rule 联合验收入口：先跑 signal synthetic smoke，再跑 rule synthetic smoke，最后可选择真实 V2 combo acceptance。

批量 LLM 生成验收入口：

```powershell
python tools/v2_llm_generation_acceptance.py --cases docs/validation/v2_llm_generation_cases.json --case-id ma_volume_topn_equal_weight
```

`docs/validation/v2_llm_generation_cases.json` 是当前 V2 signal+rule 自然语言生成回归集；工具默认只跑 synthetic smoke，显式加 `--real` 后才运行真实 V2 combo acceptance。每条 case 的 `expected` 会作为语义门槛进入 `expectation_check`，覆盖生成规则的 `portfolio.policy`、managed exit / overlay 参数，以及横截面 signal 代码是否包含按 `trade_date` 的 groupby 特征。
