"""
策略动态加载器
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import logging
import os
import sys
from pathlib import Path
from threading import RLock
from types import ModuleType
from typing import Any

from .advanced import ADVANCED_CONTRACT_VERSION
from .base import BaseStrategy
from .descriptor import LoadedStrategyDescriptor
from .spec import CompleteStrategySpec, get_complete_strategy_spec

logger = logging.getLogger(__name__)
_SOURCE_LOAD_LOCK = RLock()


# ---------------------------------------------------------------------------
# Module resolution (merged from module_resolver.py)
# ---------------------------------------------------------------------------


def _looks_like_file_path(module_path: str) -> bool:
    return "/" in module_path or "\\" in module_path or module_path.endswith(".py")


def _allow_unsafe_strategy_path_enabled() -> bool:
    return os.environ.get("ALLOW_UNSAFE_STRATEGY_PATH", "").strip().lower() in {"1", "true", "yes", "y", "on"}


def _is_path_within_root(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _is_repo_scoped_strategy_path(path: Path, *, root: Path) -> bool:
    return _is_path_within_root(path, root)


def import_strategy_module(module_path: str, *, reload_module: bool = False) -> ModuleType:
    """
    Import strategy from Python module path or file path.

    File-path loading is repo-scoped by default. Absolute or relative paths
    outside the current project root remain blocked unless the caller opts in
    via ``ALLOW_UNSAFE_STRATEGY_PATH=1``.
    """
    from core.research_identity import resolve_strategy_source

    path = resolve_strategy_source(module_path, repo_root=Path.cwd())
    if path is None:
        from core.strategy_catalog import published_alias

        if published_alias(module_path, Path.cwd()) is not None:
            raise FileNotFoundError(f"发布策略或其绑定的源码不存在: {module_path}")
        return importlib.import_module(module_path)
    resolved = path.resolve()
    if _looks_like_file_path(module_path) and not _is_repo_scoped_strategy_path(resolved, root=Path.cwd().resolve()):
        if not _allow_unsafe_strategy_path_enabled():
            raise PermissionError(f"策略模块路径不在项目目录内：{resolved}")
        logger.warning("loading_strategy_outside_repo path=%s", resolved)
    source = resolved.read_bytes()
    from .source_policy import find_strategy_dependency_issues

    issues = find_strategy_dependency_issues(source.decode("utf-8-sig"))
    if issues:
        raise ValueError("strategy formulas must be self-contained: " + "; ".join(issues))
    digest = hashlib.sha256(source).hexdigest()
    module_name = (
        "strategy_module_" + hashlib.sha256(str(resolved).encode("utf-8")).hexdigest()[:20]
        if _looks_like_file_path(module_path)
        else module_path
    )
    with _SOURCE_LOAD_LOCK:
        previous = sys.modules.get(module_name)
        if not reload_module and getattr(previous, "__strategy_source_sha256__", None) == digest:
            return previous
        spec = importlib.util.spec_from_file_location(module_name, resolved)
        if spec is None:
            raise ImportError(f"无法加载策略模块: {resolved}")
        module = importlib.util.module_from_spec(spec)
        # A new module dictionary preserves old descriptors' function globals.
        # Compile the captured bytes directly; timestamp/size .pyc keys cannot
        # distinguish same-size edits made within a filesystem clock tick.
        sys.modules[module_name] = module
        try:
            exec(compile(source, str(resolved), "exec"), module.__dict__)
        except BaseException:
            if previous is None:
                sys.modules.pop(module_name, None)
            else:
                sys.modules[module_name] = previous
            raise
        module.__strategy_source_sha256__ = digest
        return module


# ---------------------------------------------------------------------------
# Strategy loading & validation
# ---------------------------------------------------------------------------


def load_strategy(module_path: str, *, engine: str = "v1", reload_module: bool = False) -> BaseStrategy:
    """
    动态加载策略模块

    支持:
    1. 模块路径: 'strategy_library.builtin.rsi30_rsi75d'
    2. 文件路径: './my_strategy.py'

    返回:
        BaseStrategy 实例
    """
    return load_strategy_descriptor(module_path, engine=engine, reload_module=reload_module).strategy


def load_strategy_descriptor(
    module_path: str, *, engine: str = "v1", reload_module: bool = False
) -> LoadedStrategyDescriptor:
    """Load and parse one strategy module into a reusable descriptor."""
    if str(engine or "v1").strip().lower() != "v1":
        raise ValueError(f"不支持的策略引擎: {engine}")
    module: Any = import_strategy_module(module_path, reload_module=reload_module)
    strategy = _load_v1_strategy(module, module_path=module_path)
    contract = validate_strategy(strategy)
    return LoadedStrategyDescriptor.build(module_path=module_path, strategy=strategy, module=module, contract=contract)


def _load_v1_strategy(module: ModuleType, *, module_path: str) -> BaseStrategy:
    strategy_cls = getattr(module, "Strategy", None)
    if isinstance(strategy_cls, type) and issubclass(strategy_cls, BaseStrategy):
        return strategy_cls()

    raise ValueError(f"策略模块格式不正确: {module_path}\n需要定义 class Strategy(BaseStrategy)")


def validate_strategy(strategy: BaseStrategy) -> CompleteStrategySpec:
    """
    Validate the static strategy contract exposed by ``STRATEGY_META``.

    This loader intentionally does not execute strategy signal hooks. Behavioral
    validation stays in the dedicated strategy-validation flow so ordinary
    imports and worker warmup do not become heavier or more side-effect-prone.
    """
    meta = strategy.STRATEGY_META
    if not isinstance(meta, dict):
        raise ValueError("STRATEGY_META 必须为 dict。")
    contract_version = str(meta.get("strategy_contract_version") or "").strip()
    if contract_version != ADVANCED_CONTRACT_VERSION:
        mode = str(meta.get("execution_mode", "panel") or "panel").strip().casefold()
        label = "panel contract" if mode == "panel" else "strategy contract"
        raise ValueError(
            f"unsupported {label}: expected {ADVANCED_CONTRACT_VERSION!r}, got {contract_version or '<missing>'!r}"
        )
    semantics = getattr(strategy, "STRATEGY_SEMANTICS", {})
    if semantics is not None and not isinstance(semantics, dict):
        raise ValueError("STRATEGY_SEMANTICS 必须为 dict。")
    description = getattr(strategy, "STRATEGY_DESCRIPTION", {})
    if description is not None and not isinstance(description, dict):
        raise ValueError("STRATEGY_DESCRIPTION 必须为 dict。")
    limits = getattr(strategy, "STRATEGY_LIMITS", {})
    if limits is not None and not isinstance(limits, dict):
        raise ValueError("STRATEGY_LIMITS 必须为 dict。")
    contract = get_complete_strategy_spec(module=strategy)
    from .authoring.requirements import resolve_strategy_requirements

    requirements = resolve_strategy_requirements(
        spec=contract.strategy, strategy=strategy, advanced_spec=contract.advanced
    )
    if not requirements.ready:
        details = "; ".join(
            f"{issue.code}: {issue.message}" for issue in requirements.issues if issue.severity == "error"
        )
        raise ValueError(f"invalid strategy requirements: {details}")
    return contract


__all__ = ["import_strategy_module", "load_strategy", "load_strategy_descriptor", "validate_strategy"]
