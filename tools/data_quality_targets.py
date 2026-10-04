"""Target command routing for the data-quality audit tool."""

from __future__ import annotations

import os
import sys


def build_audit_env(*, sample_size: int) -> dict[str, str]:
    env = os.environ.copy()
    env["PYDANTIC_VALIDATE"] = "1"
    env["PYDANTIC_VALIDATE_SAMPLE"] = str(int(sample_size))
    env.setdefault("RUN_QUIET", "1")
    return env


def build_audit_command(*, target: str) -> list[str]:
    normalized = str(target or "").strip().lower()
    commands = {
        "offline-smoke": [sys.executable, "tests/test_offline_smoke.py"],
        "pytest-offline-smoke": [sys.executable, "tests/test_offline_smoke.py"],
        "local-source": [
            sys.executable,
            "-m",
            "pytest",
            "tests/test_local_source.py",
            "tests/test_thsindex_local_source.py",
            "-q",
        ],
        "trade-calendar": [
            sys.executable,
            "-m",
            "pytest",
            "tests/test_trade_calendar_tushare.py",
            "tests/test_trade_calendar_offsets.py",
            "-q",
        ],
        "stock-basic": [sys.executable, "-m", "pytest", "tests/test_stock_basic_local.py", "-q"],
        "mysql-boundary-dry-run": [
            sys.executable,
            "-m",
            "pytest",
            "tests/test_mysql_support.py",
            "tests/test_read_daily_aliases.py",
            "tests/test_read_ohlcv_fallback.py",
            "-q",
        ],
        "panel-native-storage": [
            sys.executable,
            "-m",
            "pytest",
            "tests/test_market_panel.py",
            "tests/test_panel_native_index.py",
            "tests/test_panel_native_quote_store.py",
            "-q",
        ],
        "price-frame-quality": [],
        "panel-manifest": [],
        "point-in-time": [],
        "pit-dataset": [],
    }
    try:
        return list(commands[normalized])
    except KeyError as exc:
        raise ValueError(f"unsupported audit target: {target!r}") from exc


__all__ = ["build_audit_command", "build_audit_env"]
