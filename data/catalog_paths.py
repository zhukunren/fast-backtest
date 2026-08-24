"""Resolve local stock metadata and trading-calendar sidecars."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from core.exceptions import ConfigurationError


ConfigLoader = Callable[[], object]
STOCK_BASIC_FILENAME = "stock_basic.csv"
TRADE_CALENDAR_FILENAME = "trade_calendar.csv"


def _fixture_data_dir() -> Path | None:
    raw = os.environ.get("LOCAL_DATA_DIR") or os.environ.get("SAMPLE_DATA_DIR")
    return Path(raw).expanduser().resolve() if raw else None


def _resolve_cfg(*, cfg, config_loader: ConfigLoader | None):
    if cfg is not None:
        return cfg
    if config_loader is not None:
        return config_loader()
    raise ConfigurationError(
        "无法定位本地数据目录：请显式传入 cfg，或设置 LOCAL_DATA_DIR/SAMPLE_DATA_DIR。"
    )


def _resolve_panel_parent(*, cfg, config_loader: ConfigLoader | None) -> Path:
    resolved_cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    panel = getattr(resolved_cfg, "panel", None)
    raw_panel_path = str(getattr(panel, "path", "") or "data/panel_cache/stock_daily.parquet").strip()
    panel_path = Path(raw_panel_path).expanduser()
    if not panel_path.is_absolute():
        paths = getattr(resolved_cfg, "paths", None)
        repo_root = getattr(paths, "repo_root", None) or getattr(resolved_cfg, "repo_root", None)
        panel_path = Path(repo_root or Path.cwd()) / panel_path
    resolved = panel_path.resolve()
    # ``data.market_panel`` accepts both a single parquet file and a parquet
    # dataset directory. Sidecars belong beside the dataset in either form:
    # a file uses its parent, while a directory uses itself.
    if resolved.exists() and resolved.is_dir():
        return resolved
    if resolved.exists() and resolved.is_file():
        return resolved.parent
    if resolved.suffix.casefold() == ".parquet":
        return resolved.parent
    # A non-existent path without a suffix is conventionally a dataset
    # directory (for example ``stock_daily``), so keep it as the sidecar root.
    if not resolved.suffix:
        return resolved
    return resolved.parent


def _resolve_catalog_path(
    filename: str,
    *,
    explicit_env: str,
    cfg=None,
    config_loader: ConfigLoader | None = None,
) -> Path:
    fixture_dir = _fixture_data_dir()
    if fixture_dir is not None:
        return fixture_dir / filename

    explicit = str(os.environ.get(explicit_env) or "").strip()
    if explicit:
        return Path(explicit).expanduser().resolve()

    return _resolve_panel_parent(cfg=cfg, config_loader=config_loader) / filename


def resolve_stock_basic_path(*, cfg=None, config_loader: ConfigLoader | None = None) -> Path:
    return _resolve_catalog_path(
        STOCK_BASIC_FILENAME,
        explicit_env="STOCK_BASIC_PATH",
        cfg=cfg,
        config_loader=config_loader,
    )


def resolve_trade_calendar_path(*, cfg=None, config_loader: ConfigLoader | None = None) -> Path:
    return _resolve_catalog_path(
        TRADE_CALENDAR_FILENAME,
        explicit_env="TRADE_CALENDAR_PATH",
        cfg=cfg,
        config_loader=config_loader,
    )


def prepared_bundle_guidance() -> str:
    return (
        "请获取包含 panel、stock_basic.csv 和 trade_calendar.csv 的完整数据包，"
        "或在已配置 TuShare token 的维护环境运行 python tools/build_panel_parquet.py。"
    )


__all__ = [
    "STOCK_BASIC_FILENAME",
    "TRADE_CALENDAR_FILENAME",
    "prepared_bundle_guidance",
    "resolve_stock_basic_path",
    "resolve_trade_calendar_path",
]
