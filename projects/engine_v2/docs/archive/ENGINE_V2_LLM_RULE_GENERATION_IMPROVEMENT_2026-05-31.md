# Engine V2 LLM Rule Generation Improvement

**文档状态**: completed implementation record  
**日期**: 2026-05-31  
**范围**: V2 独立 rule DSL、AI 生成闭环、生产可编译交易规则族

## 目标

V2 不再适配旧策略 `trade_function(df)` 的交易规则写法。策略文件只负责把全市场 panel 转成 `SignalIntent`，交易规则由 `RuleProfileSpec` 描述，再由 `compile_rule_profile()` 编译成 runtime policy。

LLM 生成规则的目标是：

1. AI 只输出 JSON overrides，不输出引擎 Python 代码。
2. 规则模板能表达常见交易规则，不限于 V1 固定槽位滚动。
3. schema / semantic / compiler 三层都能拒绝越界字段和 draft-only family。
4. 生产规则必须能在订单、拒单和 audit manifest 中追溯来源。
5. 策略模板和规则模板成对工作：策略决定何时发信号，规则决定如何建仓、退出、成交和记账。

## 已实施

### 1. 机器可读 capability registry / authoring contract

`build_rule_capability_registry()` 是 V2 规则能力清单的机器可读源头，`build_ai_rule_authoring_contract()` 会嵌入该 registry，并继续提供示例和全局约束，固定 AI 输出边界：

- 顶层只能是 `portfolio`、`execution`、`fees_taxes` 等允许 section。
- 禁止输出 `metadata`。
- production 只能使用 `status=implemented` 的字段和值。
- registry 暴露 implemented / planned 的 portfolio family、字段说明和约束；production 只接受 implemented。
- contract 暴露 registry、生产编译器入口和可编译示例。

### 2. 规则族扩展

新增 production 可编译 portfolio family：

- `score_weighted_topn`
  先按 score 取 TopN，再按正 signal score 分配 active slot budget。总预算仍受 `max_positions` 固定槽位和 live buying power 约束。
- `pyramid_add`
  对已有盈利持仓按阈值加仓，使用 `max_add_count` 控制同标的最多加仓次数。
- `rebalance_to_target`
  对当日入选 TopN 计算等权目标仓位，超出容忍带后增持或部分减持。
- `risk_overlay_reduce`
  读取 interleaved runner 注入的组合回撤上下文，触发后按比例减仓。

新增 production 可编译 managed exit overlay：

- `managed_exit_mode=hold_n_days`
- `managed_exit_mode=take_profit_stop_loss`
- `managed_exit_mode=hold_n_days_or_take_profit_stop_loss`

managed exit 在每日组合构建前，根据当前真实持仓、`context_trade_date`、同日 close、`PositionLot.open_date` 和 `PositionLot.cost_basis` 追加 `exit_long` intent，再交给底层组合 policy 统一出卖单。

新增两个 production 可编译 overlay 参数：

- `trailing_stop_pct`
  设置为正数后启用移动止损，使用 `PositionLot.open_date` 到 `context_trade_date` 之间的最高 close 作为 trailing high，同日 close 回撤达到阈值时追加 `managed_exit_reasons=("trailing_stop",)`。
- `cooldown_after_exit_days`
  设置为正整数后启用同标的重入冷却期。interleaved runner 会在 `PortfolioContext.metadata["last_exit_dates_by_symbol"]` 中传递最近卖出成交日期，portfolio overlay 会对冷却期内的 `long` intent 生成 `reason_code="cooldown_after_exit"` 拒单。

### 3. 规则字段

`portfolio` 新增字段：

```python
"managed_exit_mode": "disabled",
"hold_n_days": 0,
"take_profit_pct": 0.0,
"stop_loss_pct": 0.0,
"trailing_stop_pct": 0.0,
"cooldown_after_exit_days": 0,
"pyramid_step_pct": 0.05,
"pyramid_add_pct": 0.25,
"rebalance_tolerance_pct": 0.02,
"risk_drawdown_pct": 0.10,
"risk_reduce_pct": 0.50,
```

约束：

- `disabled` 时 `hold_n_days/take_profit_pct/stop_loss_pct` 必须为 0；`trailing_stop_pct` 和 `cooldown_after_exit_days` 是独立 overlay，仍可启用。
- `hold_n_days` 需要 `hold_n_days > 0`。
- `take_profit_stop_loss` 至少需要 `take_profit_pct > 0` 或 `stop_loss_pct > 0`。
- `hold_n_days_or_take_profit_stop_loss` 同时需要 `hold_n_days > 0` 和至少一个止盈/止损阈值。
- `trailing_stop_pct=0` 表示关闭移动止损；正数表示回撤比例。
- `cooldown_after_exit_days=0` 表示关闭卖出后冷却；正整数表示冷却交易日数。
- `policy=pyramid_add` 要求 `entry_mode=pyramid_add`、`add_position_mode=pyramid`、`add_sizing_mode=fixed_pct`、`reduce_mode=signal_exit`、`rebalance_mode=disabled` 且 `max_add_count > 0`。
- `policy=rebalance_to_target` 要求 `entry_mode=rebalance_to_target`、禁用加仓、`reduce_mode=partial_reduce`、`rebalance_mode=signal_triggered`。
- `policy=risk_overlay_reduce` 要求 `entry_mode=batch_topn`、禁用加仓、`reduce_mode=risk_overlay`、`rebalance_mode=disabled`。
- `risk_reduce_pct` 必须在 `(0, 1]` 内；`rebalance_tolerance_pct` 非负；`pyramid_step_pct/pyramid_add_pct/risk_drawdown_pct` 为正数。

## LLM 生成示例

用户需求：“按信号分数加权买入 Top4，最多持仓 4 只，持仓 10 个交易日或盈利 15% 或亏损 8% 卖出。”

AI 应输出：

```json
{
  "portfolio": {
    "policy": "score_weighted_topn",
    "entry_mode": "batch_topn",
    "top_n": 4,
    "max_positions": 4,
    "sizing_method": "equal_weight",
    "cash_allocation": "buying_power_equal_weight",
    "allow_position_expansion": false,
    "entry_capacity_mode": "fixed_slots",
    "replacement_policy": "exit_releases_slot",
    "add_position_mode": "disabled",
    "max_add_count": 0,
    "add_sizing_mode": "same_as_entry",
    "reduce_mode": "signal_exit",
    "rebalance_mode": "disabled",
    "managed_exit_mode": "hold_n_days_or_take_profit_stop_loss",
    "hold_n_days": 10,
    "take_profit_pct": 0.15,
    "stop_loss_pct": 0.08
  }
}
```

策略模板仍只负责产生 `side=long` / `side=exit_long` / `score`。如果策略不产生卖出信号，managed exit 也可以独立生成退出 intent。

用户需求：“按信号分数加权买入 Top4，回撤 10% 移动止损，卖出后 3 个交易日不重新买入同一只股票。”

AI 应输出：

```json
{
  "portfolio": {
    "policy": "score_weighted_topn",
    "entry_mode": "batch_topn",
    "top_n": 4,
    "max_positions": 4,
    "sizing_method": "equal_weight",
    "cash_allocation": "buying_power_equal_weight",
    "allow_position_expansion": false,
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
    "trailing_stop_pct": 0.10,
    "cooldown_after_exit_days": 3
  }
}
```

## 验收

本轮应覆盖：

- authoring contract 暴露新 family 与示例，示例可编译。
- `score_weighted_topn` 的订单权重按 score 分配。
- `pyramid_add` 能对已有盈利持仓生成加仓订单并透传 `pyramid_add_count` 元数据。
- `rebalance_to_target` 能生成目标权重增持/部分减持订单。
- `risk_overlay_reduce` 能在组合回撤触发后生成结构化减仓订单。
- managed exit 能根据持仓天数、止盈、止损、移动止损生成退出订单。
- cooldown overlay 能把卖出后冷却期内的同标的重入信号转为结构化拒单。
- compiler 能把新字段写入 audit manifest。
- AI generator 能生成包含新规则的 approved profile 并编译。
- AI CLI 生成规则后默认执行 deterministic runtime smoke；如需只生成文件，可显式加 `--skip-v2-rule-validation`。

生成并验收单个 V2 规则模块：

```powershell
python -m ai.cli --v2-rule --name score_weighted_exit --request "按分数加权买入Top4，最多持仓4只，持仓10个交易日或盈利15%或亏损8%卖出。" --v2-rule-validation-json-out output\tools\score_weighted_exit_rule_smoke.json
```

对已有规则模块运行矩阵验收：

```powershell
python tools\v2_rule_acceptance_matrix.py --rule-module strategies.templates.v2_rule_template --json-out output\tools\v2_rule_acceptance_matrix_with_template.json
```

`--rule-module` 支持仓库内 `.py` 路径或可 import 的模块名。矩阵会保留内置三类 production case，并额外追加 `external_rule_profile`，用于确认该模块可被 root loader 加载、通过 schema / semantic validation、编译并在 synthetic market 上完成下单/成交链路。

移动止损/冷却期的专用规则模块为：

```powershell
python tools\v2_rule_validation_pipeline.py --rule-module strategies.templates.v2_rule_trailing_cooldown_template --window 20250401:20250430 --json-out output\tools\v2_rule_validation\trailing_cooldown_pipeline.json
```

对已有规则模块运行真实数据 V2 验收：

```powershell
python tools\v2_real_acceptance_matrix.py --engines v2 --window 20250401:20250430 --v2-rule-module strategies.templates.v2_rule_template --json-out output\tools\v2_real_acceptance_rule_template.json
```

`--v2-rule-module` 只注入 V2 run 的 `run.v2_rule_module`，V1 控制组保持原配置；报告顶层会记录 `v2_rule_module`，每个 V2 run record 也会记录同一字段，方便追溯 LLM 生成规则的真实回测验收。

当 `--engines v2` 单独运行时，真实矩阵会把成功案例分类为 `v2_only_completed`，退出码为 0；只有显式请求 `v2,v1` 时才要求成对 comparison。

推荐的一键闭环入口：

```powershell
python tools\v2_rule_validation_pipeline.py --rule-module strategies.templates.v2_rule_template --window 20250401:20250430 --json-out output\tools\v2_rule_validation\template_pipeline.json
```

该入口会先做 synthetic runtime smoke，再用同一个 `RuleProfileSpec` 模块运行真实 V2 acceptance，并输出 pipeline summary JSON。也可以用 `--request "..." --name ...` 让工具先调用 LLM 生成规则模块，再进入同一验收链。

## 进度

- [x] 文档落盘。
- [x] schema 增加字段与枚举。
- [x] portfolio policy 增加 `ScoreWeightedTopNPortfolioPolicy`。
- [x] portfolio policy 增加 `PyramidAddPortfolioPolicy`、`RebalanceToTargetPortfolioPolicy`、`RiskOverlayReducePortfolioPolicy`。
- [x] portfolio policy 增加 `ManagedExitPortfolioPolicy`。
- [x] compiler 接入新 policy 与 managed exit wrapper。
- [x] authoring contract、模板和测试更新。
- [x] 增加 `tools/v2_rule_acceptance_matrix.py` 快速验收矩阵。
- [x] `tools/v2_rule_acceptance_matrix.py` 支持外部 `--rule-module`。
- [x] `ai.cli --v2-rule` 默认执行生成后 runtime smoke，并支持输出 smoke JSON。
- [x] `tools/v2_real_acceptance_matrix.py` 支持 `--v2-rule-module`，可对生成规则运行真实数据矩阵。
- [x] 增加 `tools/v2_rule_validation_pipeline.py`，串起规则模块、synthetic smoke 与真实 V2 acceptance。
- [x] 运行验证并记录结果。

## 验证记录

2026-05-31：

```powershell
python -m pytest projects\engine_v2\tests\test_portfolio_policy.py projects\engine_v2\tests\test_rule_profile_schema.py projects\engine_v2\tests\test_rule_profile_compiler.py projects\engine_v2\tests\test_rule_profile_ai_contract.py tests\test_ai_v2_rule_generator.py tests\test_v2_rule_acceptance_matrix.py -q
```

结果：`83 passed in 0.91s`。

2026-05-31 V2 advanced rule family 追加验证：

```powershell
python -m pytest projects\engine_v2\tests\test_portfolio_policy.py projects\engine_v2\tests\test_rule_profile_schema.py projects\engine_v2\tests\test_rule_profile_semantics.py projects\engine_v2\tests\test_rule_profile_compiler.py projects\engine_v2\tests\test_rule_profile_ai_contract.py tests\test_ai_v2_rule_generator.py tests\test_v2_rule_acceptance_matrix.py tests\test_documentation_contracts.py -q
```

结果：`116 passed in 1.95s`。

```powershell
python tools\v2_rule_acceptance_matrix.py --json-out output\tools\v2_rule_acceptance_matrix.json
```

结果：`completed=8`，`total_orders=21`，`total_fills=21`，`total_rejections=3`。报告已写入 `output/tools/v2_rule_acceptance_matrix.json`。

2026-05-31 追加闭环验证：

```powershell
python -m pytest tests\test_v2_rule_acceptance_matrix.py tests\test_ai_v2_rule_generator.py -q
```

结果：`12 passed in 0.92s`。

```powershell
python tools\v2_rule_acceptance_matrix.py --rule-module strategies.templates.v2_rule_template --json-out output\tools\v2_rule_acceptance_matrix_with_template.json
```

结果：`completed=9`，`total_orders=23`，`total_fills=23`，`total_rejections=3`。报告已写入 `output/tools/v2_rule_acceptance_matrix_with_template.json`。

```powershell
python tools\v2_real_acceptance_matrix.py --engines v2 --window 20250401:20250430 --v2-rule-module strategies.templates.v2_rule_template --json-out output\tools\v2_real_acceptance_rule_template.json
```

结果：`v2_only_completed=1`，`v2_blockers=0`，`engine_failures=0`，`incomplete_matrix=0`。报告已写入 `output/tools/v2_real_acceptance_rule_template.json`。

```powershell
python tools\v2_rule_validation_pipeline.py --rule-module strategies.templates.v2_rule_template --window 20250401:20250430 --json-out output\tools\v2_rule_validation\template_pipeline.json
```

结果：pipeline `status=completed`；synthetic smoke completed；真实 V2 acceptance `v2_only_completed=1`。报告已写入 `output/tools/v2_rule_validation/template_pipeline.json`。

2026-05-31 自然语言生成三类 advanced rule 并跑真实 V2 验收：

```powershell
python tools\v2_rule_validation_pipeline.py --request "最多持仓4只，按TopN等权建仓；已有持仓盈利超过5%且当天仍有买入信号时，按单槽位资金25%金字塔加仓，最多加仓2次；卖出信号正常退出。" --name v2_rule_pyramid_add_generated --output-rule output\app\ai_runs\v2_rules\v2_rule_pyramid_add_generated.py --skip-real --json-out output\tools\v2_rule_validation\pyramid_add_generated_skip_real.json
python tools\v2_rule_validation_pipeline.py --request "最多持仓4只，按TopN信号形成目标组合；每天信号触发后把入选股票调整到等权目标仓位，仓位偏离组合权益2%以上才调仓；允许部分减仓和增持，不做加仓计数。" --name v2_rule_rebalance_to_target_generated --output-rule output\app\ai_runs\v2_rules\v2_rule_rebalance_to_target_generated.py --skip-real --json-out output\tools\v2_rule_validation\rebalance_to_target_generated_skip_real.json
python tools\v2_rule_validation_pipeline.py --request "最多持仓4只，按TopN等权建仓；当组合从历史峰值回撤达到10%时，触发风控覆盖，对所有现有多头持仓减仓50%；平时仍按普通TopN买入和卖出信号执行。" --name v2_rule_risk_overlay_reduce_generated --output-rule output\app\ai_runs\v2_rules\v2_rule_risk_overlay_reduce_generated.py --skip-real --json-out output\tools\v2_rule_validation\risk_overlay_reduce_generated_skip_real.json
```

结果：三条自然语言请求均由 `V2RuleGenerator` 生成 approved `RuleProfileSpec`，并通过 synthetic smoke。生成的规则分别为 `policy=pyramid_add`、`policy=rebalance_to_target`、`policy=risk_overlay_reduce`。

```powershell
python tools\v2_rule_validation_pipeline.py --rule-module output\app\ai_runs\v2_rules\v2_rule_pyramid_add_generated.py --name v2_rule_pyramid_add_generated --window 20250401:20250430 --json-out output\tools\v2_rule_validation\pyramid_add_generated_pipeline.json
python tools\v2_rule_validation_pipeline.py --rule-module output\app\ai_runs\v2_rules\v2_rule_rebalance_to_target_generated.py --name v2_rule_rebalance_to_target_generated --window 20250401:20250430 --json-out output\tools\v2_rule_validation\rebalance_to_target_generated_pipeline.json
python tools\v2_rule_validation_pipeline.py --rule-module output\app\ai_runs\v2_rules\v2_rule_risk_overlay_reduce_generated.py --name v2_rule_risk_overlay_reduce_generated --window 20250401:20250430 --json-out output\tools\v2_rule_validation\risk_overlay_reduce_generated_pipeline.json
```

结果：三条规则均 `status=completed`；synthetic summary 均为 `orders=2`、`fills=2`、`rejections=0`；真实 V2 acceptance 均为 `v2_only_completed=1`、`v2_blockers=0`、`engine_failures=0`。

2026-05-31 tracked advanced rule templates 与 V2-native signal template 组合验收：

```powershell
python tools\v2_rule_acceptance_matrix.py --rule-module strategies.templates.v2_rule_pyramid_add_template --json-out output\tools\v2_native_rule_combo\pyramid_add_template_synthetic.json
python tools\v2_rule_acceptance_matrix.py --rule-module strategies.templates.v2_rule_rebalance_to_target_template --json-out output\tools\v2_native_rule_combo\rebalance_to_target_template_synthetic.json
python tools\v2_rule_acceptance_matrix.py --rule-module strategies.templates.v2_rule_risk_overlay_reduce_template --json-out output\tools\v2_native_rule_combo\risk_overlay_reduce_template_synthetic.json
```

结果：三条 tracked rule template 均 `completed=9`，`total_orders=23`，`total_fills=23`，`total_rejections=3`。

```powershell
python tools\v2_real_acceptance_matrix.py --strategy strategies.templates.v2_panel_strategy_template --engines v2 --window 20250401:20250430 --v2-rule-module strategies.templates.v2_rule_pyramid_add_template --json-out output\tools\v2_native_rule_combo\pyramid_add_template_real_acceptance.json --output-dir output\tools\v2_native_rule_combo\pyramid_add_template_real
python tools\v2_real_acceptance_matrix.py --strategy strategies.templates.v2_panel_strategy_template --engines v2 --window 20250401:20250430 --v2-rule-module strategies.templates.v2_rule_rebalance_to_target_template --json-out output\tools\v2_native_rule_combo\rebalance_to_target_template_real_acceptance.json --output-dir output\tools\v2_native_rule_combo\rebalance_to_target_template_real
python tools\v2_real_acceptance_matrix.py --strategy strategies.templates.v2_panel_strategy_template --engines v2 --window 20250401:20250430 --v2-rule-module strategies.templates.v2_rule_risk_overlay_reduce_template --json-out output\tools\v2_native_rule_combo\risk_overlay_reduce_template_real_acceptance.json --output-dir output\tools\v2_native_rule_combo\risk_overlay_reduce_template_real
```

结果：三组 `V2-native build_v2_signals(panel) + RuleProfileSpec` 真实验收均 `v2_only_completed=1`、`v2_blockers=0`、`engine_failures=0`。订单 / 成交 / 拒单分别为：`pyramid_add=24/24/73`、`rebalance_to_target=59/59/62`、`risk_overlay_reduce=22/22/20`。

新增一键组合矩阵工具：

```powershell
python tools\v2_native_rule_combo_matrix.py --json-out output\tools\v2_native_rule_combo_matrix\matrix.json --output-dir output\tools\v2_native_rule_combo_matrix\runs
```

该入口用于固定一个 V2-native signal template，同时批量跑多份 `RuleProfileSpec` 模板。2026-05-31 tracked templates 验收结果：`rule_count=3`，`completed_rule_count=3`，`failed_rule_count=0`，`case_count=3`，`total_orders=105`，`total_fills=105`，`total_rejections=155`。

2026-05-31 signal+rule 生成验收闭环补充：

```powershell
python -m ai.cli --v2-signal --name ma_volume_signal --request "MA5大于MA10，且成交量全市场排名前20%时买入；MA5跌破MA10时卖出。" --v2-signal-validation-json-out output\tools\ma_volume_signal_smoke.json
python tools\v2_signal_acceptance_matrix.py --strategy strategies.templates.v2_panel_strategy_template --json-out output\tools\v2_signal_acceptance_matrix.json
python tools\v2_strategy_rule_validation_pipeline.py --signal-strategy strategies.templates.v2_panel_strategy_template --rule-module strategies.templates.v2_rule_topn_equal_weight_template --skip-real
```

新增边界：LLM 规则生成仍只输出 JSON overrides；LLM 信号生成允许输出受限 Python module，但必须通过 `ai.v2_signal_generator.validate_signal_strategy_code()` 与 `tools/v2_signal_acceptance_matrix.py`。`tools/v2_strategy_rule_validation_pipeline.py` 是后续“生成 signal + 生成 rule + synthetic/real 验收”的统一入口。

2026-05-31 批量 LLM 生成验收矩阵：

```powershell
python tools\v2_llm_generation_acceptance.py --cases docs\validation\v2_llm_generation_cases.json --case-id ma_volume_topn_equal_weight
python tools\v2_llm_generation_acceptance.py --cases docs\validation\v2_llm_generation_cases.json --real --case-id ma_volume_topn_equal_weight
```

`docs/validation/v2_llm_generation_cases.json` 固定 10 条 signal request + rule request 覆盖样例，覆盖横截面成交量/成交额排名、均线、突破、RSI、布林带、grid、pyramid、target rebalance、risk overlay、移动止损、冷却期、持仓天数、止盈止损等常见生成场景。`tools/v2_llm_generation_acceptance.py` 默认只跑 synthetic smoke，显式加 `--real` 才进入真实 V2 combo acceptance；质量门槛默认要求选中 case 全部 `status=completed`。case 的 `expected` 字段会进入 `expectation_check`：校验生成 `RuleProfileSpec.portfolio` 中的 policy / managed exit / overlay 参数，并在 `requires_cross_section=true` 时检查 signal 模块中存在按 `trade_date` 的横截面 groupby 特征。
