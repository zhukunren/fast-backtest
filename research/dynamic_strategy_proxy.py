from __future__ import annotations

import os
from pathlib import Path

from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


def _require_env(name: str) -> str:
    value = str(os.environ.get(name, "")).strip()
    if not value:
        raise ValueError(f"missing required env: {name}")
    return value


def _optional_env(name: str) -> str | None:
    value = str(os.environ.get(name, "")).strip()
    return value or None


def _int_env(name: str, default: int) -> int:
    value = str(os.environ.get(name, "")).strip()
    if not value:
        return default
    return int(value)


alias = _optional_env("SP_ALIAS")
source_module = _optional_env("SP_SOURCE_MODULE")
source_path = _optional_env("SP_SOURCE_PATH")

if not alias:
    alias = source_module or source_path or "dynamic_strategy_proxy"
    alias = alias.replace("\\", "_").replace("/", "_").replace(".", "_")

if source_path:
    source_path = str(Path(source_path))

_source = load_strategy_proxy(
    alias=alias,
    source_module=source_module,
    source_path=source_path,
    portfolio_num_j=_int_env("SP_PORTFOLIO_J", 3),
    portfolio_num_i=_int_env("SP_PORTFOLIO_I", 2),
)

globals().update(export_strategy_symbols(_source))


