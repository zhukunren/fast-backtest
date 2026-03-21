from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any, Mapping

from strategies.base import BaseStrategy
from strategies.factory import create_strategy_class


ROOT = Path(__file__).resolve().parents[2]


def _collect_strategy_meta(module: ModuleType) -> dict[str, Any]:
    meta = dict(getattr(module, "STRATEGY_META", {}) or {})
    if meta:
        return meta
    strategy_cls = getattr(module, "Strategy", None)
    if isinstance(strategy_cls, type) and issubclass(strategy_cls, BaseStrategy):
        return dict(getattr(strategy_cls, "STRATEGY_META", {}) or {})
    return {}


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

    meta = _collect_strategy_meta(module)
    meta["portfolio_num_j"] = int(portfolio_num_j)
    meta["portfolio_num_i"] = int(portfolio_num_i)
    meta["top_n"] = int(portfolio_num_j) * int(portfolio_num_i)
    if extra_meta:
        meta.update(dict(extra_meta))
    module.STRATEGY_META = meta
    strategy_cls = getattr(module, "Strategy", None)
    if isinstance(strategy_cls, type) and issubclass(strategy_cls, BaseStrategy):
        strategy_cls.STRATEGY_META = meta
    return module


def export_strategy_symbols(module: ModuleType) -> dict[str, object]:
    strategy_cls = getattr(module, "Strategy", None)
    if not (isinstance(strategy_cls, type) and issubclass(strategy_cls, BaseStrategy)):
        trade_function = getattr(module, "trade_function", None)
        if not callable(trade_function):
            raise AttributeError("strategy proxy source must define Strategy or trade_function")
        strategy_cls = create_strategy_class(
            trade_function=trade_function,
            strategy_meta=module.STRATEGY_META,
            build_time_ok=getattr(module, "build_time_ok", None),
            build_board_time_ok=getattr(module, "build_board_time_ok", None),
        )

    symbols: dict[str, object] = {
        "Strategy": strategy_cls,
        "STRATEGY_META": strategy_cls.STRATEGY_META,
    }
    trade_function = getattr(module, "trade_function", None)
    if callable(trade_function):
        symbols["trade_function"] = trade_function
    build_time_ok = getattr(module, "build_time_ok", getattr(strategy_cls, "build_time_ok", None))
    if callable(build_time_ok):
        symbols["build_time_ok"] = build_time_ok
    build_board_time_ok = getattr(module, "build_board_time_ok", getattr(strategy_cls, "build_board_time_ok", None))
    if callable(build_board_time_ok):
        symbols["build_board_time_ok"] = build_board_time_ok
    return symbols
