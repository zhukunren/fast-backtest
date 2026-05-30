"""
策略动态加载器
"""
from __future__ import annotations

import importlib
import importlib.util
import logging
import os
from pathlib import Path
from types import ModuleType
from typing import Any

from .base import BaseStrategy

logger = logging.getLogger(__name__)


class NativeV2ModuleStrategy:
    """Adapter object for V2-native strategy modules without BaseStrategy."""

    def __init__(self, module: ModuleType, *, module_path: str) -> None:
        self._module = module
        self._module_path = str(module_path)
        self.STRATEGY_META = getattr(module, "STRATEGY_META", None)

    def __getattr__(self, name: str):
        return getattr(self._module, name)

    def reset_runtime_state(self) -> None:
        reset = getattr(self._module, "reset_runtime_state", None)
        if callable(reset):
            reset()

    def __repr__(self) -> str:
        return f"<NativeV2ModuleStrategy {self._module_path}>"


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


def _is_repo_scoped_strategy_path(path: Path, *, root: Path, strategies_dir: Path) -> bool:
    return _is_path_within_root(path, root) or _is_path_within_root(path, strategies_dir)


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


def import_strategy_module(module_path: str) -> ModuleType:
    """
    Import strategy from Python module path or file path.

    File-path loading is repo-scoped by default. Absolute or relative paths
    outside the current project root remain blocked unless the caller opts in
    via ``ALLOW_UNSAFE_STRATEGY_PATH=1``.
    """
    try:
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
        strategies_dir = root / "strategies"
        allow_unsafe = _allow_unsafe_strategy_path_enabled()
        if not _is_repo_scoped_strategy_path(
            resolved,
            root=root,
            strategies_dir=strategies_dir,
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

def load_strategy(module_path: str, *, engine: str = "v1") -> object:
    """
    动态加载策略模块

    支持:
    1. 模块路径: 'strategies.builtin.rsi30_rsi75d'
    2. 文件路径: './my_strategy.py'

    返回:
        V1 返回 BaseStrategy 实例；V2 可返回原生策略对象
    """
    module: Any = import_strategy_module(module_path)
    engine_name = str(engine or "v1").strip().lower()
    if engine_name == "v2":
        return _load_v2_strategy(module, module_path=module_path)
    if engine_name != "v1":
        raise ValueError(f"unsupported strategy loader engine: {engine!r}")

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


def _load_v2_strategy(module: ModuleType, *, module_path: str) -> object:
    strategy_export = getattr(module, "Strategy", None)
    if isinstance(strategy_export, type):
        if issubclass(strategy_export, BaseStrategy):
            strategy = strategy_export()
            validate_strategy(strategy)
            return strategy
        strategy = strategy_export()
        validate_v2_strategy(strategy)
        return strategy

    if strategy_export is not None:
        validate_v2_strategy(strategy_export)
        return strategy_export

    if _has_native_v2_hook(module):
        strategy = NativeV2ModuleStrategy(module, module_path=module_path)
        validate_v2_strategy(strategy)
        return strategy

    raise ValueError(
        f"V2 策略模块格式不正确: {module_path}\n"
        "需要定义 build_v2_signals(panel)、build_signals(panel)、generate_intents(...)，"
        "或定义 class Strategy。"
    )


def _has_native_v2_hook(strategy: object) -> bool:
    return any(callable(getattr(strategy, name, None)) for name in ("build_v2_signals", "build_signals", "generate_intents"))


def validate_v2_strategy(strategy: object) -> None:
    meta = getattr(strategy, "STRATEGY_META", None)
    if not isinstance(meta, dict):
        raise ValueError("V2 STRATEGY_META 必须为 dict。")

    from core.strategy_spec import get_strategy_spec

    get_strategy_spec(module=strategy)
    if _has_native_v2_hook(strategy):
        return
    if isinstance(strategy, BaseStrategy) and callable(getattr(strategy, "trade_function", None)):
        return
    raise ValueError("V2 策略必须提供 build_v2_signals/build_signals/generate_intents，或作为 legacy fallback 提供 trade_function。")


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
    required_keys = ['sort_spec', 'portfolio_num_j', 'portfolio_num_i']

    missing = [k for k in required_keys if k not in meta]
    if missing:
        raise ValueError(f"STRATEGY_META 缺少必需字段: {missing}")

    if not isinstance(meta['portfolio_num_j'], int) or meta['portfolio_num_j'] < 1:
        raise ValueError("portfolio_num_j 必须为正整数")

    if not isinstance(meta['portfolio_num_i'], int) or meta['portfolio_num_i'] < 1:
        raise ValueError("portfolio_num_i 必须为正整数")

    from core.strategy_spec import parse_sort_spec, _require_bool, validate_board_timing_config

    parse_sort_spec(meta.get("sort_spec"))
    use_index_timing = False
    if "use_index_timing" in meta:
        use_index_timing = _require_bool(meta.get("use_index_timing"), field="use_index_timing")
    use_board_timing = False
    if "use_board_timing" in meta:
        use_board_timing = _require_bool(meta.get("use_board_timing"), field="use_board_timing")
    use_market_rank = False
    if "use_market_rank" in meta:
        use_market_rank = _require_bool(meta.get("use_market_rank"), field="use_market_rank")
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
    if use_market_rank:
        _require_strategy_callable(
            strategy,
            attr_name="build_market_features",
            meta_flag="use_market_rank",
        )

    if 'top_n' in meta:
        top_n = meta['top_n']
        if not isinstance(top_n, int) or top_n < 1:
            raise ValueError("top_n 必须为正整数")
        derived = meta['portfolio_num_j'] * meta['portfolio_num_i']
        if top_n != derived:
            raise ValueError(f"top_n 必须等于 portfolio_num_j*portfolio_num_i ({derived})")
