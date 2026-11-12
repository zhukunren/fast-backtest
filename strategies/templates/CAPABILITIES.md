# 完整能力目录

Status: generated canonical capability index

本页由能力注册表生成，不手工维护第二份清单。目录顺序不代表方法偏好或搜索顺序；
已定义的 schema 不一定由当前引擎执行，也不证明输入已经提供。按固定任务条件查询实际状态。
共同作者规则见 [CONTRACT](CONTRACT.md)，默认流程见 [README](README.md)。

```powershell
python tools/codex_strategy.py contract --portfolio-engine <fixed_engine> --run-mode <fixed_mode> --capability <id> --json
python tools/codex_strategy.py contract --start-time <yyyymmdd> --end-time <yyyymmdd> --portfolio-engine <fixed_engine> --run-mode <fixed_mode> --compose <id1,id2> --json
```

声明原始输入依赖时可重复添加 `--input-field <field>`。普通修改无需重复发现能力。
Web 使用同源的 `get_capability` / `explain_composition`；详细参数由运行时公开合同提供。

| 能力 ID | 用途 | 接入阶段 | 按需详情 | 独立参考模板 |
| --- | --- | --- | --- | --- |
| `board_membership` | Restrict new-buy candidates to explicit board constituents. | `signal_filters` | [详情](reference/timing_risk.md) | [requires_market_inputs](examples/capabilities/board_membership.py) |
| `board_timing` | Filter new buys with a causal signal built from explicit board indices. | `signal_filters` | [详情](reference/timing_risk.md) | [requires_market_inputs](examples/capabilities/board_timing.py) |
| `cross_section` | Compute declared ranks, aggregates, normalization and OLS/WLS neutralization in one date-scoped FeatureGraph stage. | `cross_section` | [详情](reference/cross_section.md) | [executable_panel](examples/capabilities/cross_section.py) |
| `drawdown_risk` | Enable engine-owned drawdown-based scaling for new positions. | `portfolio_risk` | [详情](reference/timing_risk.md) | [executable_panel](examples/capabilities/drawdown_risk.py) |
| `extra_price_columns` | Request optional source columns in addition to the base daily price frame. | `data_load` | [详情](reference/data.md) | [executable_panel](examples/capabilities/extra_price_columns.py) |
| `index_timing` | Filter new buys with a causal index-level timing signal. | `signal_filters` | [详情](reference/timing_risk.md) | [requires_market_inputs](examples/capabilities/index_timing.py) |
| `nav_risk` | Enable engine-owned NAV-level scaling for new positions. | `portfolio_risk` | [详情](reference/timing_risk.md) | [executable_panel](examples/capabilities/nav_risk.py) |
| `panel_features` | Build causal aligned features, including custom cross-sections under feature_scope=cross_section. | `panel_features` | [详情](CONTRACT.md) | [executable_panel](examples/capabilities/panel_features.py) |
| `panel_signals` | Generate raw signal intent on a full panel as aligned raw boolean arrays. | `panel_signals` | [详情](CONTRACT.md) | [executable_panel](examples/capabilities/panel_signals.py) |
| `point_in_time_data` | Join auxiliary observations only after their declared availability date. | `point_in_time_data` | [详情](reference/data.md) | [schema_only](examples/capabilities/point_in_time_data.py) |
| `portfolio_construction` | Declare rebalance, cash, concentration, normalization, and turnover policy. | `portfolio_construction` | [详情](reference/target_weight.md) | [executable_panel](examples/capabilities/portfolio_construction.py) |
| `position_policy` | Declare holding-period, stop, take-profit, trailing, and cooldown rules. | `position_policy` | [详情](reference/target_weight.md) | [schema_only](examples/capabilities/position_policy.py) |
| `reference_series` | Align declared benchmark, index, macro, or asset series by availability date. | `reference_series_injection` | [详情](reference/data.md) | [schema_only](examples/capabilities/reference_series.py) |
| `research_contract` | Record a falsifiable hypothesis, data assumptions, regimes, and an IS/OOS plan. | `authoring_metadata` | [详情](reference/validation.md) | [explicit_validation_metadata](examples/capabilities/research_contract.py) |
| `target_weight_decision` | Own absolute per-symbol target weights from a close decision on the full daily panel; the target_weight engine executes them at the next open for a curve or actual-ledger assess run. | `portfolio_construction` | [详情](reference/target_weight.md) | [executable_panel](examples/capabilities/target_weight_decision.py) |
| `time_series_rules` | Build causal stock-local grouped or full-panel features and signals according to the selected authoring profile. | `panel_features` | [详情](CONTRACT.md) | [executable_panel](examples/capabilities/time_series_rules.py) |
| `typed_parameters` | Declare validated defaults, bounds, choices, and reproducible runtime overrides. | `parameter_resolution` | [详情](reference/parameters.md) | [executable_panel](examples/capabilities/typed_parameters.py) |

阶段列表示普通接口的接入位置；实际模式、依赖和计划拓扑以任务合同及 `compile` 解释为准。
自定义因果时序、截面和市场状态公式可通过现有 feature hooks 实现，不受目录中内置操作限制。
涉及新的数据 provider 或执行语义时，必须核对真实运行能力；不能用占位声明代替实际接线。
独立模板为 REFERENCE_ONLY；schema_only 不表示标准 session 可执行，requires_market_inputs 需要实际市场输入。
contract --capability 同源返回 example.source、输入要求与执行形状；示例数值须服从当前固定任务。
组合接线见 [复杂信号策略](examples/complex_signal_example.py)、[复杂目标权重](examples/complex_target_weight_example.py)
及 [完整复杂闭环](reference/complex_iteration.md)。

## 维护

修改能力注册表或详情路由后重新生成本页。作者门禁会比较生成结果并检查链接和能力 ID。

```powershell
python -c "from pathlib import Path; from strategies.authoring.documentation import render_capability_catalog; Path('strategies/templates/CAPABILITIES.md').write_text(render_capability_catalog(), encoding='utf-8')"
```

独立能力模板由同一脚手架组件生成，更新生成器后执行：

```powershell
python -c "from pathlib import Path; from strategies.authoring.capability_examples import write_capability_examples; write_capability_examples(Path('strategies/templates/examples/capabilities'))"
python -m ruff format strategies/templates/examples/capabilities
```
