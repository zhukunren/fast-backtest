# Engine V2 Native Panel Strategy Implementation

日期：2026-05-31

**文档状态**: implemented, awaiting commit

## 背景

V2 的目标不是继续适配 V1 旧策略，而是提供两个可由 LLM 在模板约束下生成和组合的原生面：

```text
策略面：panel 数据 -> 原生 signals / intents
规则面：RuleProfileSpec -> portfolio / execution / accounting policies
```

V1 的主要限制是交易规则固定在槽位滚动路径里，策略生成和交易规则生成没有清晰分层。V2 已经具备 `RuleProfileSpec`、`compile_rule_profile()`、`topn_equal_weight`、`sequential_entry`、`grid_rebalance` 等规则模板基础；当前性能瓶颈则来自仍以 `LegacySignalAdapter` 执行旧 `trade_function(df)`：

```text
panel 读取
-> 拆 1444 只单股 frame
-> 逐股调用 trade_function(df)
-> 逐行转换 SignalIntent
-> V2 interleaved runtime
```

这条兼容桥可保留为迁移 / 诊断 fallback，但不应再作为 V2 性能和产品化主路。

本轮按“允许 V2 完全独立”的约束实施：V2 原生策略不再以复刻 V1
`trade_function()` / 单股状态机为目标。策略层只负责生成原生事件或 intents；
持仓、退出、再平衡和执行语义由 V2 rule profile / portfolio / execution policy
定义。

## 目标

1. 将 legacy adapter 降级为 fallback，不再作为 V2 原生策略默认目标。
2. 新增 V2 原生 panel signals adapter。
3. 策略模板可提供 `build_v2_signals(panel)` 或 `build_signals(panel)`，直接输出稀疏事件 signals。
4. V2 策略模块不再要求继承 `BaseStrategy` 或实现 `trade_function(df)`。
5. Root V2 runner 优先识别原生 panel hook，绕开逐股 `trade_function(df)`。
6. 交易规则仍通过现有 V2 rule profile / compiler 路径生成和编译，不把 portfolio 规则写进策略 adapter。
7. 用真实 V2 回测重新建立 native path 性能口径。

## 非目标 / 不做项

- 不移除 `LegacySignalAdapter`；它仍用于旧策略迁移和 shadow / diagnostic cases。
- 不要求旧 V1 策略全部迁移。
- 不重写 `run_backtest_v2_interleaved()`。
- 不新增新的 portfolio policy family；本轮只复用已实现规则模板。
- 不把 LLM 生成的交易规则变成任意 Python 代码；仍要求走 RuleProfileSpec / compiler。

## 策略模板契约

推荐 V2 原生策略模板；该模板可以只导出模块级函数，不需要 `class Strategy(BaseStrategy)`：

```python
def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    panel = panel.sort_values(["stock_code", "trade_date"]).copy()
    ...
    return panel


def build_v2_signals(panel: pd.DataFrame) -> pd.DataFrame:
    panel = build_panel_features(panel)
    signals = panel.loc[buy | sell, ["trade_date", "stock_code", "score"]].copy()
    signals["side"] = np.where(buy, "long", "exit_long")
    return signals
```

如果策略只表达入场条件，也可以只输出 `side="long"`；退出和持仓管理由
`run.v2_rule_module` 指定的规则模板完成。

允许字段：

- 必需：`trade_date`, `stock_code`, `side`
- 可选：`score`, `strength`
- 可选元数据：其他列进入 `SignalIntent.metadata`

`side` 支持：

- long / buy
- exit_long / sell
- short / sell_short / short_sell
- exit_short / cover / buy_to_cover

输出建议只保留事件行，避免把全量日线传给 intent 转换层。

## 规则模板契约

交易规则继续由 `RuleProfileSpec` 选择和编译：

```text
portfolio.policy = topn_equal_weight | sequential_entry | grid_rebalance
execution.buy_timing = next_open
execution.sell_timing = signal_close
settlement.sell_cash_settlement_lag = 1
```

Root runner 已支持 `run.v2_rule_module`，加载策略时不需要知道组合规则细节。

## 涉及文件

- `projects/engine_v2/src/engine_v2/strategy/panel_signal_adapter.py`
- `projects/engine_v2/src/engine_v2/strategy/__init__.py`
- `app/engine_v2_session_runner.py`
- `strategies/strategy_loader.py`
- `strategies/factory.py`
- `strategies/templates/v2_panel_strategy_template.py`
- `tests/test_engine_v2_session_runner.py`
- `projects/engine_v2/tests/test_panel_signal_adapter.py`
- `projects/engine_v2/docs/ENGINE_V2_NATIVE_PANEL_STRATEGY_IMPLEMENTATION_2026-05-31.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/README.md`
- `docs/README.md`

## 分步计划

- [x] 明确 V2 原生目标：旧策略兼容是 fallback，不是主路。
- [x] 新增 `PanelSignalAdapter`，从策略 hook 构造 V2 `SignalIntent`。
- [x] Root V2 runner 优先选择 `PanelSignalAdapter`。
- [x] `strategies.factory.create_strategy_class()` 支持导出 `build_v2_signals`，供迁移策略使用。
- [x] `strategies.strategy_loader.load_strategy(..., engine="v2")` 支持原生 V2 模块，不强制 `BaseStrategy`。
- [x] 增加 V2 原生 panel 策略模板样例。
- [x] 增加 unit / integration tests。
- [x] 跑真实 V2 回测，记录 native path 耗时。
- [x] 增加 tracked V2 advanced rule templates，与 native panel signal template 组合验收。
- [x] 更新文档状态并提交。

## 验证计划

自动化：

```powershell
python -m pytest projects\engine_v2\tests\test_panel_signal_adapter.py -q
python -m pytest tests\test_engine_v2_session_runner.py -q
python -m pytest tests\test_strategy_loader_contract.py -q
python -m pytest tests\test_market_panel.py tests\test_config_sections.py -q
python tests\test_offline_smoke.py
```

真实回测：

```powershell
python tools\v2_real_acceptance_matrix.py --engines v2 --window 20250401:20250430 --strategy strategies\generated\codex_2024_2026_qualified_reclaim_chase.py --output-dir output\tools\v2_native_panel_strategy_20260531 --json-out output\tools\v2_native_panel_strategy_20260531\matrix.json
```

## 实施结果

代码：

- `PanelSignalAdapter` 已新增，支持 `build_v2_signals(panel)` / `build_signals(panel)` / 显式 builder。
- Root V2 runner 优先选择原生 `generate_intents()`，其次 `PanelSignalAdapter`，最后才走 `LegacySignalAdapter` fallback。
- panel 行情加载结果会把原始 panel 放入 `MarketDataBundle.universe_info.metadata["price_panel"]`，原生 adapter 优先复用该 panel，避免先拆单股再 concat 回 panel。
- `load_strategy(..., engine="v2")` 已允许原生 V2 模块只导出 `STRATEGY_META + build_v2_signals(panel)`，V1 默认 loader 仍严格要求 `class Strategy(BaseStrategy)`。
- `strategies/templates/v2_panel_strategy_template.py` 已改为纯 V2 原生模块模板，不再伪造 `trade_function()`。

验证：

```powershell
python -m py_compile strategies\strategy_loader.py strategies\__init__.py app\runtime_bootstrap_service.py strategies\templates\v2_panel_strategy_template.py app\engine_v2_session_runner.py projects\engine_v2\src\engine_v2\strategy\panel_signal_adapter.py
python -m pytest tests\test_strategy_loader_contract.py -q
python -m pytest projects\engine_v2\tests\test_panel_signal_adapter.py tests\test_engine_v2_session_runner.py -q
python -m pytest tests\test_runtime_bootstrap_service.py tests\test_backtest_session_service.py -q
python -m pytest tests\test_generated_reclaim_chase_panel_features.py -q
```

真实 V2 native 基准：

- 命令：见上方真实回测命令。
- 工具 exit code: 1，因为只跑 V2，矩阵分类为 `incomplete_matrix`。
- V2 status: completed。
- `duration_sec`: 8.9648
- `elapsed_sec`: 9.2383
- `v2_native_total_sec`: 8.9648
- `v2_native_load_price_frames_sec`: 4.2536
- `v2_native_run_engine_sec`: 3.3761
- `v2_native_price_frame_source`: `panel:auto`
- `v2_native_price_frame_panel_rows`: 382,946
- loaded / requested / skipped: 1,444 / 1,945 / 501
- intent / order / fill: 15 / 6 / 6
- intent sides: `{"long": 15}`
- final_net_value: 0.7903814353739
- max_drawdown: -0.2096185646261

与上一轮 V2 panel price fast path文档中的默认策略基准不能做收益率语义横比，
但可以看热点量级：`v2_native_run_engine_sec` 已从 legacy adapter 路径约 85s
级别降至约 3.4s 级别。后续性能瓶颈主要转到行情读取、策略自身 panel
特征计算和 V2 组合规则。

## 风险与遗留项

- 原生策略若仍在 `build_v2_signals(panel)` 中输出全量日线，intent 转换会继续浪费时间；模板必须强调只输出事件行。
- `build_panel_features(panel)` 如果用 pandas groupby rolling，仍可能成为策略自身热点；这是策略模板优化问题，不应回退到 legacy adapter。
- V2 完全独立后，和 V1 的收益曲线不再是强一致性目标；验收应分别覆盖 V2 策略事件正确性、规则模板正确性和执行记账正确性。
- V2 规则模板已支持 TopN / sequential / grid / pyramid add / target rebalance / risk overlay reduce；后续扩展应优先来自真实生成失败案例。

## 2026-05-31 V2-native Strategy + Rule Profile 组合验收

本轮把 `strategies/templates/v2_panel_strategy_template.py` 作为 V2-native 信号模板，只负责 `build_v2_signals(panel)`，分别搭配三份 tracked 交易规则模板验证“策略信号与交易规则分离”：

```powershell
python tools\v2_real_acceptance_matrix.py --strategy strategies.templates.v2_panel_strategy_template --engines v2 --window 20250401:20250430 --v2-rule-module strategies.templates.v2_rule_pyramid_add_template --json-out output\tools\v2_native_rule_combo\pyramid_add_template_real_acceptance.json --output-dir output\tools\v2_native_rule_combo\pyramid_add_template_real
python tools\v2_real_acceptance_matrix.py --strategy strategies.templates.v2_panel_strategy_template --engines v2 --window 20250401:20250430 --v2-rule-module strategies.templates.v2_rule_rebalance_to_target_template --json-out output\tools\v2_native_rule_combo\rebalance_to_target_template_real_acceptance.json --output-dir output\tools\v2_native_rule_combo\rebalance_to_target_template_real
python tools\v2_real_acceptance_matrix.py --strategy strategies.templates.v2_panel_strategy_template --engines v2 --window 20250401:20250430 --v2-rule-module strategies.templates.v2_rule_risk_overlay_reduce_template --json-out output\tools\v2_native_rule_combo\risk_overlay_reduce_template_real_acceptance.json --output-dir output\tools\v2_native_rule_combo\risk_overlay_reduce_template_real
```

结果：三组均 `classification=v2_only_completed`，`v2_blockers=0`，`engine_failures=0`，`v2_native_price_frame_source=panel:auto`，loaded / skipped = `1444 / 501`，panel rows = `382946`。

| rule module | policy | intents | orders / fills / rejections | total sec | run engine sec |
| --- | --- | ---: | ---: | ---: | ---: |
| `strategies.templates.v2_rule_pyramid_add_template` | `pyramid_add` | 19803 | 24 / 24 / 73 | 34.6143 | 15.8612 |
| `strategies.templates.v2_rule_rebalance_to_target_template` | `rebalance_to_target` | 19803 | 59 / 59 / 62 | 51.0665 | 27.5848 |
| `strategies.templates.v2_rule_risk_overlay_reduce_template` | `risk_overlay_reduce` | 19803 | 22 / 22 / 20 | 35.8365 | 16.9898 |

补充 synthetic 验证：

```powershell
python tools\v2_rule_acceptance_matrix.py --rule-module strategies.templates.v2_rule_pyramid_add_template --json-out output\tools\v2_native_rule_combo\pyramid_add_template_synthetic.json
python tools\v2_rule_acceptance_matrix.py --rule-module strategies.templates.v2_rule_rebalance_to_target_template --json-out output\tools\v2_native_rule_combo\rebalance_to_target_template_synthetic.json
python tools\v2_rule_acceptance_matrix.py --rule-module strategies.templates.v2_rule_risk_overlay_reduce_template --json-out output\tools\v2_native_rule_combo\risk_overlay_reduce_template_synthetic.json
```

三条 synthetic matrix 均 `completed=9`，`total_orders=23`，`total_fills=23`，`total_rejections=3`。

新增一键组合矩阵入口：

```powershell
python tools\v2_native_rule_combo_matrix.py --json-out output\tools\v2_native_rule_combo_matrix\matrix.json --output-dir output\tools\v2_native_rule_combo_matrix\runs
```

该工具复用 `v2_real_acceptance_matrix.py`，默认固定 `strategies.templates.v2_panel_strategy_template`。第一版已验证 `pyramid_add`、`rebalance_to_target`、`risk_overlay_reduce` 三份 tracked rule template，2026-05-31 真实数据验收结果：`rule_count=3`，`completed_rule_count=3`，`failed_rule_count=0`，`case_count=3`，`total_orders=105`，`total_fills=105`，`total_rejections=155`。后续工具默认覆盖已产品化的七类 long-only portfolio family：`topn_equal_weight`、`score_weighted_topn`、`sequential_entry`、`grid_rebalance`、`pyramid_add`、`rebalance_to_target`、`risk_overlay_reduce`。

| rule module | policy | orders / fills / rejections | total sec |
| --- | --- | ---: | ---: |
| `strategies.templates.v2_rule_pyramid_add_template` | `pyramid_add` | 24 / 24 / 73 | 7.8480 |
| `strategies.templates.v2_rule_rebalance_to_target_template` | `rebalance_to_target` | 59 / 59 / 62 | 8.8897 |
| `strategies.templates.v2_rule_risk_overlay_reduce_template` | `risk_overlay_reduce` | 22 / 22 / 20 | 7.0482 |

## 2026-05-31 Signal + Rule 生成验收闭环

新增 V2 signal strategy 生成与验收入口：

```powershell
python -m ai.cli --v2-signal --name ma_volume_signal --request "MA5大于MA10，且成交量全市场排名前20%时买入；MA5跌破MA10时卖出。" --v2-signal-validation-json-out output\tools\ma_volume_signal_smoke.json
python tools\v2_signal_acceptance_matrix.py --strategy strategies.templates.v2_panel_strategy_template --json-out output\tools\v2_signal_acceptance_matrix.json
python tools\v2_strategy_rule_validation_pipeline.py --signal-strategy strategies.templates.v2_panel_strategy_template --rule-module strategies.templates.v2_rule_topn_equal_weight_template --skip-real
```

边界：

- `ai.v2_signal_generator.V2SignalGenerator` 允许 LLM 输出受限 Python signal 模块，但禁止 `class Strategy`、`trade_function`、危险导入、文件/网络访问和明显负向 `shift()`。
- `tools/v2_signal_acceptance_matrix.py` 用 synthetic panel 验证模块加载、`build_v2_signals(panel)`、事件列、side、score 与 `SignalIntent` 转换。
- `tools/v2_strategy_rule_validation_pipeline.py` 将 signal synthetic smoke、rule synthetic smoke 和可选真实 signal+rule combo 串成一个报告。
- `tools/v2_stage_perf_report.py` 从真实 matrix JSON 汇总 V2 stage timings，用于后续定位 signal 生成、行情加载与 interleaved runtime 热点。

## 完成状态

本轮实现与 V2-native + RuleProfile 组合验收完成。
