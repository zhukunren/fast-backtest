"""
Builtin strategies - Official trading strategies only.
Templates are in strategies/templates/
"""

from .rsi30_rsi75d import Strategy as RSI30_RSI75D
from .sma_cross import Strategy as SMA_Cross
from .breakout_20 import Strategy as Breakout_20
from .mean_reversion_rsi import Strategy as MeanReversion_RSI
from .iter_121_trade_function_jf import Strategy as Iter_121_Trade_Function_JF

__all__ = [
    "RSI30_RSI75D",
    "SMA_Cross",
    "Breakout_20",
    "MeanReversion_RSI",
    "Iter_121_Trade_Function_JF",
]
