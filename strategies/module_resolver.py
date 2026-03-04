"""
Strategy module import helpers.
"""
from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path
from types import ModuleType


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

        module_name = f"strategy_module_{path.stem}"
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise ImportError(f"无法加载策略模块: {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
