# 策略验真

本文档说明如何使用统一的策略验真入口，对当前策略模块跑一组固定 case，并生成可落盘的正式报告。

## 目标

- 用同一份协议定义多窗口、多成本压力、多执行引擎观测 case
- 将“是否可晋级到 `strategy_library.validated`”收口为显式 gate
- 输出可归档的 JSON/Markdown 双报告

## 入口

```powershell
python tools/validate_strategy.py
```

默认行为：

- `--module` 默认取当前 `config` 的 `[strategy].module`
- `--protocol` 默认取 `docs/validation/strategy_validation_protocol_template.json`
- 协议模板默认 `promotion_target=strategy_library.validated`
- 报告默认输出到 `output/strategy_validation/<run_id>_<strategy_slug>/`
- 默认协议的 full-window case 从 `20240102` 开始，和当前 Parquet panel manifest 的最早交易日对齐。

可选参数：

```powershell
python tools/validate_strategy.py `
  --module strategy_library.generated.focus_medium_frontier_i6 `
  --protocol docs/validation/strategy_validation_protocol_template.json `
  --output-root output/strategy_validation/manual_run_focus_medium_frontier_i6
```

返回码：

- `0`：所有 required case 完成，且所有 hard gate 通过
- `1`：存在 required case 失败，或存在 hard gate 未通过

## 输出结构

```text
output/strategy_validation/<run_id>_<strategy_slug>/
  protocol_resolved.json
  validation_report.json
  validation_report.md
  cases/
    base_full/
      logs/
      run_meta/
      signal_data/
      stock_data/
      trade_data/
      return_date/
      return_date_with_returns/
      net_value_unique_date/
```

说明：

- 每个 case 都使用独立输出目录，避免污染主 `output/`
- `run_meta/<case_run_id>.json` 仍是原回测主链生成的元信息
- 诊断文件仍由 `app/diagnostics_service.py` 生成

## 协议格式

协议模板见：

- `docs/validation/strategy_validation_protocol_template.json`

顶层字段：

- `version`
- `description`
- `promotion_target`
- `defaults.overrides`
- `cases`
- `gates`

### case 字段

- `name`
- `description`
- `start_time`
- `end_time`
- `gate_required`
- `overrides`

### gate 字段

- `name`
- `kind`
  - `threshold`
  - `max_relative_drop`
  - `min_fraction_pass`
  - `worst_case_threshold`
- `case`
- `path`
- `value`
- `op`：仅 `threshold` 使用
- `base_case`：仅 `max_relative_drop` 使用
- `min_fraction`：仅 `min_fraction_pass` 使用
- `level`
  - `hard`
  - `warn`
- `description`

`min_fraction_pass` 和 `worst_case_threshold` 的 `case` 支持前缀通配，例如 `wf_*`，用于 rolling
OOS / walk-forward case 组。

## 路径语义

`gate.path` 基于单个 case 的结果对象解析，常用路径示例：

- `result.cum_return`
- `result.max_drawdown`
- `result.actual_segment_trade_count`
- `result.actual_segment_win_rate`
- `diagnostics.concentration.top1_slot_profit_share`
- `diagnostics.concentration.trade_return_hhi`
- `diagnostics.multi_start.robust_score`
- `diagnostics.capacity.p95_participation_rate`
- `diagnostics.capacity.impact_cost_bps_estimate`
- `diagnostics.capacity.exposure.max_single_name_weight`

`max_relative_drop` 会用同一路径同时读取：

- 当前 `case`
- `base_case`

然后计算：

```text
max(0, (base_value - actual_value) / abs(base_value))
```

`min_fraction_pass` 会对所有匹配 case 逐个执行 `op/value`，再要求通过比例不低于
`min_fraction`。`worst_case_threshold` 会取匹配 case 中最差值：`>=`/`>` 使用最小值，
`<=`/`<` 使用最大值。

## Walk-forward 协议生成

可用工具生成 rolling OOS 协议：

```powershell
python tools/build_validation_protocol.py `
  --start 20240102 `
  --end 20260630 `
  --train-days 250 `
  --test-days 60 `
  --step-days 60 `
  --out docs/validation/generated_walk_forward.json
```

生成后继续使用统一入口：

```powershell
python tools/validate_strategy.py `
  --module strategy_library.generated.<name> `
  --protocol docs/validation/generated_walk_forward.json
```

## 默认协议说明

模板当前包含 5 个 case：

- `base_full`
- `validation_half`
- `test_half`
- `cost_stress_full`
- `broker_replay_full`

其中：

- `broker_replay_full` 仅作观测，不参与 required case 阻断
- `base_full` 开启 `multi_start`
- `cost_stress_full` 开启交易成本压力
- 容量/冲击成本 gate 目前为 `warn`，读取 `diagnostics.capacity.*`，不改变成交价格

## 报告判定

最终结论由两部分共同决定：

1. 所有 `gate_required=true` 的 case 必须成功完成
2. 所有 `level=hard` 的 gate 必须通过

`warn` gate 只进入报告，不阻断结论。

## 实现边界

当前实现已按职责拆分：

- `app/strategy_validation_service.py`
  - 保留薄 orchestration 入口，供 `tools/validate_strategy.py` 调用
- `app/strategy_validation/models.py`
  - 协议 dataclass 定义
- `app/strategy_validation/protocol.py`
  - 协议 JSON loader / serializer
- `app/strategy_validation/runner.py`
  - 单 case 执行、路径覆盖与结果序列化
- `app/strategy_validation/gates.py`
  - gate 计算与最终 verdict 汇总
- `app/strategy_validation/reporting.py`
  - JSON/Markdown 报告写盘

这样做的目的：

- `StrategyValidationService` 保持稳定入口，不再堆积协议解析、gate 计算和 Markdown 渲染细节
- 单元测试可直接覆盖协议 loader、gate 计算与报告渲染，而不必都绕过 service 私有方法
- 后续如果增加新 gate kind、报告格式或协议版本，可以优先落在子模块，而不是继续膨胀单文件 service

## 实现位置

- `app/strategy_validation_service.py`
- `app/strategy_validation/`
- `tools/validate_strategy.py`
- `docs/validation/strategy_validation_protocol_template.json`
