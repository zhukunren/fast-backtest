"""
策略动态加载器
"""
from __future__ import annotations

from typing import Any

from .base import BaseStrategy
from .module_resolver import import_strategy_module


def load_strategy(module_path: str) -> BaseStrategy:
    """
    动态加载策略模块

    支持:
    1. 模块路径: 'strategies.builtin.rsi30_rsi75d'
    2. 文件路径: './my_strategy.py'

    返回:
        BaseStrategy 实例
    """
    module: Any = import_strategy_module(module_path)

    strategy_cls = getattr(module, "Strategy", None)
    if isinstance(strategy_cls, type) and issubclass(strategy_cls, BaseStrategy):
        strategy = strategy_cls()
        validate_strategy(strategy)
        return strategy

    raise ValueError(
        f"策略模块格式不正确: {module_path}\n"
        "需要定义 class Strategy(BaseStrategy)"
    )


def validate_strategy(strategy: BaseStrategy) -> None:
    """验证策略是否符合接口规范"""
    meta = strategy.STRATEGY_META
    required_keys = ['sort_spec', 'portfolio_num_j', 'portfolio_num_i']

    missing = [k for k in required_keys if k not in meta]
    if missing:
        raise ValueError(f"STRATEGY_META 缺少必需字段: {missing}")

    if not isinstance(meta['portfolio_num_j'], int) or meta['portfolio_num_j'] < 1:
        raise ValueError("portfolio_num_j 必须为正整数")

    if not isinstance(meta['portfolio_num_i'], int) or meta['portfolio_num_i'] < 1:
        raise ValueError("portfolio_num_i 必须为正整数")

    from core.strategy_spec import parse_sort_spec, _require_bool

    parse_sort_spec(meta.get("sort_spec"))
    if "use_index_timing" in meta:
        _require_bool(meta.get("use_index_timing"), field="use_index_timing")

    if 'top_n' in meta:
        top_n = meta['top_n']
        if not isinstance(top_n, int) or top_n < 1:
            raise ValueError("top_n 必须为正整数")
        derived = meta['portfolio_num_j'] * meta['portfolio_num_i']
        if top_n != derived:
            raise ValueError(f"top_n 必须等于 portfolio_num_j*portfolio_num_i ({derived})")
