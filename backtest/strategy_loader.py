"""
策略加载器 - 策略生命周期管理

负责：
- 策略模块缓存
- 单例模式确保同一策略只加载一次
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import get_config
from core import get_strategy_spec, set_strategy_module
from strategies import load_strategy

# 全局状态：策略就绪标记
_STRATEGY_READY = False
_STRATEGY_TOKEN = None


def _strategy_token_from(trade_func=None) -> tuple[str, str]:
    """生成唯一的策略标记，用于判断是否需要重新加载策略"""
    if trade_func is not None and hasattr(trade_func, "__self__") and trade_func.__self__ is not None:
        return ("bound", str(id(trade_func.__self__)))
    if trade_func is not None:
        return ("func", str(id(trade_func)))
    cfg = get_config()
    return ("module", cfg.strategy.module)


def _ensure_strategy_ready(trade_func=None) -> None:
    """
    确保策略已加载，使用懒加载和缓存机制

    只在第一次调用或策略改变时才重新加载
    """
    global _STRATEGY_READY, _STRATEGY_TOKEN

    token = _strategy_token_from(trade_func)
    if _STRATEGY_READY and _STRATEGY_TOKEN == token:
        return

    cfg = get_config()
    try:
        strategy = load_strategy(cfg.strategy.module)
        set_strategy_module(strategy)
        _STRATEGY_READY = True
        _STRATEGY_TOKEN = token
    except Exception as e:
        _STRATEGY_READY = False
        _STRATEGY_TOKEN = None
        raise
