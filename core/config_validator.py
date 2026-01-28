from __future__ import annotations

import datetime as dt
import os
import re
from pathlib import Path
from typing import Tuple, List


def _parse_date(value: str) -> dt.date:
    s = str(value).strip()
    if re.fullmatch(r"\d{8}", s):
        return dt.datetime.strptime(s, "%Y%m%d").date()
    return dt.datetime.fromisoformat(s).date()


def _has_signal_files(signal_dir: Path) -> bool:
    if not signal_dir.exists():
        return False
    try:
        for item in signal_dir.iterdir():
            if item.is_file() and item.name.lower().endswith("_signal.csv"):
                return True
    except Exception:
        return False
    return False


def validate_config(cfg) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []

    # Date range sanity
    try:
        start = _parse_date(cfg.backtest.start_time)
        end = _parse_date(cfg.backtest.end_time)
        if start > end:
            errors.append(f"start_time > end_time ({cfg.backtest.start_time} > {cfg.backtest.end_time})")
    except Exception as e:
        errors.append(f"invalid backtest date range: {e}")

    # Run-stage conflicts
    if not cfg.run.run_backtest:
        signal_dir = Path(cfg.paths.signal_data)
        has_files = _has_signal_files(signal_dir)

        if cfg.run.clear_all_tables or cfg.run.clear_outputs:
            errors.append(
                "run_backtest=0 with clear_outputs/clear_all_tables; "
                "signals will be deleted before reuse."
            )

        if cfg.run.fast_pipeline and not has_files:
            warnings.append(
                "run_backtest=0 + fast_pipeline=1 and no *_signal.csv found; "
                "ensure signal_data exists or provide in-memory signals."
            )
        if (not cfg.run.fast_pipeline) and not has_files:
            warnings.append(
                "run_backtest=0 + fast_pipeline=0 and no *_signal.csv found; "
                "expected signal files under output/signal_data."
            )

    # Tushare availability
    if not cfg.tushare.token:
        warnings.append("tushare.token is empty; stock list/trade calendar fetch may fail.")

    # Plotly dependency
    if cfg.run.plot_net_value:
        try:
            import plotly  # noqa: F401
        except Exception:
            warnings.append("plot_net_value=1 but plotly is not installed; plotting will fail.")

    # Driver sanity
    driver = str(cfg.mysql.driver or "").strip()
    if any(ch in driver for ch in ("#", ";")) or (" " in driver):
        warnings.append(
            f"mysql.driver contains whitespace or comment markers: {driver!r}; "
            "ensure it is a clean value like 'pymysql' or 'mysqldb'."
        )

    # Joblib sanity
    cpu_cnt = os.cpu_count() or 1
    if cfg.joblib.n_jobs <= 0:
        warnings.append(f"n_jobs={cfg.joblib.n_jobs} is non-positive; joblib may fail to start.")
    elif cfg.joblib.n_jobs > cpu_cnt * 2:
        warnings.append(
            f"n_jobs={cfg.joblib.n_jobs} exceeds 2x CPU count ({cpu_cnt}); may slow down due to contention."
        )

    # Extra-cost switches
    if cfg.run.build_trade_segments:
        warnings.append("build_trade_segments=1 adds per-signal segment extraction and slows down runs.")

    # Execution policy validation
    try:
        from core.execution_policy import get_execution_policy

        get_execution_policy(cfg)
    except Exception as e:
        errors.append(f"invalid execution policy: {e}")

    if getattr(cfg.run, "risk_control", False):
        warn_dd = float(getattr(cfg.run, "risk_warn_dd", -0.10))
        danger_dd = float(getattr(cfg.run, "risk_danger_dd", -0.20))
        lock_dd = float(getattr(cfg.run, "risk_lock_dd", -0.30))
        if not (lock_dd <= danger_dd <= warn_dd <= 0):
            warnings.append(
                "risk_control=1 but drawdown thresholds are not ordered: "
                f"lock={lock_dd}, danger={danger_dd}, warn={warn_dd} (expected lock<=danger<=warn<=0)."
            )

    return errors, warnings
