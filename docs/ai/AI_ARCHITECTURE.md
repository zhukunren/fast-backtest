# AI模块架构文档

## 概述

AI模块是一个自动化策略生成和优化框架，采用**分层架构**：

- **第1层：核心AI引擎** - 独立运行，无外部依赖
- **第2层：可选基础设施** - Web服务器、CLI、日志等（可禁用）

---

## 核心层 - 策略生成引擎

### 导入方式
```python
from ai import (
    QwenClient,          # Qwen API客户端
    ConstraintParser,    # 约束条件解析
    StrategyGenerator,   # 策略代码生成
    BacktestExecutor,    # 回测执行
    MetricsAnalyzer,     # 性能指标分析
    IterationEngine,     # 迭代优化引擎
)
```

### 核心组件

#### 1. QwenClient
**职责**: 与Qwen API通信（OpenAI兼容格式）

**关键方法**:
- `chat(messages, temperature, max_tokens)` - 调用大模型API

**配置来源**:
- `config/config.ini` 的 `[ai]` 部分
- 环境变量（优先级更高）

**示例**:
```python
from ai import QwenClient
from config import get_config

cfg = get_config()
client = QwenClient(
    api_key=cfg.ai_api_key,
    model=cfg.ai_model,
    base_url=cfg.ai_base_url,
)
response = client.chat(
    [{"role": "user", "content": "帮我优化一个RSI策略"}],
    temperature=0.2
)
```

#### 2. ConstraintParser
**职责**: 解析自然语言约束条件

**支持的约束**:
- `cum_return` (累计收益率)
- `max_drawdown` (最大回撤)
- `sharpe_ratio` (夏普比率)
- `win_rate` (胜率)

**示例**:
```python
from ai import ConstraintParser

parser = ConstraintParser()
constraints = parser.parse("累计收益率 > 50%, 最大回撤 < 30%")
# 输出: [
#   Constraint(metric='cum_return', op='>', value=0.5, ...),
#   Constraint(metric='max_drawdown', op='<', value=0.3, ...),
# ]
```

#### 3. StrategyGenerator
**职责**: 将约束和反馈转化为Python策略代码

**关键方法**:
- `generate(prompt, constraints)` - 生成初始策略代码
- `refine(code, feedback, constraints)` - 根据反馈迭代改进

**编辑块** (可被AI修改的代码段):
- `indicators` - 技术指标计算
- `topn_features` - TopN排名特征
- `timing_filter` - 市场时机过滤
- `conditions` - 买卖信号条件

**代码示例**:
```python
from ai import StrategyGenerator, QwenClient
from pathlib import Path
from config import get_config

cfg = get_config()
client = QwenClient(...)
gen = StrategyGenerator(
    client=client,
    template_path=Path("strategies/templates/basic.py")
)

code = gen.generate(
    prompt="基于RSI和MACD的均值回归策略",
    constraints=[...]
)
```

#### 4. BacktestExecutor
**职责**: 执行生成的策略代码，计算回测指标

**关键方法**:
- `run(strategy_path, start_time, end_time)` - 执行回测

**返回值**: 回测指标DataFrame

**示例**:
```python
from ai import BacktestExecutor
from pathlib import Path

executor = BacktestExecutor()
summary = executor.run(
    strategy_path=Path("ai/output/ai_runs/strategy.py"),
    start_time="2023-01-01",
    end_time="2025-01-01"
)
# 返回值: 包含 cum_return, sharpe_ratio, max_drawdown 等指标的DataFrame
```

#### 5. MetricsAnalyzer
**职责**: 计算详细的回测性能指标

**关键方法**:
- `compute(merged_df)` - 从净值曲线计算所有指标

**计算的指标**:
- 累计收益率 (cum_return)
- 夏普比率 (sharpe_ratio)
- 信息比率 (information_ratio)
- 最大回撤 (max_drawdown)
- 胜率 (win_rate)
- 等等...

**示例**:
```python
from ai import MetricsAnalyzer
import pandas as pd

analyzer = MetricsAnalyzer()
net_value_df = pd.read_csv("output/net_value_unique_date/merged_net_value.csv")
metrics = analyzer.compute(net_value_df)
print(f"累计收益率: {metrics['cum_return']:.2%}")
print(f"最大回撤: {metrics['max_drawdown']:.2%}")
```

#### 6. IterationEngine
**职责**: 自动化迭代优化循环

**流程**:
1. 生成初始策略
2. 执行回测
3. 分析指标
4. 对比约束条件
5. 根据结果反馈给AI
6. 循环直到达到目标或达到最大迭代次数

**关键方法**:
- `optimize(prompt, constraints, max_iterations)` - 执行优化循环

**返回值**: `IterationResult` 对象
```python
@dataclass
class IterationResult:
    success: bool                    # 是否达成目标
    iterations: List[Dict]           # 每次迭代的结果
    best_metrics: Dict[str, float]   # 最好的指标
    best_iteration: int              # 最好的迭代编号
    final_strategy_path: Optional[Path]  # 最终策略文件路径
    run_dir: Optional[Path]          # 输出目录
```

**完整示例**:
```python
from ai import IterationEngine, ConstraintParser, QwenClient
from pathlib import Path
from config import get_config

cfg = get_config()
client = QwenClient(...)
engine = IterationEngine(
    client=client,
    template_path=Path("strategies/templates/basic.py"),
    output_base_dir=Path("ai/output/ai_runs")
)

parser = ConstraintParser()
constraints = parser.parse("累计收益率 > 50%, 夏普比率 > 1.5")

result = engine.optimize(
    prompt="优化一个基于RSI和布林带的策略",
    constraints=constraints,
    max_iterations=5
)

if result.success:
    print(f"✓ 优化成功！最终策略: {result.final_strategy_path}")
    print(f"  最好的指标 (第{result.best_iteration}次迭代):")
    for metric, value in result.best_metrics.items():
        print(f"    {metric}: {value:.4f}")
else:
    print(f"✗ 优化失败，最接近的结果在第{result.best_iteration}次迭代")
```

---

## 可选层 - 基础设施组件

### 组件列表

| 模块 | 用途 | 依赖 | 状态 |
|------|------|------|------|
| `web_server.py` | Flask Web服务器 | Flask, Jinja2 | 可选 |
| `cli.py` | 命令行界面 | argparse | 可选 |
| `logger.py` | 日志系统 | logging | 可选 |
| `logging_examples.py` | 日志示例 | 无 | 示例 |
| `log_viewer.py` | 日志查看UI | Flask | 可选 |
| `user_management.py` | 用户管理 | 无 | 可选 |
| `auth_system.py` | 认证系统 | flask_login | 可选 |
| `run_web_server.py` | Web服务器启动脚本 | Flask | 可选 |
| `install_web_dependencies.py` | 依赖安装脚本 | pip | 工具 |
| `dual_ai_engine.py` | 双AI引擎 | 无 | 实验 |
| `test_e2e.py` | 端到端测试 | pytest | 测试 |

### 延迟导入

由于可选层模块可能依赖大型库（如Flask），推荐使用**延迟导入**：

```python
# 不要直接导入（会强制安装Flask等）
from ai import web_server  # ✗ 不建议

# 推荐的做法
def start_web_server():
    """需要时才导入Web依赖"""
    from ai.web_server import create_app
    app = create_app()
    app.run()

start_web_server()  # 此时才导入Flask
```

### 禁用基础设施

如果只需要核心AI引擎，可以：

1. **不安装Web依赖**:
```bash
pip install -r requirements_core.txt  # 仅安装核心库
```

2. **检查导入**:
```python
# 只导入核心模块，不导入web_server/cli等
from ai import IterationEngine, ConstraintParser
```

3. **生产环境配置**:
```ini
# config/config.ini
[ai]
enable_web = 0  # 禁用Web服务器
enable_cli = 0  # 禁用CLI
```

---

## 依赖关系图

```
┌─────────────────────────────────────────────────────┐
│ 用户应用代码                                         │
└────────────────┬────────────────────────────────────┘
                 │
    ┌────────────▼───────────────┐
    │   核心AI引擎 (独立运行)    │
    ├─────────────────────────────┤
    │ • IterationEngine (编排)    │ ◄─ 推荐导入
    │ • StrategyGenerator (生成)  │
    │ • BacktestExecutor (执行)   │
    │ • MetricsAnalyzer (指标)    │
    │ • QwenClient (API通信)      │
    │ • ConstraintParser (约束)   │
    └────────────────┬────────────┘
                     │
         ┌───────────┴──────────┐
         │                      │
    ┌────▼──────────┐  ┌──────▼────────────┐
    │  backtest模块  │  │  strategies模块   │
    │  (执行回测)   │  │  (运行策略)      │
    └───────────────┘  └──────────────────┘

    ┌─────────────────────────────────┐
    │ 可选基础设施 (延迟导入)         │
    ├─────────────────────────────────┤
    │ • web_server (Flask UI)         │
    │ • cli (命令行工具)              │
    │ • logger (日志系统)             │
    │ • user_management (用户管理)    │
    └─────────────────────────────────┘
```

---

## 最佳实践

### 1. 核心AI引擎的使用

**原则**: 完全独立使用，不依赖Web或CLI

```python
# ✓ 推荐：直接使用核心API
from ai import IterationEngine

engine = IterationEngine(...)
result = engine.optimize(...)
```

### 2. 扩展与集成

**原则**: 在自己的应用中扩展，而不是修改ai模块

```python
# ✓ 推荐：包装核心功能
class MyStrategyOptimizer:
    def __init__(self):
        self.engine = IterationEngine(...)

    def optimize_for_user(self, user_id, constraints):
        # 在这里添加自定义逻辑
        result = self.engine.optimize(...)
        # 保存到用户数据库
        return result
```

### 3. 错误处理

**原则**: 区分不同的错误类型

```python
from ai import IterationEngine
from core import StrategyExecutionError, DataError

try:
    result = engine.optimize(...)
except StrategyExecutionError as e:
    logger.error(f"策略执行失败: {e}")
except DataError as e:
    logger.error(f"数据加载失败: {e}")
```

### 4. 日志和调试

**推荐方式**:
```python
import logging

# 启用AI模块日志
logging.basicConfig(level=logging.INFO)
ai_logger = logging.getLogger("ai")
ai_logger.setLevel(logging.DEBUG)

# 使用
engine = IterationEngine(...)
result = engine.optimize(...)
```

---

## 配置

AI 生成参数在 `config/config.ini` 的 `[ai]` 部分，回测诊断参数在独立的 `[diagnostics]` 部分：

```ini
[ai]
# API配置
api_key = <your-api-key>           # 或通过环境变量 QWEN_API_KEY
api_key_env = QWEN_API_KEY
api_provider = qwen                # 提供商
model = qwen-plus                  # 模型名称
base_url = https://api.qwenai.com  # API端点

# 生成参数
temperature = 0.2                  # 创意度 (0.0-1.0)
max_tokens = 2500                  # 最大输出长度
timeout_sec = 120                  # 请求超时

# 迭代参数
max_iters = 5                       # 最大迭代次数
output_dir = ai/output/ai_runs      # 输出目录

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

---

## 常见问题

### Q: 如何只使用核心AI引擎，不安装Web依赖？

A: 只导入核心模块，Web依赖不会被加载：
```python
from ai import IterationEngine  # 不会导入Flask
```

### Q: 可以在多线程中使用IterationEngine吗？

A: 不建议。如需并行优化多个策略，应该创建多个IterationEngine实例，分别在不同进程中运行。

### Q: 生成的策略存在哪里？

A: 默认存储在 `ai/output/ai_runs/{timestamp}_{name}/` 目录，包含迭代历史和最终策略。

### Q: 如何验证生成的策略是否正确？

A: BacktestExecutor会执行完整回测，MetricsAnalyzer会计算所有指标。检查metrics是否满足constraints。

---

## 架构演进

### 当前状态 (v1.0)
- ✅ 核心AI生成引擎成熟
- ✅ 支持Qwen API
- ✅ 迭代优化框架完整
- ⚠️ Web/CLI基础设施可选但不稳定

### 未来规划
- [ ] 支持多个AI提供商（Claude, GPT-4等）
- [ ] 缓存机制（减少API调用）
- [ ] 分布式优化（多机并行）
- [ ] 策略库和最佳实践
- [ ] 可视化仪表板（替代Flask Web）

---

**文档版本**: 1.0
**最后更新**: 2025-01-29
**维护者**: Claude Code
