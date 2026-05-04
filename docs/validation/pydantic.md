# Pydantic 数据验证文档

## 概述

本文档说明如何使用项目中的 Pydantic 数据模型进行数据验证。

Pydantic 提供：
- ✅ **自动类型检查** - 拒绝无效的数据类型
- ✅ **字段验证** - 自定义验证规则（范围、关系等）
- ✅ **详细错误** - 明确指出问题所在和位置
- ✅ **类型提示** - IDE 支持，改善开发体验

---

## 运行时开关与抽样

默认关闭，可通过环境变量或 `config/config.ini` 的 `[run]` 开关开启：

```powershell
# 环境变量
$env:PYDANTIC_VALIDATE="1"
$env:PYDANTIC_VALIDATE_SAMPLE="200"  # <=0 表示全量
```

```ini
[run]
pydantic_validate = 1
pydantic_validate_sample = 200
```

说明：
- `pydantic_validate=1` 才启用校验（环境变量/ini 均支持大小写）
- `pydantic_validate_sample` 为抽样行数，减少性能开销（<=0 全量）；默认 `200`
- 默认保持 `pydantic_validate=0` 是有意的性能取舍：常规回测、批量回放与 perf smoke 不为记录级校验额外支付启动和逐行验证成本
- 推荐开启场景：新数据源接入、字段口径排查、离线审计、CI 守卫、疑难脏数据复现；不建议把它当成所有生产/大批量回测的常开开关
- `core.schema` 现只保留轻量 attrs / sort helper / `SignalSchema`；`normalize_*` DataFrame 规范化入口已迁到 `core.dataframe_schema`
- `core.validation.py` 现为按需加载：默认关闭校验时，不会在 `import core.schema` 阶段提前导入 `pydantic` 与 `core.models`；`import core.dataframe_schema` 也只会隔离加载 pandas-heavy 规范化逻辑
- 只有真正进入 `maybe_validate_signal_frame()` / `maybe_validate_price_frame()` / `maybe_validate_trade_records()` / `maybe_validate_metrics()` 且开关开启时，才会触发 Pydantic 模型加载与校验

建议启用方式：

```powershell
# 仅在当前命令临时开启，避免把性能开销扩散到其他回测
$env:PYDANTIC_VALIDATE="1"
$env:PYDANTIC_VALIDATE_SAMPLE="200"
python tests/test_offline_smoke.py
```

也可以使用审计入口临时打开校验，避免手工设置和恢复环境变量：

```powershell
python tools/data_quality_audit.py --target offline-smoke
python tools/data_quality_audit.py --target local-source --json-out output/agent_evidence/data_quality_audit_local_source.json
```

固定债务守卫组会把该类审计纳入 `audit` 步骤：

```powershell
python tools/run_curated_regression.py --group gate
```

如果需要做更严格的全量审计，可把 `PYDANTIC_VALIDATE_SAMPLE` 设为 `0` 或负数；建议优先在离线样本、目标 case 或 CI 守卫里使用，而不是直接对大批量主回测常开。

当前默认接入点（启用后自动校验）：
- `core.dataframe_schema.normalize_signal_frame()` → `SignalRecord`
- `core.dataframe_schema.normalize_price_frame()` → `PriceRecord`
- 交易记录（`build_trades_from_signals` / `maybe_validate_trade_records`）→ `TradeRecord`
- 回测指标（`backtest_results`）→ `BacktestMetrics`

补充：Pydantic 负责行记录级数据校验；运行期的轻量类型契约由普通 Python 类型承担，例如：
- `core/strategy_protocol.py:StrategyLike`：约束策略对象至少提供 `trade_function(df) -> DataFrame`
- `strategies/strategy_loader.py`：约束策略模块必须导出 `class Strategy(BaseStrategy)`，模板可通过 `strategies.factory.create_strategy_class(...)` 满足该契约
- `docs/validation/strategy_validation_protocol_template.json`：策略验真协议默认将通过 gate 的策略晋级到 `strategies.validated`，与真实目录分层保持一致
- `backtest/context.py:BacktestContext`：显式收拢 `cfg/spec/execution_policy/risk_cfg/runtime_cache/strategy`；`create_backtest_context(runtime_cache=None)` 时会自动创建最小 `RuntimeCache`
- `backtest/results.py`：`SignalArtifacts` / `SignalPipelineResult` / `PortfolioStageResult` / `PortfolioArtifacts` / `PortfolioRunResult` 等结果契约统一集中定义，并通过显式工厂构造；`PortfolioArtifacts` 顶层只保留 `merged_df + signals + topn_segments + stage`，`PortfolioRunResult.stage_timings_sec` 进一步暴露结构化阶段耗时；派生访问统一经由 `summary_df_or_none()` / `require_artifacts()` / `*_or_none()` 等显式入口，不再要求调用方从旧缓存镜像回读，也不再保留宽松 builder
- `backtest/signal/processor.py:run_signal_pipeline()`：`FAST_PIPELINE=1` 时必须显式提供 `signal_frames`；`backtest/allocation/candidates.py:load_candidate_signals()` 在快路径候补扩容场景下必须显式提供 `candidate_df`
- `backtest/portfolio_runner.py:run_portfolio_backtest_result()`：公开 runner 入口已不再接受旧缓存形参，调用方统一通过 `cfg/spec/execution_policy/risk_cfg` 与显式结果对象交互
- `projects/engine_v2/src/engine_v2/`：独立 V2 子项目当前已落地最小可运行链：`RunSpec` / `ShortBorrowRateTier` / `EngineRequest` / `RunResult`、`SignalIntent` / `TargetIntent` / `Order` / `Fill` / `OrderEvent` / `PositionLot` / `DailyLedgerSnapshot` / `OrderRejection`、legacy signal adapter、execution-aware TopN/equal-weight portfolio、reserved cash 元数据、账本可见的 `blocked_cash` / `available_cash` / `pending_proceeds` / `buying_power` / `intraday_credit_headroom` / `margin_loan` / `margin_headroom` / `maintenance_margin_requirement` / `maintenance_margin_excess` / `market_value_short`、公共 `RunSpec.sell_cash_settlement_lag` / `max_margin_loan` / `margin_interest_daily_rate` / `intraday_credit_limit` / `margin_buffer_ratio` / `long_maintenance_margin_ratio` / `short_maintenance_margin_ratio` / `house_maintenance_margin_buffer_ratio` / `short_borrow_daily_rate` / `short_borrow_rate_tiers`、shared per-bar liquidity queue、side-specific bid/ask orderbook pools、多档 orderbook depth、`ask_price` / `bid_price` 价位引用、`Order.limit_price` + `LIMIT/IOC/FOK/GTC` 最小订单语义、pending GTC cancel/replace/modify、same-day modify->replace crossover、replacement lineage active-leaf modify 语义、跨 bar priority 审计、多 bar GTC residual carry、lineage-total residual quantity ownership、cash/volume/position-limit partial fill、basic margin-loan buying power / intraday credit / margin buffer / maintenance-margin checks / house maintenance buffer / forced-liquidation workflow / maintenance-burden-ranked forced-closeout residual rejection / house-buffer trigger classification / mixed long-short forced-closeout chain、minimal long-short execution/accounting、short borrow fee accrual / collateral release / borrow-availability queueing / cross-day locate headroom / locate-recall closeout / explicit `forced_closeout_insufficient_cash` / `forced_closeout_unresolved` cases / short maintenance closeout residual branches / borrow-pricing tiers / depth-aware forced-closeout cash-gap diagnostics / execution-order-preserving same-day fill application、trade-log / diagnostics metadata passthrough 与 execution replay / `broker_report`（含 `reference_price_source` / `execution_attempt_index` / `execution_attempt_count` / `attempted_execution_dates` / `queue_sequence` / `control_action_sequence` / `depth_levels_consumed` / `lineage_path` / `target_lineage_path` / `priority_trade_date` / `control_action_kind` / `modify_revision_index` / `lineage_requested_quantity` / `lineage_remaining_quantity` / `replacement_remaining_quantity` / `closeout_candidate_rank` / `closeout_trigger_kind` / `bar_liquidity_before` / `closeout_executable_quantity_before`）、FIFO accounting、基础 analytics、53 个 baseline cases，以及 repo-local CLI shadow manifest 中的 `cash_runtime_contract` / `portfolio_runtime_contract` / `ledger_runtime_contract` / `execution_runtime_contract` / `control_runtime_contract` / `runtime_contract` / `replace_gate_contract` / `exact_order_cash_runtime_contract` / `exact_order_portfolio_runtime_contract` / `exact_order_execution_runtime_contract` / `exact_order_bridge_contract` / `exact_order_multi_order_contract` machine-readable contract sections，以及 full-suite `v2_shadow` 下的 `gate_assessment.replace_gate / adapter_gate / rollout_gate` 成熟度结论与 `adapter_gate.readiness_items` / `rollout_gate.readiness_items` checklist 进度坐标，其中 non-CLI adapter gap 已细化为 `adapter_input_contract_frozen` / `adapter_output_contract_frozen` / `adapter_consumer_boundary_frozen` / `adapter_invocation_ownership_frozen` 四条 item，而 `adapter_consumer_boundary_frozen` 现已显式冻结 `allowed_consumer_surfaces = [repo_local_cli_v2_shadow, repo_local_python_shadow_adapter, v2_internal_non_fixed_runtime_adapter]` 与 `blocked_consumer_surfaces = [main_project_cli_entrypoint, main_project_runtime_chain, default_engine_entrypoint, web_surface, ai_surface]`，`adapter_input_contract_frozen` 也已显式冻结 `input_contract_status = non_cli_request_object_frozen`、`request_object = ShadowAdapterRequest`、`request_entrypoint = engine_v2.adapters.shadow.run_shadow_adapter`、`selector_field = selector`、`engine_mode_field = engine_mode`、`output_root_field = output_root`、`supported_selectors` / `supported_engine_modes` 与 `non_cli_request_object = ShadowAdapterRequest`，`adapter_output_contract_frozen` 则已显式冻结 `output_contract_status = non_cli_result_object_frozen`、`result_object = ShadowAdapterResult`、`suite_manifest_surface = ShadowAdapterResult.suite_manifest`、`gate_assessment_surface = ShadowAdapterResult.gate_assessment`、`unexpected_diff_total_surface = ShadowAdapterResult.unexpected_diff_total`、`artifact_root_surface = ShadowAdapterResult.output_root`、`case_artifact_presence_by_engine_mode` 与 `shadow_diff_presence_by_engine_mode`，`adapter_invocation_ownership_frozen` 现也已显式冻结 `ownership_contract_status = v2_internal_adapter_orchestration_frozen`、`invocation_owner = run_shadow_adapter`、`request_validation_owner = ShadowAdapterRequest`、`case_selection_owner = run_shadow_adapter`、`output_root_owner = run_shadow_suite`、`case_output_directory_owner = run_shadow_case`、`json_persistence_owner = _write_json`、`stdout_progress_owner = main`、`unexpected_diff_exit_code_owner = main` 与 `non_cli_orchestrator = run_shadow_adapter`，`fixed_shadow_only_boundary_lifted` 现也已显式冻结 `shadow_entry_boundary = repo_local_cli_and_python_adapter`、`adapter_invocation_surface_status = v2_internal_cli_and_python_adapter_frozen`、`current_boundary_surface = repo_local_fixed_shadow_suite_plus_v2_internal_runtime_adapter`、`runtime_boundary_status = v2_internal_non_fixed_runtime_adapter_frozen`、`covered_surfaces = [repo_local_fixed_shadow_suite, repo_local_cli_v2_shadow, repo_local_python_shadow_adapter, v2_internal_non_fixed_runtime_adapter]`、`uncovered_surfaces = [production_runtime_surface, default_entrypoint_surface]`、`required_next_surface = production_runtime_surface_contract`、`fixed_case_count = 117`、`replace_gate_contract_case_count = 117`、`runtime_contract_case_count = 111`、`baseline_parity_floor_case_count = 6`、`expected_parity_case_count = 52` 与 `intentional_divergence_case_count = 65`、`non_fixed_runtime_surface_contract_frozen = ready` 与 `non_fixed_input_space = v2_internal_runtime_adapter_frozen`，而 `suite_wide_ledger_cash_policy_decided` 现也已显式冻结 `policy_decision_status = adapter_consumer_policy_accepted`、`suite_wide_cash_policy = contract_scoped_only`、`relevant_contract_selectors = [cash_runtime_contract, portfolio_runtime_contract, ledger_runtime_contract]`、`cash_runtime_contract_counts` / `portfolio_runtime_contract_counts` / `ledger_runtime_contract_counts`、`adapter_gate_policy = ready_with_ledger_cash_caveat`、`consumer_required_behavior = do_not_assert_global_ledger_cash_parity`、`intermediate_ledger_rows_status = contains_intentional_divergence_and_later_convergence` 与 `global_expected_parity_contract = not_frozen`；该子项目仍与主运行时隔离，不参与当前 Pydantic 运行时校验链
- `projects/engine_v2/src/engine_v2/adapters/runtime.py`：V2 内部已新增非固定 runtime adapter contract，`RuntimeAdapterRequest / RuntimeAdapterResult / run_runtime_adapter` 将任意 `EngineRequest -> RunResult` 调用面冻结为 adapter-facing surface；full-suite `v2_shadow` manifest 现会把 `fixed_shadow_only_boundary_lifted = ready`、`non_fixed_runtime_surface_contract_frozen = ready`、`non_fixed_input_space = v2_internal_runtime_adapter_frozen` 与 `required_next_surface = production_runtime_surface_contract` 写入 gate evidence，且当前 `adapter_gate = ready`；suite-wide `ledger.cash` 仍不是 global expected-parity contract，production/default-entrypoint surface 也仍未打开，因此 `rollout_gate` 继续保持 `not_ready`。
- `app/run_summary_service.py:RunSummaryService.print_final_summary()`：应用层摘要只接受显式 `PortfolioRunResult`
- `web/exporter.py:export_run()`：Web 导出只接受显式 `PortfolioArtifacts`，或携带 `artifacts` 的 `PortfolioRunResult`
- `app/strategy_validation_service.py` + `app/strategy_validation/`：策略验真入口与协议/执行/gate/reporting 子模块分离；协议本身仍由 `docs/validation/strategy_validation_protocol_template.json` 驱动
- `integrations/agent_runtime/runtime.py`：当前 `validate/backtest` 入口会先做 repo-local precheck；模块缺失、protocol 缺失或日期窗口无效时，会直接返回结构化 `validation_precheck_failed` / `backtest_precheck_failed`，避免先进入完整 validation/backtest 链路
- `backtest/trade_calendar.py:normalize_trade_days_index()`：runner 层统一把 `trade_days` 规范化为 `pd.DatetimeIndex`

---

## 模型列表

### 1. SignalRecord - 交易信号

**用途**: 验证单个交易信号的合法性

**字段**:
```python
from core.models import SignalRecord
from datetime import datetime

signal = SignalRecord(
    trade_date=datetime(2025, 1, 29),  # 交易日期
    stock_code="000001.SZ",             # 股票代码（必填，非空）
    direction="buy"                     # 买卖方向：buy/sell/""
)
```

**验证规则**:
- `trade_date`: 有效的日期时间
- `stock_code`: 非空字符串
- `direction`: 必须是 "buy"、"sell" 或空字符串

**错误示例**:
```python
# 错误 1: 空的 stock_code
SignalRecord(trade_date="2025-01-29", stock_code="", direction="buy")
# ValidationError: stock_code 不能为空

# 错误 2: 无效的 direction
SignalRecord(trade_date="2025-01-29", stock_code="000001.SZ", direction="hold")
# ValidationError: direction 只能是 'buy', 'sell' 或空字符串
```

---

### 2. PriceRecord - K线数据

**用途**: 验证OHLCV（开高低收量）数据的有效性

**字段**:
```python
from core.models import PriceRecord

price = PriceRecord(
    trade_date="2025-01-29",
    stock_code="000001.SZ",
    open=10.5,      # 开盘价（> 0）
    high=11.0,      # 最高价（> 0，>= low）
    low=10.2,       # 最低价（> 0）
    close=10.8      # 收盘价（> 0，在 [low, high] 之间）
)
```

**验证规则**:
- 所有价格字段必须 > 0
- `high` >= `low`
- `close` 必须在 `[low, high]` 之间
- `stock_code` 非空

**错误示例**:
```python
# 错误 1: high < low
PriceRecord(
    trade_date="2025-01-29",
    stock_code="000001.SZ",
    open=10.5, high=10.0, low=10.5, close=10.8
)
# ValidationError: high(10.0) 必须 >= low(10.5)

# 错误 2: close > high
PriceRecord(
    trade_date="2025-01-29",
    stock_code="000001.SZ",
    open=10.5, high=11.0, low=10.2, close=11.5
)
# ValidationError: close(11.5) 必须 <= high(11.0)
```

---

### 3. TradeRecord - 交易记录

**用途**: 验证完整的买入-卖出交易对

**字段**:
```python
from core.models import TradeRecord

trade = TradeRecord(
    entry_date="2025-01-10",
    entry_price=10.5,           # 买入价格（> 0）
    exit_date="2025-01-20",     # 卖出日期（>= entry_date）
    exit_price=11.0,            # 卖出价格（> 0）
    return_pct=0.0476,          # 收益率（小数形式）
    hold_days=10,               # 持仓天数（>= 0）
    entry_reason="RSI过低",     # 买入原因（可选）
    exit_reason="获利了结"      # 卖出原因（可选）
)
```

**验证规则**:
- `entry_price` > 0
- `exit_price` > 0（如果提供）
- `exit_date` >= `entry_date`（如果提供）
- `return_pct` 在合理范围 [-0.99, 10.0]
- `hold_days` >= 0

**错误示例**:
```python
# 错误 1: exit_date < entry_date
TradeRecord(
    entry_date="2025-01-20",
    entry_price=10.5,
    exit_date="2025-01-10",  # 错误：早于买入日期
    exit_price=11.0
)
# ValidationError: exit_date 必须 >= entry_date

# 错误 2: return_pct 超出合理范围
TradeRecord(
    entry_date="2025-01-10",
    entry_price=10.5,
    exit_date="2025-01-20",
    exit_price=11.0,
    return_pct=50.0  # 错误：超过 1000%（可能数据错误）
)
# ValidationError: return_pct(50.0) 超过 1000%
```

---

### 4. StrategySignalOutput - 策略输出

**用途**: 验证策略 `trade_function()` 输出的信号

**字段**:
```python
from core.models import StrategySignalOutput

output = StrategySignalOutput(
    trade_date="2025-01-29",
    stock_code="000001.SZ",
    buy_signal_raw=0.8,      # 买入信号强度 [0, 1]
    sell_signal_raw=0.2,     # 卖出信号强度 [0, 1]
    buy_signal=1,            # 买入标志 (0/1)
    sell_signal=0,           # 卖出标志 (0/1)
    direction="buy",         # 方向（可选）
    score=0.95               # 排序特征（额外字段）
)
```

**验证规则**:
- `buy_signal_raw`, `sell_signal_raw` 在 [0, 1]
- `buy_signal`, `sell_signal` 为 0 或 1
- `stock_code` 非空
- 允许额外字段（用于排序特征）

**错误示例**:
```python
# 错误: 信号强度超出范围
StrategySignalOutput(
    trade_date="2025-01-29",
    stock_code="000001.SZ",
    buy_signal_raw=1.5,  # 错误：超过 1.0
    sell_signal_raw=0.2,
    buy_signal=1,
    sell_signal=0
)
# ValidationError: 信号强度必须在 [0, 1] 范围
```

---

### 5. BacktestMetrics - 回测指标

**用途**: 验证回测性能指标的合理性

**字段**:
```python
from core.models import BacktestMetrics

metrics = BacktestMetrics(
    cumulative_return=0.5,          # 累计收益率 50%
    max_drawdown=-0.25,             # 最大回撤 -25%
    annualized_return=0.4,          # 年化收益率 40%（可选）
    annualized_volatility=0.2,      # 年化波动率 20%（可选）
    sharpe_ratio=1.5,               # 夏普比率（可选）
    win_rate=0.55,                  # 胜率 55%（可选）
    trade_count=45,                 # 交易次数
    final_net_value=1.5             # 最终净值
)
```

**验证规则**:
- `win_rate`（如果提供）必须在 [0, 1]
- `trade_count` >= 0
- 允许 None 值（对于未计算的指标）

**错误示例**:
```python
# 错误: win_rate 超出范围
BacktestMetrics(
    cumulative_return=0.5,
    max_drawdown=-0.25,
    win_rate=1.5  # 错误：超过 1.0
)
# ValidationError: win_rate 必须在 [0, 1] 范围
```

---

### 6. RiskControlConfig - 风控配置

**用途**: 验证风控参数的合理性和一致性

**字段**:
```python
from core.models import RiskControlConfig

config = RiskControlConfig(
    warn_drawdown=0.1,      # 预警回撤 10%（>= 0, <= 1）
    danger_drawdown=0.2,    # 危险回撤 20%（> warn）
    lock_drawdown=0.3       # 锁定回撤 30%（> danger）
)
```

**验证规则**:
- 所有值在 [0, 1] 范围
- `danger_drawdown` > `warn_drawdown`
- `lock_drawdown` > `danger_drawdown`

**错误示例**:
```python
# 错误: danger 不大于 warn
RiskControlConfig(
    warn_drawdown=0.2,
    danger_drawdown=0.2,  # 错误：应该 > warn
    lock_drawdown=0.3
)
# ValidationError: danger_drawdown 必须 > warn_drawdown
```

---

## 使用场景

### 场景 1: 验证 DataFrame 中的信号数据

**旧方式**（手动验证）:
```python
def validate_signals(df):
    if "trade_date" not in df.columns:
        raise ValueError("缺少 trade_date 列")
    if "stock_code" not in df.columns:
        raise ValueError("缺少 stock_code 列")
    # ... 更多手动验证
```

**新方式**（使用 Pydantic）:
```python
from core.models import SignalRecord
import pandas as pd

def validate_signals(df):
    """使用 Pydantic 验证信号数据"""
    records = []
    for _, row in df.iterrows():
        # Pydantic 自动类型转换和验证
        record = SignalRecord(**row.to_dict())
        records.append(record)
    return records
```

### 场景 2: 构建和验证回测结果

**使用 Pydantic**:
```python
from core.models import BacktestMetrics

# 构建指标对象
metrics = BacktestMetrics(
    cumulative_return=0.5,
    max_drawdown=-0.25,
    sharpe_ratio=1.5,
    trade_count=45
)

# 自动转换为 JSON（用于保存）
metrics_json = metrics.model_dump_json()

# 从 JSON 恢复（带自动验证）
metrics_restored = BacktestMetrics.model_validate_json(metrics_json)
```

### 场景 3: API 边界验证

**使用 Pydantic**:
```python
from core.models import PriceRecord

def process_price_data(price_dict):
    """API 入口 - 验证所有输入数据"""
    try:
        price = PriceRecord(**price_dict)
        # 数据已验证，可以放心使用
        return calculate_returns(price)
    except ValidationError as e:
        # 捕获验证错误，返回用户友好的错误信息
        return {"error": str(e), "details": e.errors()}
```

**Web 策略库 V2 API envelope**:

`web/api_models.py` 为新增的 Web V2 分析接口提供轻量 Pydantic 边界模型：

- `ApiEnvelope`: 固定 `{ ok, data, error, meta }` 顶层结构
- `ApiError`: 固定 `{ code, message, detail }` 错误结构
- 当前覆盖 `GET /api/v2/library/<name>/analysis`、`/market_states`、`/review` 与 `GET /api/v2/compare`
- 旧版 `/api/library/*` 仍保持兼容，不强制改造为 envelope，避免破坏现有前端和脚本调用

---

## 迁移指南

### 步骤 1: 了解现有验证逻辑

查看 `core/dataframe_schema.py` 中的现有验证：
```python
def normalize_signal_frame(df):
    # 手动验证代码...
    if (out["stock_code"] == "").any():
        raise ValueError("stock_code empty")
```

### 步骤 2: 识别对应的 Pydantic 模型

| 旧函数 | 新模型 |
|------|-------|
| `normalize_signal_frame()` | `SignalRecord` |
| `normalize_price_frame()` | `PriceRecord` |
| `normalize_trade_output()` | `StrategySignalOutput` |

### 步骤 3: 在代码中使用新模型

```python
# 旧方式
from core.dataframe_schema import normalize_signal_frame
df = normalize_signal_frame(raw_df)

# 新方式（逐行验证）
from core.models import SignalRecord
signals = [SignalRecord(**row) for _, row in raw_df.iterrows()]
```

### 步骤 4: 选择性迁移

建议遵循当前边界：
1. 轻量 schema attrs / sort contract 放在 `core.schema`
2. `normalize_*` DataFrame 规范化统一从 `core.dataframe_schema` 导入
3. API 边界或记录级验证统一使用 `core.models` + `core.validation`

---

## 最佳实践

### ✅ 推荐做法

1. **在 API 边界验证**
   ```python
   # 在函数入口验证外部输入
   def backtest_one_stock(df, strategy):
       price = PriceRecord(**df.iloc[0].to_dict())
       # 之后可以信任数据
   ```

2. **使用抽样验证避免性能问题**
   ```python
   # 仅校验首尾样本，降低成本
   $env:PYDANTIC_VALIDATE_SAMPLE="200"
   ```

3. **使用模型的序列化**
   ```python
   # 保存为 JSON
   json_str = metrics.model_dump_json()

   # 从 JSON 恢复（带验证）
   metrics = BacktestMetrics.model_validate_json(json_str)
   ```

4. **链式验证（多个模型）**
   ```python
   trade = TradeRecord(
       entry_date="2025-01-10",
       entry_price=10.5,
       exit_date="2025-01-20",
       exit_price=11.0
   )
   # 所有字段关系已验证
   ```

### ❌ 避免做法

1. **不要在紧密循环中过度验证**
   ```python
   # 不好: 对 10000 行数据逐行验证
   for row in huge_df.iterrows():
       record = SignalRecord(**row)  # 性能问题

   # 更好: 批量验证或分页验证
   for chunk in df.groupby(chunk_size):
       records = [SignalRecord(**r) for r in chunk]
   ```

2. **不要关闭验证**
   ```python
   # 不好: 跳过验证
   record = SignalRecord.model_validate(data, from_attributes=True)

   # 推荐: 始终验证
   record = SignalRecord(**data)
   ```

---

## 常见问题

### Q: Pydantic 会减缓性能吗？

A: Pydantic V2 使用 Rust 后端，性能很好。主要开销在：
- 类型检查（通常 <1ms 每条记录）
- 自定义验证函数

建议：
- 在 API 边界验证一次
- 不在紧密循环中重复验证
- 使用 `model_validate` 跳过某些检查（仅在必要时）

### Q: 如何处理 NaN 和 None？

A: Pydantic 支持 `Optional` 字段：
```python
from typing import Optional

class TradeRecord(BaseModel):
    exit_date: Optional[datetime] = None  # 允许 None
    exit_price: Optional[float] = None
```

### Q: 如何添加自定义验证？

A: 使用 `@field_validator` 装饰器：
```python
from pydantic import field_validator

class MyModel(BaseModel):
    value: float

    @field_validator('value')
    @classmethod
    def check_positive(cls, v):
        if v < 0:
            raise ValueError('must be positive')
        return v
```

### Q: 如何将 DataFrame 转换为模型列表？

A: 使用列表推导式或 `apply`：
```python
# 方式 1: 列表推导式
records = [SignalRecord(**row) for _, row in df.iterrows()]

# 方式 2: apply（更快）
records = df.apply(lambda row: SignalRecord(**row), axis=1).tolist()

# 方式 3: 直接字典列表
records = [SignalRecord(**d) for d in df.to_dict('records')]
```

---

## 相关文件

- `core/models.py` - Pydantic 模型定义
- `core/validation.py` - 校验开关与抽样逻辑
- `core/schema.py` - 轻量 schema attrs / sort contract
- `core/dataframe_schema.py` - `normalize_*` DataFrame 规范化入口
- `docs/validation/strategy_validation.md` - 策略验真入口与协议说明
- `docs/validation/strategy_validation_protocol_template.json` - 默认策略验真协议模板
- `docs/archive/IMPROVEMENTS_SUMMARY.md` - Task #10 完成说明

---

**文档版本**: 1.4
**最后更新**: 2026-04-03
**维护者**: Codex

