from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]


def _load_module_from_path(source_path: str | Path, *, alias: str) -> ModuleType:
    path = Path(source_path)
    if not path.is_absolute():
        path = (ROOT / path).resolve()
    spec = importlib.util.spec_from_file_location(f"strategy_proxy_{alias}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"failed to load strategy source: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_strategy_proxy(
    *,
    alias: str,
    source_module: str | None = None,
    source_path: str | Path | None = None,
    portfolio_num_j: int = 1,
    portfolio_num_i: int = 6,
    extra_meta: Mapping[str, Any] | None = None,
) -> ModuleType:
    if bool(source_module) == bool(source_path):
        raise ValueError("exactly one of source_module/source_path is required")
    if source_module:
        module = importlib.import_module(source_module)
    else:
        module = _load_module_from_path(source_path, alias=alias)

    meta = dict(getattr(module, "STRATEGY_META", {}) or {})
    meta["portfolio_num_j"] = int(portfolio_num_j)
    meta["portfolio_num_i"] = int(portfolio_num_i)
    meta["top_n"] = int(portfolio_num_j) * int(portfolio_num_i)
    if extra_meta:
        meta.update(dict(extra_meta))
    module.STRATEGY_META = meta
    return module


def export_strategy_symbols(module: ModuleType) -> dict[str, object]:
    symbols: dict[str, object] = {
        "STRATEGY_META": module.STRATEGY_META,
        "trade_function": module.trade_function,
    }
    build_time_ok = getattr(module, "build_time_ok", None)
    if callable(build_time_ok):
        symbols["build_time_ok"] = build_time_ok
    build_board_time_ok = getattr(module, "build_board_time_ok", None)
    if callable(build_board_time_ok):
        symbols["build_board_time_ok"] = build_board_time_ok
    return symbols
