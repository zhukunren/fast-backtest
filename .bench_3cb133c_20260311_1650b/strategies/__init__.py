"""
策略模块
"""
from .base import BaseStrategy
from .strategy_loader import load_strategy

__all__ = [
    'BaseStrategy',
    'load_strategy',
]
