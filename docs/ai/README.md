"""
AI策略Agent 使用指南

这是一个完整的AI驱动策略生成和优化系统。

重要: 2025年重构 - 模块现已分为核心引擎和可选基础设施
历史架构说明见: archive/AI_ARCHITECTURE.md
"""

# AI Strategy Agent - Complete Implementation Guide

## 状态更新（2026-04-22）

- 当前项目的 agent 化主方向已调整为 `Codex-native`，详细规划见 `docs/ai/CODEX_NATIVE_ROADMAP_2026-04-22.md`。
- `ai/` 目录后续更适合作为“可复用工具库 + 历史实现参考”，而不是项目未来唯一主策略编排入口。
- 仓库瘦身边界见 `docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md`；AI 相关新增能力优先进入 `docs/agent/` 或 `integrations/agent_runtime/` 的当前索引，不再扩写根 README。
- 如果你要规划后续 agent 化演进，建议阅读顺序为：
  1. `docs/agent/README.md`
  2. `docs/agent/CHANGE_WORKFLOW_RULE_2026-04-22.md`
  3. `docs/agent/RUNBOOK.md`
  4. `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`
  5. `docs/ai/CODEX_NATIVE_ROADMAP_2026-04-22.md`
  6. `integrations/agent_runtime/README.md`
  7. `integrations/openclaw/README.md`
  8. `docs/handbook.md`
  9. 本文档

---

## 📋 快速导航

**新用户请先阅读**: [CODEX_NATIVE_ROADMAP_2026-04-22.md](CODEX_NATIVE_ROADMAP_2026-04-22.md) - 当前 agent 化方向；历史 AI 架构说明在 [archive/AI_ARCHITECTURE.md](archive/AI_ARCHITECTURE.md)

### 核心功能 (推荐使用)
- **IterationEngine** - 自动优化循环
- **StrategyGenerator** - 策略代码生成
- **BacktestExecutor** - 回测执行
- **MetricsAnalyzer** - 性能指标计算
- **QwenClient** - Qwen API通信
- **ConstraintParser** - 约束条件解析

### 可选基础设施 (Web/CLI)
- **web_server.py** - Flask Web服务器 (可选)
- **cli.py** - 命令行工具 (可选)
- **logger.py** - 日志系统 (可选)

---

## Overview

AI Strategy Agent is a complete system for automated strategy generation and iterative optimization using natural language inputs and Qwen AI API.

### Architecture

```
User Request (Natural Language)
    ↓
ConstraintParser → Extract metrics & targets
    ↓
IterationEngine (Loop):
    ├─ StrategyGenerator → Generate Python code via Qwen
    ├─ Validate syntax
    ├─ Static structure check (BaseStrategy / STRATEGY_META / trade_function)
    ├─ BacktestExecutor → Run backtest on existing system
    ├─ MetricsAnalyzer → Calculate 13+ metrics
    ├─ Quality gates (min trades / min days)
    └─ Check constraints:
        ✓ Success → Save & optionally promote to builtin
        ✗ Failure → Provide feedback, iterate
```

## Modules

### 1. ai/qwen_client.py
**Purpose**: Qwen API client using OpenAI-compatible format

```python
from ai import QwenClient
from config import get_config

cfg = get_config()
client = QwenClient(
    api_key=cfg.ai.api_key,
    model=cfg.ai.model,
    base_url=cfg.ai.base_url,
)

response = client.chat(
    messages=[{"role": "user", "content": "Hello"}],
    temperature=0.2,
    max_tokens=2500,
)
```

### 2. ai/constraint_parser.py
**Purpose**: Parse natural language constraints into structured format

```python
from ai import ConstraintParser

parser = ConstraintParser()
constraints = parser.parse("收益率>50%,回撤<15%,夏普比率>=2")

for c in constraints:
    print(f"{c.metric} {c.op} {c.value}")
    # Output:
    # cum_return > 0.5
    # max_drawdown < 0.15
    # sharpe_ratio >= 2.0
```

**Supported Metrics**:
- `cum_return`: 累计收益率 / 收益率
- `max_drawdown`: 最大回撤 / 回撤
- `sharpe_ratio`: 夏普比率
- `win_rate`: 胜率

**Supported Operators**: `>=`, `>`, `<=`, `<` (with Chinese alternatives)

### 3. ai/strategy_generator.py
**Purpose**: Generate strategy code using Qwen AI

```python
from ai import StrategyGenerator, QwenClient
from config import get_config

cfg = get_config()
client = QwenClient(api_key=cfg.ai.api_key, model=cfg.ai.model, base_url=cfg.ai.base_url)
gen = StrategyGenerator(client, Path("strategies/templates/template.py"))

code = gen.generate(
    request="创建双均线策略",
    constraints=[...],
    iteration=1,
)
```

### 4. ai/backtest_executor.py
**Purpose**: Execute backtests on generated strategies

```python
from ai import BacktestExecutor

executor = BacktestExecutor()
merged_df = executor.run(
    strategy_path=Path("ai_strategy.py"),
    start_time="20240101",
    end_time="20251231",
)
```

### 5. ai/metrics_analyzer.py
**Purpose**: Calculate comprehensive backtest metrics

```python
from ai import MetricsAnalyzer

analyzer = MetricsAnalyzer()
metrics = analyzer.compute(merged_df)

# Returns dict with 13 metrics:
# - cum_return, max_drawdown, final_net_value
# - annualized_return, annualized_volatility
# - sharpe_ratio, sortino_ratio, calmar_ratio
# - win_rate, profit_loss_ratio, avg_daily_return, num_days
```

### 6. ai/iteration_engine.py
**Purpose**: Main orchestrator for iterative optimization

```python
from ai import IterationEngine, QwenClient
from config import get_config

cfg = get_config()
client = QwenClient(...)
engine = IterationEngine(client, Path("strategies/templates/template.py"), Path("output/ai_runs"))

result = engine.run(
    request="创建策略，收益率>50%，回撤<15%",
    constraints=[...],
    max_iters=5,
    start_time="20240101",
    end_time="20251231",
    name_hint="my_strategy",
)

if result.success:
    print(f"Success! Strategy saved: {result.final_strategy_path}")
    print(f"Metrics: {result.best_metrics}")
else:
    print(f"Failed after {len(result.iterations)} iterations")
    print(f"Best so far (iter {result.best_iteration}): {result.best_metrics}")
```

### 7. ai/cli.py
**Purpose**: Command-line interface

## Usage Examples

### Basic Usage

```bash
# Simple strategy request
python -m ai.cli --request "收益率>30%" --name "test1" --max-iters 3

# With constraints
python -m ai.cli \
  --request "双均线策略，收益率>50%，回撤<15%" \
  --name "dual_ma" \
  --max-iters 5 \
  --start-time 20240101 \
  --end-time 20251231
```

### Advanced Usage

```bash
# With promotion to builtin
python -m ai.cli \
  --request "MACD+RSI组合，收益率>40%，夏普比率>=1.5" \
  --name "macd_rsi" \
  --max-iters 8 \
  --promote \
  --update-config

# With configuration override
python -m ai.cli \
  --request "趋势策略，收益率>50%" \
  --name "trend" \
  --max-iters 10 \
  --clear-outputs
```

### Reading from File

```bash
# Create request file
cat > strategy_request.txt << EOF
创建一个高胜率的均线策略
目标：
- 收益率 > 100%
- 最大回撤 < 20%
- 夏普比率 >= 2.0
EOF

# Run with file input
python -m ai.cli --request-file strategy_request.txt --name "hsr_ma"
```

## Configuration

Edit `config/config.ini` or use environment variables:

```ini
[ai]
provider = qwen
api_key = sk-xxxxx          # 推荐用 QWEN_API_KEY / AI_API_KEY 环境变量
model = qwen3-max           # 也可使用 qwen-plus / qwen-max
base_url = https://dashscope.aliyuncs.com/compatible-mode/v1
temperature = 0.2           # LLM creativity
max_tokens = 2500           # Max output length
timeout_sec = 120           # API timeout
max_iters = 5               # Max iteration rounds
output_dir = output/ai_runs # Output directory
promote_on_success = 0      # Auto-promote to builtin
static_validate = 1         # Static structure validation
min_trades = 1              # Min trade count gate (<=0 disables)
min_num_days = 2            # Min backtest days gate (<=0 disables)

[diagnostics]
enabled = 1
multi_start_enabled = 0
multi_start_step_days = 20
multi_start_window_days = 250
multi_start_max_starts = 8
robust_lambda = 0.5
robust_gamma = 1.0
max_top1_profit_share = 1.0
max_trade_return_hhi = 1.0
min_multi_start_robust_score = -1000000000
```

**Environment Variable Override**:

```bash
# Override model
export AI_MODEL="qwen-max"
python -m ai.cli --request "..."

# Override iterations
export AI_MAX_ITERS="10"
python -m ai.cli --request "..."
```

## Quality Gates

AI 候选策略会先通过静态结构检查（BaseStrategy/STRATEGY_META/trade_function），
然后在回测结束后执行最小门槛过滤（最少交易笔数、最少回测天数）。
收益集中度、多起始点稳健性等诊断门槛统一由 `[diagnostics]` 控制。
未通过的候选会记录 `quality_gate_error.txt`，并不会进入候选池参与约束对比。

## Output Structure

After each run, the following structure is created:

```
output/ai_runs/
├── 20250120_120530_my_strategy/        # Run directory
│   ├── run_meta.json                   # Run metadata snapshot
│   ├── request.txt                     # User request
│   ├── constraints.json                # Parsed constraints
│   ├── iterations/
│   │   ├── iter_001/
│   │   │   ├── my_strategy_iter_001.py # Generated code
│   │   │   ├── metrics.json            # Backtest results
│   │   │   ├── compile_error.txt       # (if failed)
│   │   │   └── quality_gate_error.txt  # (if failed)
│   │   ├── iter_002/
│   │   └── ...
│   └── success/                        # (if successful)
│       ├── my_strategy.py              # Final strategy
│       └── metrics.json                # Final metrics
```

## Metrics Explained

| Metric | Description | Formula |
|--------|-------------|---------|
| `cum_return` | Total return | (final_value / initial_value) - 1 |
| `max_drawdown` | Maximum peak-to-trough decline | min(drawdown_series) |
| `annualized_return` | Annual return equivalent | (1 + cum_return)^(365/num_days) - 1 |
| `annualized_volatility` | Annual volatility | std(daily_returns) * sqrt(252) |
| `sharpe_ratio` | Risk-adjusted return | annual_return / annual_volatility |
| `sortino_ratio` | Downside risk-adjusted return | annual_return / downside_vol |
| `calmar_ratio` | Return-to-max-drawdown | annual_return / max_drawdown |
| `win_rate` | % of positive days | sum(daily_returns > 0) / len(daily_returns) |
| `profit_loss_ratio` | Avg gain / Avg loss | mean(gains) / mean(losses) |

## Testing

Run the test suite:

```bash
# Unit tests
python -c "from ai.constraint_parser import ConstraintParser; p = ConstraintParser(); print(p.parse('收益率>50%'))"

# End-to-end tests
python ai/test_e2e.py

# Run strategy generation with mock (requires API key)
python -m ai.cli --request "test" --max-iters 1 --name "test_run"
```

## Integration with Existing System

The AI Agent seamlessly integrates with the existing backtest system:

1. **Strategy Loading**: Uses existing `strategies.load_strategy()`
2. **Backtest Execution**: Uses existing `run_portfolio_backtest()`
3. **Data Access**: Reuses existing data provider (MySQL/Tushare)
4. **Configuration**: Uses existing config system

Generated strategies follow the same interface as manual strategies and can be promoted to `strategies/builtin/` for production use.

## Troubleshooting

### API Key Issues
```bash
# Check config
grep "api_key" config/config.ini

# Set environment variable (highest priority)
export QWEN_API_KEY="sk-xxxxx"
python -m ai.cli --request "..."
```

### Syntax Errors in Generated Code
- Retry with more iterations: `--max-iters 10`
- Adjust temperature (lower = more deterministic): `AI_TEMPERATURE=0.1`
- Check the error in `iterations/iter_XXX/compile_error.txt`

### Backtest Failures
- Check database connection (MySQL)
- Verify stock data availability for the date range
- Check logs in `iterations/iter_XXX/backtest_error.txt`

### Constraints Not Met After Max Iterations
- Relax constraints: Try higher return targets or higher max drawdown
- Increase iterations: `--max-iters 15` or more
- Use a stronger model: `AI_MODEL="qwen-max"`

## Performance Tips

1. **Fast Mode**: Use `config.ini` 中的 `run.fast_pipeline`（或环境变量 `FAST_PIPELINE`）控制是否落盘 CSV
2. **Batch Size**: Adjust `batch_size` in config.ini for parallel backtest
3. **Cache**: Reuse computed data between iterations (automatically done)
4. **Temperature**: Lower temperature (0.1-0.3) for more consistent generation

## Future Enhancements

- [ ] Multiple LLM support (OpenAI, Claude, local models)
- [ ] Parallel iteration (generate multiple strategy variants simultaneously)
- [ ] Genetic algorithm parameter optimization
- [ ] Interactive REPL for step-by-step refinement
- [ ] Strategy combination and ensemble methods
- [ ] Automated constraint relaxation
- [ ] Web UI for non-technical users

## License

See project LICENSE file for details.
