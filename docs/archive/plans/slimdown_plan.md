# 代码精简计划

基于逐文件审计，按优先级分为 4 个阶段。每阶段独立可交付、可测试。

---

## Phase 0: 删除死代码（零风险，立即执行）

无需修改任何调用方，纯删除。

| # | 操作 | 文件 | 行数 | 说明 |
|---|------|------|------|------|
| 0.1 | 删除文件 | `backtest/broker/market.py` | 50 | 零 import，从未使用 |
| 0.2 | 删除文件 | `backtest/engine.py` | 44 | 纯转发壳，`__init__.py` 已 lazy import 同名函数 |
| 0.3 | 删除函数 | `core/normalizers.py` 的 `is_buy_signal` / `is_sell_signal` / `is_empty_value` | ~40 | 零 import |
| 0.4 | 删除函数 | `indicators/indicator_utils.py` 的 `compute_ADX` / `compute_KDJ` / `compute_momentum` / `compute_OBV` / `compute_volatility` / `compute_williams_r` | ~48 | 零 import |
| 0.5 | 删除文件 | `core/data_utils.py` | 27 | 仅 1 处使用 `assert_sorted_unique_index`，内联到 `engine_metrics.py` |

**验证**: `pytest` 全绿 + `grep -rn` 确认无残留引用。

**节省**: ~209 行

---

## Phase 1: 消除空壳层（低风险，机械替换）

把只做转发的中间层内联到调用方。

### 1.1 app/ Service 扁平化

**现状** (7 个 Service 类, ~870 行):
```
BacktestApplication → BacktestSessionService
  → RuntimeBootstrapService
  → BacktestExecutionService → run_portfolio_backtest_result()
  → ArtifactExportService
  → RunSummaryService
  → BacktestDiagnosticsService
```

**目标** (2 个模块, ~500 行):
```
app/
  __init__.py          # run_application()
  session.py           # run_backtest_session() — 合并 bootstrap + execution + summary
  runtime.py           # RuntimeContext dataclass（保留）
  console.py           # WarningCollector（保留）
  diagnostics.py       # 诊断逻辑（保留，从 Service 改为函数）
  artifacts.py         # write_metadata 函数（从 Service 改为函数）
  strategy_validation_service.py  # 保留（独立工具）
```

具体操作：
- 删除 `application.py` (22行) — `run_application()` 移到 `__init__.py`
- 删除 `backtest_execution_service.py` (47行) — try/except 内联到 session
- 删除 `runtime_bootstrap_service.py` (191行) — 拆为函数放入 session.py
- 删除 `run_summary_service.py` (121行) — 改为 `print_summary()` 函数放入 session.py
- `artifact_export_service.py` → `artifacts.py`，Service 类改为模块级函数
- `diagnostics_service.py` → `diagnostics.py`，Service 类改为模块级函数
- **调用方变更**: `web/library.py`, `web/backtest_runner.py` 改 import 路径

**节省**: ~370 行 + 认知负担大幅降低

### 1.2 backtest/ 引擎层扁平化

**现状**:
```
engine.py (44行, 纯转发) → 删除（Phase 0.2 已删）
engine_batch.py (832行)
  → engine_one_stock.py (297行)
    → engine_helpers.py (494行)
```

**操作**:
- `engine_helpers.py` 的核心函数内联到 `engine_one_stock.py`
  - `_read_price_df()` (50行) → 移入 engine_one_stock
  - `_apply_trade_func_and_state_machine()` (80行) → 移入 engine_one_stock
  - 剩余 helpers 如 `_resolve_trade_window` 保留在 engine_helpers（瘦身为 ~200 行工具函数）
- 更新 `backtest/__init__.py` lazy import，去掉对已删 `engine.py` 的引用

**节省**: ~200 行 + 少 1 层间接调用

### 1.3 backtest/ Runner 类 → 函数

**现状**:
```
portfolio_runner.py 包含:
  - PortfolioBacktestRunner 类 (310行)
  - run_portfolio_backtest() 函数 (32行)
  - run_portfolio_backtest_result() 函数 (43行)
signal_pipeline_runner.py (150行, 仅被 portfolio_runner 调用)
portfolio_stage_runner.py (106行, 仅被 portfolio_runner 调用)
```

**操作**:
- `signal_pipeline_runner.py` 内联到 `portfolio_runner.py`（只有 1 个调用方）
- `portfolio_stage_runner.py` 内联到 `portfolio_runner.py`（只有 1 个调用方）
- `PortfolioBacktestRunner` 类 → 保留但简化（去掉存储冗余属性）
- 删除 `signal_pipeline_runner.py` 和 `portfolio_stage_runner.py` 两个文件

**节省**: ~150 行 + 少 2 个文件

### 1.4 strategies/ 加载层合并

**现状**:
```
strategy_loader.py (65行) → import_strategy_module (from module_resolver)
module_resolver.py (67行) → import_strategy_module() 实现
```

**操作**:
- `module_resolver.py` 的 `import_strategy_module()` 移入 `strategy_loader.py` 作为私有函数
- 删除 `module_resolver.py`

**节省**: ~30 行 + 少 1 个文件

### 1.5 core/pipeline_io.py 内联

**现状**: 9 行，2 个函数 (`is_fast_pipeline` / `should_write_outputs`)，9 个调用方。

**操作**:
- 所有调用方改为 `cfg.run.fast_pipeline` / `not cfg.run.fast_pipeline`
- 删除 `core/pipeline_io.py`

**节省**: 9 行 + 少 1 个文件 + 少 9 处 import

---

## Phase 2: 消除重复（中等风险，需仔细测试）

### 2.1 统一 `_parse_bool` / `_parse_int`

**现状**: 3 处重复实现
- `core/validation.py:25-45`
- `core/config_validator.py:16-21`
- `core/strategy_spec.py` 的 `_require_bool`

**操作**:
- 在 `config/parsing.py`（已有）中确保 `parse_bool` / `parse_int` 是权威实现
- 其余 3 处改为 `from config.parsing import parse_bool, parse_int`

**节省**: ~40 行

### 2.2 日志系统整合

**现状**: 3 套日志并存
- `core/tag_logger.py` (50行) — tag_print 写文件
- `core/logging_utils.py` (70行) — log_info/log_warn/log_error 路由
- `core/run_logger.py` (32行) — get_run_logger 创建 FileHandler

**操作**:
- `tag_logger.py` 内联到 `logging_utils.py`（两者是调用关系，tag_logger 只被 logging_utils 使用）
- `run_logger.py` 保留（职责不同：创建 logger 实例 vs 输出路由）
- 删除 `core/tag_logger.py`

**节省**: ~50 行 + 少 1 个文件

### 2.3 DataFrame 规范化归口

**现状**: 4 个文件做类似的 DataFrame 规范化
- `core/schema.py` (252行) — normalize_signal_frame / normalize_price_frame
- `core/dataframe_utils.py` (76行) — normalize_columns / parse_trade_date
- `core/normalizers.py` (155行) — normalize_direction / dedup 等
- `core/data_utils.py` (27行) — Phase 0 已删

**操作**:
- `dataframe_utils.py` 的 4 个函数移入 `schema.py`（都是 DataFrame 契约检查）
- 删除 `core/dataframe_utils.py`
- `normalizers.py` 保留（方向/值级别规范化，与 DataFrame 级别不同）

**节省**: ~76 行 + 少 1 个文件

---

## Phase 3: 结构精简（较高风险，可选）

### 3.1 config/sections.py 声明化

**现状**: 550+ 行，12 个 `build_*()` 函数，每个都是 "读 env → parse → 构造 dataclass" 的重复模式。

**操作**: 用声明式 schema 替代：
```python
_SECTION_SCHEMA = {
    "mysql": (MysqlConfig, {
        "host":    ("MYSQL_HOST",    str,   "localhost"),
        "port":    ("MYSQL_PORT",    int,   3306),
        "charset": ("MYSQL_CHARSET", str,   "utf8mb4"),
        ...
    }),
    ...
}

def build_section(name, ini_data, env_data):
    cls, fields = _SECTION_SCHEMA[name]
    kwargs = {}
    for field_name, (env_key, type_fn, default) in fields.items():
        raw = env_data.get(env_key) or ini_data.get(field_name, default)
        kwargs[field_name] = type_fn(raw) if raw is not None else default
    return cls(**kwargs)
```

**节省**: ~350 行（550 → ~200）

### 3.2 run_metadata.py 瘦身

**现状**: 542 行。其中 ~200 行是 `_config_snapshot()` 手动序列化每个 config 字段。

**操作**:
- `_config_snapshot()` 改为 `dataclasses.asdict(cfg)` + 敏感字段过滤（~10 行替代 ~130 行）
- `_build_data_manifest()` 改为 lazy 可选（非默认执行），省 ~70 行
- `env_keys` 列表（~60 行）改为从 config 定义自动推导

**节省**: ~200 行

### 3.3 core/ 微文件合并

| 待合并文件 | 行数 | 合并目标 | 理由 |
|------------|------|----------|------|
| `core/timing.py` | 27 | `core/logging_utils.py` | 仅 3 处使用，语义相近 |
| `core/plotly_renderer.py` | 35 | `backtest/netvalue/plot.py` | 唯一有意义的消费者 |
| `core/output_utils.py` | ~30 | `app/session.py` | 仅 1 处使用 (clear_output_files) |

**节省**: ~90 行 + 少 3 个文件

### 3.4 backtest/ 微文件合并

| 待合并文件 | 行数 | 合并目标 | 理由 |
|------------|------|----------|------|
| `backtest/metrics.py` | 22 | `backtest/run_result.py` | 单函数，仅被 run_result 和 diagnostics 使用 |
| `backtest/portfolio_stage.py` | 25 | `backtest/run_result.py` | 单 dataclass |
| `broker/order.py` | 45 | `broker/engine.py` | 3 个小 dataclass |
| `broker/result.py` | 18 | `broker/runner.py` | 1 个 dataclass |
| `netvalue/result.py` | 22 | `netvalue/merge.py` | 1 个 dataclass |

**节省**: ~130 行 + 少 5 个文件

---

## 汇总

| 阶段 | 删减行数 | 删减文件数 | 风险 | 前置依赖 |
|------|----------|-----------|------|----------|
| Phase 0 | ~209 | 3 文件 + 函数裁剪 | 零 | 无 |
| Phase 1 | ~760 | 7 文件 | 低 | Phase 0 |
| Phase 2 | ~166 | 3 文件 | 中 | Phase 1 |
| Phase 3 | ~770 | 8 文件 | 较高 | Phase 2 |
| **合计** | **~1,900** | **~21 个文件** | | |

核心引擎从 ~20,800 行 / ~107 文件 → ~18,900 行 / ~86 文件。

---

## 执行原则

1. **每个子步骤单独 commit**，commit message 说明删了什么、为什么安全
2. **每步后跑 `pytest`**，确保不 break
3. **Phase 0 和 Phase 1 优先**：收益最大、风险最低
4. **Phase 3 可选**：如果 Phase 0-2 后感觉够精简了，Phase 3 可以不做
5. **不动 broker/ 子包**（除了删 market.py）：它是可选功能，不影响主管线
6. **不动 web/ 和 ai/**：独立模块，与核心引擎解耦
