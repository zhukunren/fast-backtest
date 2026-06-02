# Engine V2 Root Rule Template Entrypoint Implementation (2026-05-21)

**文档状态**: completed

## 目标

根项目 V2 入口支持显式加载单文件回测规则模板，让 Codex/template authoring 可以在受约束的 `RuleProfileSpec` 内生成交易/回测规则，再由 V2 编译器落地为 runtime policy。

该入口只负责“有信号之后如何交易”，不负责生成信号。

## 边界

- 信号处理、选股、择时仍由 `STRATEGY_MODULE` 指向的策略文件负责。
- V2 规则模板只允许提供 `build_rule_profile()`、`RuleProfile` 或 `RULE_PROFILE`。
- 模板文件不能定义 `trade_function`、`STRATEGY_META`、`Strategy` 或 `generate_intents`。
- 默认不启用自定义规则模板；`run.v2_rule_module` 为空时，`app/engine_v2_session_runner.py` 保持原有配置驱动的默认 V2 行为。

## 使用方式

在 `[run]` 中配置：

```ini
v2_rule_module = strategies.templates.v2_rule_template
```

或使用环境变量：

```powershell
$env:V2_RULE_MODULE = "strategies.templates.v2_rule_template"
```

也可以填写仓库内 `.py` 路径，例如：

```ini
v2_rule_module = strategies/templates/v2_rule_template.py
```

## 实现

- `app/engine_v2_rule_loader.py`：加载模块名或仓库内单文件路径，拒绝把策略文件误当 V2 规则模板。
- `app/engine_v2_session_runner.py`：当 `run.v2_rule_module` 非空时，加载 `RuleProfileSpec`，调用 `compile_rule_profile()`，并把编译后的 `portfolio_policy`、`execution_policy`、`accounting_policy` 与 `run_spec_overrides` 接入原生 `EngineRequest`。
- `strategies/templates/v2_rule_template.py`：面向模板 authoring 的单文件模板，注释说明元信息、portfolio、execution、tradability、费用、结算、融资、融券、流动性、审计与兼容字段的作用和约束。
- `config/config.ini` / `RunConfig`：新增 `v2_rule_module`，环境变量为 `V2_RULE_MODULE`。

## 当前限制

- 根项目 native runner 当前只允许编译出可用 `portfolio_policy` 的模板进入执行。
- `long_short` 的 execution/accounting 已在 V2 内部具备基础能力，但根项目 native runner 的 long-short portfolio policy 尚未产品化；因此 long-short 模板会被明确拒绝，而不是静默降级。
- draft-only family 仍由 `RuleProfileSpec` 校验层识别，但 production runtime 只执行已产品化的 long-only family：`topn_equal_weight`、`score_weighted_topn`、`sequential_entry`、`grid_rebalance`、`pyramid_add`、`rebalance_to_target`、`risk_overlay_reduce`。

## 验证

```powershell
python -m pytest tests/test_config_sections.py tests/test_config_overrides.py tests/test_engine_v2_rule_loader.py tests/test_engine_v2_session_runner.py -q
```

当前定向结果：`41 passed`。
