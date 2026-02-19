"""
Builtin strategy exports.
"""

from __future__ import annotations

from importlib import import_module

from .breakout_20 import Strategy as Breakout_20
from .offline_smoke import Strategy as OfflineSmoke

__all__ = ["Breakout_20", "OfflineSmoke"]

def _export_optional_strategy(module_name: str, export_name: str) -> None:
    """
    仅在模块文件缺失时跳过导出；其他导入错误直接抛出，避免掩盖真实问题。
    """
    try:
        module = import_module(f".{module_name}", package=__name__)
    except ModuleNotFoundError as e:
        expected_names = {module_name, f"{__name__}.{module_name}"}
        if e.name in expected_names:
            return
        raise
    strategy_cls = getattr(module, "Strategy")
    globals()[export_name] = strategy_cls
    __all__.append(export_name)


_export_optional_strategy("rsi30_rsi75d", "RSI30_RSI75D")
_export_optional_strategy("sma_cross", "SMA_Cross")
_export_optional_strategy("mean_reversion_rsi", "MeanReversion_RSI")
