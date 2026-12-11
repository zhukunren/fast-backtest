from __future__ import annotations

import configparser
import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import MutableMapping


def try_test_symlink(link: Path, target: Path, *, directory: bool = False) -> bool:
    try:
        link.symlink_to(target, target_is_directory=directory)
    except OSError as error:
        if getattr(error, "winerror", None) != 1314:
            raise
        return False
    return True


def _reload_config_cache() -> None:
    from config import get_config

    get_config(reload=True)


TEST_ISOLATED_ENV_PREFIXES: tuple[str, ...] = (
    "CQRC_",
    "CVSR_",
    "FIXED_REBALANCE_",
    "HOTPATH_",
    "JSHS_",
    "MULTI_STRATEGY_",
    "OFFLINE_SMOKE_",
    "PANEL_",
    "PERF_",
    "PLOTLY_",
    "PIT_SNAPSHOT_",
    "PORTFOLIO_",
    "PRICE_",
    "PROFILE_PANEL_",
    "PROFILE_OFFLINE_",
    "RUN_",
    "TC_",
    "TS_",
    "TUSHARE_",
    "WEB_",
)

TEST_ISOLATED_ENV_KEYS: tuple[str, ...] = (
    "API_MAX_CONCURRENCY",
    "API_MAX_CONCURRENCY_PER_TOKEN",
    "ALLOW_UNSAFE_STRATEGY_PATH",
    "BATCH_SIZE",
    "BACKTEST_OUTPUT_LOCK_TIMEOUT_SEC",
    "CHECK_MISSING_GAPS",
    "CODEX_GIT_IDENTITY_JSON",
    "DAILY_REQUIRED_COLS",
    "DB_CONNECT_TIMEOUT",
    "DB_POOL_GET_TIMEOUT",
    "DB_POOL_SIZE",
    "DRY_RUN",
    "FETCH_PARALLEL_PER_SYMBOL",
    "FILL_EMPTY_DAILY",
    "LOG_TUSHARE_CALLS",
    "MISSING_LOG_LIMIT",
    "MISSING_SCAN_MAX_DAYS",
    "ONLY_UPDATE_MISSING",
    "PRO_BAR_ADJ",
    "SAMPLE_DATA_DIR",
    "STOCK_BASIC_PATH",
    "STRATEGY_DIR",
    "TAG_LOG_PATH",
    "TRADE_CALENDAR_PATH",
    "TRADE_CAL_EXCHANGE",
    "TRANSFORMERS_NO_TF",
    "TUSHARE_TIMEOUT_SEC",
    "STEP_RETRY_DELAY",
    "STEP_RETRY_TIMES",
    "USE_TF",
)


def test_isolated_product_env_keys(environ: Mapping[str, str], *, extra_keys: tuple[str, ...] = ()) -> tuple[str, ...]:
    from config.config_cache import TRACKED_CONFIG_ENV_KEYS

    owned = {*TRACKED_CONFIG_ENV_KEYS, *TEST_ISOLATED_ENV_KEYS, *extra_keys}
    for key in environ:
        if key.startswith(TEST_ISOLATED_ENV_PREFIXES):
            owned.add(key)
    return tuple(sorted((key for key in owned if key in environ), key=str.casefold))


def _dynamic_config_env_keys(repository_root: Path) -> tuple[str, ...]:
    config_dir = repository_root / "config"
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(
        [
            str(config_dir / "config.ini"),
            str(config_dir / "config.local.ini"),
            str(repository_root / "config.ini"),
            str(repository_root / "config.local.ini"),
        ],
        encoding="utf-8",
    )
    keys = {
        str(parser.get(section, option, fallback=fallback) or "").strip()
        for section, option, fallback in (
            ("tushare", "token_env", "TUSHARE_TOKEN"),
            ("tushare", "token_env_alt", "TS_TOKEN"),
        )
    }
    return tuple(sorted((key for key in keys if key), key=str.casefold))


@dataclass(slots=True)
class ProductEnvironmentIsolation:
    environ: MutableMapping[str, str]
    original: dict[str, str]
    dynamic_keys: tuple[str, ...]
    active: bool = True

    def restore(self) -> None:
        if not self.active:
            return
        current_keys = test_isolated_product_env_keys(self.environ, extra_keys=self.dynamic_keys)
        for key in current_keys:
            self.environ.pop(key, None)
        self.environ.update(self.original)
        self.active = False


def isolate_product_environment(
    repository_root: Path, *, environ: MutableMapping[str, str] | None = None
) -> ProductEnvironmentIsolation:
    """Remove inherited product settings before pytest imports test modules."""
    target = os.environ if environ is None else environ
    dynamic_keys = _dynamic_config_env_keys(Path(repository_root))
    keys = test_isolated_product_env_keys(target, extra_keys=dynamic_keys)
    original = {key: target[key] for key in keys}
    for key in keys:
        target.pop(key, None)
    return ProductEnvironmentIsolation(target, original, dynamic_keys)


@contextmanager
def temporary_env(overrides: Mapping[str, object | None], *, reload_config: bool = True) -> Iterator[None]:
    normalized = {
        str(key).strip(): (None if value is None else str(value))
        for key, value in overrides.items()
        if str(key).strip()
    }
    keys = tuple(sorted(normalized, key=str.casefold))
    old_env = {key: os.environ.get(key) for key in keys}

    for key in keys:
        value = normalized[key]
        if value is None or str(value).strip() == "":
            os.environ.pop(key, None)
        else:
            os.environ[key] = str(value)

    if reload_config:
        _reload_config_cache()
    try:
        yield
    finally:
        for key, value in old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        if reload_config:
            _reload_config_cache()


__all__ = ["ProductEnvironmentIsolation", "isolate_product_environment", "temporary_env"]
