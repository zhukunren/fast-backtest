"""
策略动态加载器
"""
from __future__ import annotations

import importlib
import importlib.util
import logging
import os
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from .base import BaseStrategy

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Module resolution (merged from module_resolver.py)
# ---------------------------------------------------------------------------

def _looks_like_file_path(module_path: str) -> bool:
    return (
        "/" in module_path
        or "\\" in module_path
        or module_path.endswith(".py")
    )


def _allow_unsafe_strategy_path_enabled() -> bool:
    return os.environ.get("ALLOW_UNSAFE_STRATEGY_PATH", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "y",
        "on",
    }


def _is_path_within_root(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _is_repo_scoped_strategy_path(path: Path, *, root: Path) -> bool:
    return _is_path_within_root(path, root)


def _require_strategy_callable(
    strategy: BaseStrategy,
    *,
    attr_name: str,
    meta_flag: str,
) -> None:
    candidate = getattr(strategy, attr_name, None)
    if callable(candidate):
        return
    raise ValueError(
        f"STRATEGY_META[{meta_flag!r}] 启用时，策略必须提供可调用的 {attr_name}。"
    )


def import_strategy_module(module_path: str, *, reload_module: bool = False) -> ModuleType:
    """
    Import strategy from Python module path or file path.

    File-path loading is repo-scoped by default. Absolute or relative paths
    outside the current project root remain blocked unless the caller opts in
    via ``ALLOW_UNSAFE_STRATEGY_PATH=1``.
    """
    try:
        if reload_module and module_path in sys.modules:
            return importlib.reload(sys.modules[module_path])
        return importlib.import_module(module_path)
    except ImportError:
        path = Path(module_path)
        if not _looks_like_file_path(module_path) and (not path.exists()):
            raise
        if path.suffix == "":
            path = path.with_suffix(".py")
        if not path.exists():
            cwd_path = Path.cwd() / path.name
            if cwd_path.exists():
                path = cwd_path
            else:
                raise FileNotFoundError(f"策略模块不存在: {module_path}")

        resolved = path.resolve()
        root = Path.cwd().resolve()
        allow_unsafe = _allow_unsafe_strategy_path_enabled()
        if not _is_repo_scoped_strategy_path(
            resolved,
            root=root,
        ):
            if not allow_unsafe:
                raise PermissionError(
                    f"策略模块路径不在项目目录内：{resolved}。"
                    "如需加载外部路径，请设置 ALLOW_UNSAFE_STRATEGY_PATH=1。"
                )
            logger.warning("loading_strategy_outside_repo path=%s", resolved)

        module_name = f"strategy_module_{path.stem}"
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise ImportError(f"无法加载策略模块: {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


# ---------------------------------------------------------------------------
# Strategy loading & validation
# ---------------------------------------------------------------------------

def load_strategy(
    module_path: str,
    *,
    engine: str = "v1",
    reload_module: bool = False,
) -> BaseStrategy:
    """
    动态加载策略模块

    支持:
    1. 模块路径: 'strategy_library.builtin.rsi30_rsi75d'
    2. 文件路径: './my_strategy.py'

    返回:
        BaseStrategy 实例
    """
    if str(engine or "v1").strip().lower() != "v1":
        raise ValueError(f"不支持的策略引擎: {engine}")
    module: Any = import_strategy_module(module_path, reload_module=reload_module)
    return _load_v1_strategy(module, module_path=module_path)


def _load_v1_strategy(module: ModuleType, *, module_path: str) -> BaseStrategy:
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
    """
    Validate the static strategy contract exposed by ``STRATEGY_META``.

    This loader intentionally does not execute ``trade_function()``. Behavioral
    validation stays in the dedicated strategy-validation flow so ordinary
    imports and worker warmup do not become heavier or more side-effect-prone.
    """
    meta = strategy.STRATEGY_META
    if not isinstance(meta, dict):
        raise ValueError("STRATEGY_META 必须为 dict。")
    semantics = getattr(strategy, "STRATEGY_SEMANTICS", {})
    if semantics is not None and not isinstance(semantics, dict):
        raise ValueError("STRATEGY_SEMANTICS 必须为 dict。")
    description = getattr(strategy, "STRATEGY_DESCRIPTION", {})
    if description is not None and not isinstance(description, dict):
        raise ValueError("STRATEGY_DESCRIPTION 必须为 dict。")
    limits = getattr(strategy, "STRATEGY_LIMITS", {})
    if limits is not None and not isinstance(limits, dict):
        raise ValueError("STRATEGY_LIMITS 必须为 dict。")
    removed_meta_keys = {
        "use_market_rank": "use_market_features",
        "market_feature_source_col": "market_rank_specs",
        "market_rank_feature_col": "market_rank_specs",
        "market_rank_passthrough_cols": "market_feature_passthrough_cols",
        "market_rank_col": "market_rank_specs",
        "market_rank_ascending": "market_rank_specs",
        "market_rank_output_col": "market_rank_specs",
        "market_rank_pct_col": "market_rank_specs",
        "market_rank_count_col": "market_rank_specs",
    }
    for old_key, new_key in removed_meta_keys.items():
        if old_key in meta:
            raise ValueError(f"{old_key} 已移除；请改用 {new_key}。")
    required_keys = ['sort_spec', 'portfolio_num_j', 'portfolio_num_i']

    missing = [k for k in required_keys if k not in meta]
    if missing:
        raise ValueError(f"STRATEGY_META 缺少必需字段: {missing}")

    if not isinstance(meta['portfolio_num_j'], int) or meta['portfolio_num_j'] < 1:
        raise ValueError("portfolio_num_j 必须为正整数")

    if not isinstance(meta['portfolio_num_i'], int) or meta['portfolio_num_i'] < 1:
        raise ValueError("portfolio_num_i 必须为正整数")

    from core.strategy_spec import (
        parse_market_aggregate_specs,
        parse_market_rank_specs,
        parse_string_columns,
        parse_sort_spec,
        _require_bool,
        validate_board_timing_config,
        validate_market_feature_specs,
    )

    parse_sort_spec(meta.get("sort_spec"))
    use_index_timing = False
    if "use_index_timing" in meta:
        use_index_timing = _require_bool(meta.get("use_index_timing"), field="use_index_timing")
    use_board_timing = False
    if "use_board_timing" in meta:
        use_board_timing = _require_bool(meta.get("use_board_timing"), field="use_board_timing")
    use_market_features = False
    if "use_market_features" in meta:
        use_market_features = _require_bool(meta.get("use_market_features"), field="use_market_features")
    market_aggregate_specs = parse_market_aggregate_specs(meta.get("market_aggregate_specs"))
    market_rank_specs = parse_market_rank_specs(
        meta.get("market_rank_specs"),
        use_market_features=False,
    )
    market_feature_passthrough_cols = parse_string_columns(
        meta.get("market_feature_passthrough_cols"),
        field="market_feature_passthrough_cols",
    )
    validate_market_feature_specs(
        use_market_features=use_market_features,
        market_rank_specs=market_rank_specs,
        market_aggregate_specs=market_aggregate_specs,
        market_feature_passthrough_cols=market_feature_passthrough_cols,
    )
    board_raw = meta.get("board_index_code", meta.get("board_index_codes", ""))
    if isinstance(board_raw, str):
        board_tokens = tuple(s.strip() for s in board_raw.split(",") if s.strip())
    elif isinstance(board_raw, (list, tuple)):
        board_tokens = tuple(str(s).strip() for s in board_raw if str(s).strip())
    else:
        board_tokens = ()
    board_tokens = tuple(dict.fromkeys(board_tokens))
    require_board_member = _require_bool(
        meta.get("require_board_member", bool(board_tokens)),
        field="require_board_member",
    )
    validate_board_timing_config(
        use_board_timing=use_board_timing,
        board_index_codes=board_tokens,
        require_board_member=require_board_member,
    )

    if use_index_timing:
        _require_strategy_callable(
            strategy,
            attr_name="build_time_ok",
            meta_flag="use_index_timing",
        )
    if use_board_timing:
        _require_strategy_callable(
            strategy,
            attr_name="build_board_time_ok",
            meta_flag="use_board_timing",
        )
    if use_market_features:
        _require_strategy_callable(
            strategy,
            attr_name="build_market_features",
            meta_flag="use_market_features",
        )

    if 'top_n' in meta:
        top_n = meta['top_n']
        if not isinstance(top_n, int) or top_n < 1:
            raise ValueError("top_n 必须为正整数")
        derived = meta['portfolio_num_j'] * meta['portfolio_num_i']
        if top_n != derived:
            raise ValueError(f"top_n 必须等于 portfolio_num_j*portfolio_num_i ({derived})")
