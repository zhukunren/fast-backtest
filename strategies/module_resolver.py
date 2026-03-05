"""
Strategy module import helpers.
"""
from __future__ import annotations

import importlib
import importlib.util
import logging
import os
from pathlib import Path
from types import ModuleType

logger = logging.getLogger(__name__)


def _looks_like_file_path(module_path: str) -> bool:
    return (
        "/" in module_path
        or "\\" in module_path
        or module_path.endswith(".py")
    )


def import_strategy_module(module_path: str) -> ModuleType:
    """
    Import strategy from Python module path or file path.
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
        allow_unsafe = os.environ.get("ALLOW_UNSAFE_STRATEGY_PATH", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "y",
            "on",
        }
        if not (str(resolved).startswith(str(root)) or str(resolved).startswith(str(strategies_dir))):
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
