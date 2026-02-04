"""
策略动态加载器
"""
from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path
from typing import Any

from .base import BaseStrategy


def load_strategy(module_path: str) -> BaseStrategy:
    """
    动态加载策略模块

    支持:
    1. 模块路径: 'strategies.builtin.rsi30_rsi75d'
    2. 文件路径: './my_strategy.py'

    返回:
        BaseStrategy 实例
    """
    module: Any = None

    # 尝试作为模块导入
    try:
        module = importlib.import_module(module_path)
    except ImportError:
        # 尝试作为文件路径导入
        path = Path(module_path)
        if path.suffix == '':
            path = path.with_suffix('.py')

        if not path.exists():
            # 尝试在当前工作目录查找
            cwd_path = Path.cwd() / path.name
            if cwd_path.exists():
                path = cwd_path
            else:
                raise FileNotFoundError(f"策略模块不存在: {module_path}")

        spec = importlib.util.spec_from_file_location("strategy_module", path)
        if spec is None or spec.loader is None:
            raise ImportError(f"无法加载策略模块: {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

    if hasattr(module, "Strategy") and isinstance(module.Strategy, type):
        if issubclass(module.Strategy, BaseStrategy):
            return module.Strategy()

    trade_func = getattr(module, "trade_function", None)
    meta = getattr(module, "STRATEGY_META", None)
    if callable(trade_func) and isinstance(meta, dict):
        meta_copy = dict(meta)

        class GeneratedStrategy(BaseStrategy):
            STRATEGY_META = meta_copy

            def trade_function(self, df):
                return trade_func(df)

            # 透传可选的择时构建函数，便于汇总阶段调用
            if hasattr(module, "build_time_ok"):
                build_time_ok = staticmethod(module.build_time_ok)  # type: ignore[attr-defined]
            if hasattr(module, "build_board_time_ok"):
                build_board_time_ok = staticmethod(module.build_board_time_ok)  # type: ignore[attr-defined]

        return GeneratedStrategy()

    raise ValueError(
        f"策略模块格式不正确: {module_path}\n"
        "需要定义 Strategy 类 (继承 BaseStrategy)"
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
