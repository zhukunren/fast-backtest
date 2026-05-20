from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from config import apply_config_overrides, get_config
from tests_support.env import temporary_env
from tests_support.offline_smoke_support import (
    OFFLINE_SMOKE_STOCK_CODE,
    prepare_sample_data,
    with_test_env,
)


def offline_runtime_overrides(
    runtime_data: Path,
    *,
    engine: str,
    v2_runner_mode: str = "interleaved",
) -> dict[str, object]:
    return {
        "mysql.daily_fields": (),
        "run.engine": engine,
        "run.v2_runner_mode": v2_runner_mode,
        "diagnostics.enabled": False,
        "diagnostics.multi_start_enabled": False,
        "backtest.start_time": "20250102",
        "backtest.end_time": "20250331",
        "paths.data_root": runtime_data,
        "paths.signal_data": runtime_data / "signals",
        "paths.stock_data": runtime_data / "stocks",
        "paths.trade_data": runtime_data / "trades",
        "paths.return_date": runtime_data / "returns",
        "paths.return_date_with_returns": runtime_data / "returns_wr",
        "paths.net_value_unique_date": runtime_data / "nv",
    }


def offline_runtime_default_overrides(runtime_data: Path) -> dict[str, object]:
    overrides = dict(offline_runtime_overrides(runtime_data, engine="v2"))
    overrides.pop("run.engine", None)
    return overrides


def load_offline_runtime_cfg(sample_dir: Path, *, engine: str, v2_runner_mode: str = "interleaved"):
    runtime_data = sample_dir / "runtime_data"
    return apply_config_overrides(
        get_config(reload=True),
        offline_runtime_overrides(runtime_data, engine=engine, v2_runner_mode=v2_runner_mode),
    )


def load_offline_runtime_default_cfg(sample_dir: Path):
    runtime_data = sample_dir / "runtime_data"
    return apply_config_overrides(
        get_config(reload=True),
        offline_runtime_default_overrides(runtime_data),
    )


@contextmanager
def offline_runtime_env(sample_dir: Path, *, engine: str, v2_runner_mode: str = "interleaved") -> Iterator[None]:
    prepare_sample_data(sample_dir)
    runtime_data = sample_dir / "runtime_data"
    with with_test_env(sample_dir):
        with temporary_env(
            {
                "DATA_ROOT": str(runtime_data),
                "RUN_ENGINE": engine,
                "RUN_V2_RUNNER_MODE": v2_runner_mode,
                "MYSQL_DAILY_FIELDS": ",",
                "DAILY_FIELDS": ",",
                "DIAGNOSTICS_ENABLED": "0",
                "DIAGNOSTICS_MULTI_START_ENABLED": "0",
            },
            reload_config=True,
        ):
            yield


@contextmanager
def offline_runtime_default_env(sample_dir: Path) -> Iterator[None]:
    prepare_sample_data(sample_dir)
    runtime_data = sample_dir / "runtime_data"
    with with_test_env(sample_dir):
        with temporary_env(
            {
                "DATA_ROOT": str(runtime_data),
                "RUN_ENGINE": None,
                "MYSQL_DAILY_FIELDS": ",",
                "DAILY_FIELDS": ",",
                "DIAGNOSTICS_ENABLED": "0",
                "DIAGNOSTICS_MULTI_START_ENABLED": "0",
            },
            reload_config=True,
        ):
            yield


__all__ = [
    "OFFLINE_SMOKE_STOCK_CODE",
    "load_offline_runtime_default_cfg",
    "load_offline_runtime_cfg",
    "offline_runtime_default_env",
    "offline_runtime_default_overrides",
    "offline_runtime_env",
    "offline_runtime_overrides",
]
