"""AI策略Agent模块 - 自动化策略生成和优化框架

本模块分为两个层级：

1. **核心AI引擎** (必需)
   负责策略代码生成、约束解析、指标分析、迭代优化
   独立运行，不依赖Web服务器或UI

2. **可选基础设施** (可禁用)
   Web服务器、CLI、日志系统、用户管理等
   用于交互式开发，可独立关闭

---
核心模块（推荐导入）
"""

# ============= 核心AI生成功能 =============
from .llm_client import LLMClient
from .client_factory import build_llm_client
from .qwen_client import QwenClient
from .openai_client import OpenAIClient
from .constraint_parser import Constraint, ConstraintParser
from .strategy_generator import StrategyGenerator
from .v2_rule_generator import V2RuleGenerator
from .backtest_executor import BacktestExecutor
from .metrics_analyzer import MetricsAnalyzer
from .iteration_engine import IterationEngine, IterationResult

# ============= 可选基础设施（延迟导入） =============
# 注意：以下模块为可选的Web/CLI基础设施
# 导入这些模块会增加依赖项（Flask, Jinja2等）
# 如无需Web/CLI功能，可安全忽略

def _lazy_import_ui():
    """延迟导入UI模块，避免强制依赖Flask等重依赖"""
    try:
        from . import web_server
        from . import cli
        from . import logger
        return {"web_server": web_server, "cli": cli, "logger": logger}
    except ImportError as e:
        # 如果缺少Web依赖（Flask等），静默失败
        # print(f"[信息] UI模块未可用: {e}")
        return {}

__all__ = [
    # 核心AI生成API
    "LLMClient",
    "build_llm_client",
    "QwenClient",
    "OpenAIClient",
    "ConstraintParser",
    "Constraint",
    "StrategyGenerator",
    "V2RuleGenerator",
    "BacktestExecutor",
    "MetricsAnalyzer",
    "IterationEngine",
    "IterationResult",
]

# 元数据
__version__ = "1.0.0"
__components__ = {
    "core": [
        "LLMClient",        # LLM 客户端协议
        "build_llm_client", # 根据 provider 构建客户端
        "QwenClient",        # Qwen API客户端
        "OpenAIClient",      # OpenAI API客户端
        "ConstraintParser",  # 约束条件解析
        "StrategyGenerator", # 策略代码生成
        "V2RuleGenerator",   # Engine V2 交易规则生成
        "BacktestExecutor",  # 回测执行
        "MetricsAnalyzer",   # 性能指标计算
        "IterationEngine",   # 迭代优化引擎
    ],
    "optional_ui": [
        "web_server",        # Flask Web服务器
        "cli",              # 命令行接口
        "logger",           # 日志系统
        "user_management",  # 用户管理（仅Web）
        "auth_system",      # 认证系统（仅Web）
    ],
}
