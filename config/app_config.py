"""
配置管理入口（Facade）:
- 配置值模型: config.models
- 基础解析工具: config.parsing
- 各 section 组装: config.sections
"""
from __future__ import annotations

import configparser
from contextlib import contextmanager
from pathlib import Path
import threading
from collections.abc import Callable
from collections.abc import Iterator
from typing import Optional

from core.exceptions import ConfigurationError

from .models import AppConfig, BacktestConfig
from .sections import (
    build_ai,
    build_backtest,
    build_diagnostics,
    build_factors,
    build_joblib,
    build_mysql,
    build_paths,
    build_performance,
    build_portfolio,
    build_run,
    build_strategy,
    build_trade_constraints,
    build_transaction_cost,
    build_tushare,
)

class ConfigCache:
    """Own one cached AppConfig snapshot."""

    def __init__(self) -> None:
        self._cache: Optional[AppConfig] = None
        self._lock = threading.RLock()

    def get(self, loader: Callable[[], AppConfig], *, reload: bool = False) -> AppConfig:
        with self._lock:
            if reload or self._cache is None:
                self._cache = loader()
            return self._cache

    def clear(self) -> None:
        with self._lock:
            self._cache = None

    def peek(self) -> Optional[AppConfig]:
        with self._lock:
            return self._cache

    def replace(self, config: Optional[AppConfig]) -> Optional[AppConfig]:
        with self._lock:
            previous = self._cache
            self._cache = config
            return previous


_CONFIG_CACHE_STATE = ConfigCache()


def create_config_cache() -> ConfigCache:
    """Create an isolated config cache for tests or explicit embedding."""
    return ConfigCache()


def _resolve_config_roots() -> tuple[Path, Path]:
    config_dir = Path(__file__).resolve().parent
    return config_dir, config_dir.parent


def _iter_config_candidate_paths(config_dir: Path, repo_root: Path) -> tuple[Path, ...]:
    return (
        config_dir / "config.ini",
        config_dir / "config.local.ini",
        repo_root / "config.ini",
        repo_root / "config.local.ini",
    )


def _build_parser(config_dir: Path, repo_root: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(
        interpolation=None,
        inline_comment_prefixes=("#", ";"),
    )
    parser.read([str(path) for path in _iter_config_candidate_paths(config_dir, repo_root)], encoding="utf-8")
    return parser


def _build_section(name: str, fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        raise ConfigurationError(f"load_config.{name} 解析失败: {exc}") from exc


def _iter_section_specs(*, repo_root: Path, backtest: BacktestConfig) -> tuple[tuple[str, object, dict[str, object]], ...]:
    return (
        ("paths", build_paths, {"repo_root": repo_root}),
        ("run", build_run, {}),
        ("joblib", build_joblib, {}),
        ("performance", build_performance, {}),
        ("strategy", build_strategy, {}),
        ("mysql", build_mysql, {}),
        ("tushare", build_tushare, {"backtest": backtest}),
        ("ai", build_ai, {}),
        ("diagnostics", build_diagnostics, {}),
        ("factors", build_factors, {}),
        ("transaction_cost", build_transaction_cost, {}),
        ("portfolio", build_portfolio, {}),
        ("trade_constraints", build_trade_constraints, {}),
    )


def _load_sections(parser: configparser.ConfigParser, *, repo_root: Path) -> dict[str, object]:
    backtest = _build_section("backtest", build_backtest, parser)
    sections = {"backtest": backtest}
    for name, fn, kwargs in _iter_section_specs(repo_root=repo_root, backtest=backtest):
        sections[name] = _build_section(name, fn, parser, **kwargs)
    return sections


def load_config() -> AppConfig:
    try:
        config_dir, repo_root = _resolve_config_roots()
        parser = _build_parser(config_dir, repo_root)
        return AppConfig(**_load_sections(parser, repo_root=repo_root))
    except ConfigurationError:
        raise
    except Exception as exc:
        raise ConfigurationError(f"load_config 失败: {exc}") from exc


def get_config(*, reload: bool = False, cache: ConfigCache | None = None) -> AppConfig:
    """
    Return a cached config snapshot.

    Environment or file changes made after the first call are not observed
    until `reload=True` is requested. This keeps ordinary call sites cheap and
    makes cache refresh an explicit boundary.
    """
    cache_state = _CONFIG_CACHE_STATE if cache is None else cache
    return cache_state.get(load_config, reload=reload)


def clear_config_cache(*, cache: ConfigCache | None = None) -> None:
    """Clear a config snapshot cache for tests or explicit reload boundaries."""
    cache_state = _CONFIG_CACHE_STATE if cache is None else cache
    cache_state.clear()


def replace_config_cache(
    config: Optional[AppConfig],
    *,
    cache: ConfigCache | None = None,
) -> Optional[AppConfig]:
    """Replace a config cache snapshot and return the previous value."""
    cache_state = _CONFIG_CACHE_STATE if cache is None else cache
    return cache_state.replace(config)


@contextmanager
def config_cache_scope(config: AppConfig, *, cache: ConfigCache | None = None) -> Iterator[None]:
    """Temporarily expose a config object through a config cache."""
    cache_state = _CONFIG_CACHE_STATE if cache is None else cache
    previous = cache_state.replace(config)
    try:
        yield
    finally:
        cache_state.replace(previous)
