"""Private subprocess boundary for the scheduled refresh supervisor."""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path


def check_trading_day(day: str) -> bool:
    from config import get_config
    from data.tushare_client import create_tushare_client, resolve_required_tushare_token

    token = resolve_required_tushare_token(cfg=get_config())
    calendar = create_tushare_client(token, timeout=30).trade_cal(
        exchange="SSE", start_date=day, end_date=day, fields="cal_date,is_open"
    )
    if calendar is None or not {"cal_date", "is_open"}.issubset(calendar.columns):
        raise RuntimeError("Exchange calendar response missing; refusing to assume a holiday")
    rows = calendar.loc[calendar["cal_date"].astype(str).str.replace("-", "", regex=False) == day]
    values = set(rows["is_open"].astype(str))
    if len(rows) != 1 or values not in ({"0"}, {"1"}):
        raise RuntimeError("Exchange calendar response ambiguous or empty")
    return values == {"1"}


def run_backtests(request: dict) -> None:
    from web.library import cache_publication as library_cache_publication
    from web.library import metadata as library_metadata
    from web.library import runtime as library_runtime
    from web.library.queue_runtime import run_queued_library_task
    from web.library.runtime import _preflight_library_backtest_windows
    from web.tasks.backtest_queue import WebBacktestQueue, WebWorkerSettings
    from web.tasks.coordinator import SharedProgressState
    from web.tasks.lease import TaskLeaseBinding
    from web.tasks.store import SQLiteTaskStore

    for module in (library_metadata, library_runtime, library_cache_publication):
        module.LIBRARY_ROOT = Path(request["library_root"]).resolve()

    binding = dict(request["binding"])
    binding["state_db"] = Path(binding["state_db"])
    lease = SharedProgressState.attach_worker(TaskLeaseBinding(**binding))
    settings = replace(
        WebWorkerSettings.from_environment(),
        workers=1,
        max_jobs_per_worker=1,
        timeout_sec=request["strategy_timeout"],
        resource_wait_sec=request["resource_wait"],
    )
    names, dates = request["names"], request["dates"]
    windows = _preflight_library_backtest_windows(names, date_overrides=dates)
    if any(window["end_time"] != request["day"] for window in windows.values()):
        raise RuntimeError("Effective backtest date does not reach the scheduled trading day")
    run_queued_library_task(
        owner=WebBacktestQueue(SQLiteTaskStore(binding["state_db"], lease_timeout_sec=binding["lease_timeout_sec"])),
        lease=lease,
        names=names,
        dates=dates,
        windows=windows,
        settings=settings,
    )


def main() -> int:
    from data.tushare_client import redact_tushare_error, resolve_required_tushare_token

    mode, path = sys.argv[1:]
    request = json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        if mode == "calendar":
            result = {"day": request["day"], "is_open": check_trading_day(request["day"])}
            Path(request["result_path"]).write_text(json.dumps(result), encoding="utf-8")
        elif mode == "backtest":
            run_backtests(request)
        else:
            raise ValueError("Unknown scheduled worker phase")
    except Exception as exc:
        try:
            token = resolve_required_tushare_token()
        except Exception:
            token = ""
        print(redact_tushare_error(exc, token=token), file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
