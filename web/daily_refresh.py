"""Trading-day refresh: bounded data update followed by serial Web backtests."""

from __future__ import annotations

import argparse
import hashlib
import json
import signal
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from web.maintenance_common import PROJECT_ROOT, MaintenanceTask, run_command

STATE_ROOT = PROJECT_ROOT / "output" / "daily-refresh"
SHANGHAI = ZoneInfo("Asia/Shanghai")


@dataclass(frozen=True)
class RefreshSettings:
    attempts: int = 3
    retry_delay: float = 60
    update_timeout: float = 3600
    update_idle: float = 600
    strategy_timeout: float = 900
    resource_wait: float = 600
    busy_wait: float = 1800
    batch_timeout: float = 14400


class RefreshCancelled(RuntimeError):
    """User cancellation must not be converted into an automatic retry."""


def scheduled_day(now: datetime | None = None) -> str:
    local = (now or datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    if local.hour < 20:
        local -= timedelta(days=1)
    return local.strftime("%Y%m%d")


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    temporary.replace(path)


def strategy_dates(day: str) -> dict[str, dict[str, str]]:
    from core.strategy_catalog import publication_directories
    from web.cache_generation import resolve_current_web_cache, web_cache_current_pointer_path
    from web.library_metadata import _WEB_BACKTEST_START, LIBRARY_ROOT, _parse_strategy_config

    result = {}
    for directory in publication_directories(LIBRARY_ROOT):
        cfg = _parse_strategy_config(directory / "config.ini")
        start = cfg.get("backtest.start_time") or _WEB_BACKTEST_START
        snapshot = resolve_current_web_cache(directory) if web_cache_current_pointer_path(directory).is_file() else None
        if snapshot is not None:
            meta = json.loads(snapshot.artifact_path("meta.json").read_text(encoding="utf-8"))
            start = meta.get("backtest", {}).get("start_time") or start
        start = datetime.strptime(str(start).replace("-", ""), "%Y%m%d").strftime("%Y%m%d")
        result[directory.name] = {"start_time": start, "end_time": day}
    if not result:
        raise RuntimeError("No installed Web strategies found")
    return result


def _market_date() -> str:
    from web.maintenance_common import _latest_market_trade_date

    return str(_latest_market_trade_date() or "").replace("-", "")


def strategy_versions(names: list[str]) -> dict[str, str]:
    from core.strategy_catalog import published_source
    from web.library_metadata import LIBRARY_ROOT

    versions = {}
    for name in names:
        digest = hashlib.sha256()
        directory = LIBRARY_ROOT / name
        for filename, path in (
            ("config.ini", directory / "config.ini"),
            ("strategy.py", published_source(directory, library=LIBRARY_ROOT.parent)),
        ):
            digest.update(filename.encode())
            digest.update(path.read_bytes() if path is not None and path.is_file() else b"missing")
        versions[name] = digest.hexdigest()
    return versions


def wait_for_owner(acquire: Callable, timeout: float):
    from web.backtest_queue import BacktestQueueError

    deadline = time.monotonic() + timeout
    announced = False
    while True:
        try:
            lease = acquire()
            if lease is not None:
                return lease
        except BacktestQueueError as exc:
            if exc.status_code not in {409, 429}:
                raise
        if not announced:
            print("Waiting for existing Web task; its processes will remain owned by that task", flush=True)
            announced = True
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Existing Web task did not release maintenance exclusion within {timeout:g}s")
        time.sleep(min(2, max(0, deadline - time.monotonic())))


def _finish_owned(lease, *, error: str = "") -> None:
    from web.task_lease import TaskOwnershipError

    try:
        if error:
            lease.update_metadata(failed=True, error=error)
        lease.finish()
    except TaskOwnershipError:
        pass
    finally:
        lease.stop_heartbeat()


class DailyRefresh:
    def __init__(self, day: str, *, root: Path = STATE_ROOT, settings: RefreshSettings = RefreshSettings()):
        self.day = day
        self.root = root
        self.settings = settings
        self.directory = root / day
        previous_path = self.directory / "status.json"
        self.recovery = json.loads(previous_path.read_text(encoding="utf-8")) if previous_path.is_file() else {}
        if self.recovery.get("status") != "running":
            self.recovery = {}
        self.state: dict[str, Any] = {
            **self.recovery,
            "day": day,
            "status": "running",
            "started_at": datetime.now(SHANGHAI).isoformat(),
            "settings": asdict(settings),
            "attempts": list(self.recovery.get("attempts", [])),
            "successful": list(self.recovery.get("successful", [])),
            "recovered_from_interruption": bool(self.recovery),
        }

    def save(self, **values) -> None:
        self.state.update(values, updated_at=datetime.now(SHANGHAI).isoformat())
        write_json(self.directory / "status.json", self.state)
        write_json(self.root / "latest.json", self.state)

    def record(self, phase: str, attempt: int, result: dict) -> None:
        self.state["attempts"].append({"phase": phase, "attempt": attempt, **result})
        self.save()
        print(f"{self.day} {phase} attempt={attempt} status={result['status']}", flush=True)

    def pause(self, attempt: int) -> None:
        delay = self.settings.retry_delay * attempt
        print(f"Owned processes reaped; retrying in {delay:g}s", flush=True)
        time.sleep(delay)

    def worker(self, phase: str, payload: dict, *, timeout: float, **kwargs) -> dict:
        with tempfile.TemporaryDirectory(prefix="daily-refresh-") as temporary:
            request = Path(temporary) / "request.json"
            request.touch(mode=0o600)
            write_json(request, payload)
            # write_json replaces the file; keep lease credentials private.
            request.chmod(0o600)
            return run_command(
                MaintenanceTask(
                    phase, phase, (sys.executable, "-u", "-m", "web.daily_refresh_worker", phase, str(request))
                ),
                timeout=timeout,
                **kwargs,
            )

    def calendar(self) -> bool:
        result_path = self.directory / "calendar.json"
        for attempt in range(1, self.settings.attempts + 1):
            result_path.unlink(missing_ok=True)
            result = self.worker("calendar", {"day": self.day, "result_path": str(result_path)}, timeout=90)
            self.record("calendar", attempt, result)
            if result["status"] == "completed":
                return bool(json.loads(result_path.read_text(encoding="utf-8"))["is_open"])
            if attempt < self.settings.attempts:
                self.pause(attempt)
        raise RuntimeError("Exchange calendar unavailable after three attempts")

    def update_once(self) -> dict:
        from web.maintenance_common import start_maintenance_task
        from web.maintenance_data import build_data_update_tasks

        lease = wait_for_owner(lambda: start_maintenance_task(total=1), self.settings.busy_wait)
        try:
            lease.update_metadata(task_kind="data_update", scheduled_day=self.day)
            if _market_date() >= self.day:
                result = {"status": "completed", "detail": "Market panel already reaches target day"}
            else:
                with tempfile.TemporaryDirectory(prefix="daily-panel-progress-") as temporary:
                    progress_path = Path(temporary) / "progress.json"
                    task = build_data_update_tasks({"max_workers": 2})[0]
                    task = replace(
                        task,
                        command=(
                            *task.command,
                            "--end-date",
                            self.day,
                            "--progress-json",
                            str(progress_path),
                            "--tushare-timeout",
                            "30",
                        ),
                    )
                    previous = None

                    def activity():
                        nonlocal previous
                        try:
                            progress = json.loads(progress_path.read_text(encoding="utf-8"))
                        except (FileNotFoundError, json.JSONDecodeError):
                            return previous
                        if progress != previous:
                            lease.update_metadata(data_progress=progress)
                            previous = progress
                        return progress

                    result = run_command(
                        task,
                        timeout=self.settings.update_timeout,
                        idle_timeout=self.settings.update_idle,
                        activity=activity,
                        on_tick=lease.checkpoint,
                        on_output=lambda out, err: lease.update_metadata(data_log={"stdout": out, "stderr": err}),
                    )
            if result["status"] == "completed" and _market_date() < self.day:
                result = {**result, "status": "failed", "error": "Published market data is older than target day"}
            lease.append_result(result)
            return result
        finally:
            _finish_owned(lease)

    def update(self) -> None:
        for attempt in range(1, self.settings.attempts + 1):
            try:
                result = self.update_once()
            except TimeoutError as exc:
                result = {"status": "failed", "error": str(exc)}
            self.record("data_update", attempt, result)
            if result["status"] == "completed":
                return
            if attempt < self.settings.attempts:
                self.pause(attempt)
        raise RuntimeError("Market update failed; backtests were not started")

    def backtest_once(self, names: list[str], dates: dict) -> tuple[dict, dict]:
        from web.backtest_queue import WebBacktestQueue, WebWorkerSettings
        from web.library_metadata import LIBRARY_ROOT
        from web.task_states import BACKTEST_PROGRESS

        if _market_date() < self.day:
            raise RuntimeError("Market data changed and no longer reaches target day")
        settings = replace(WebWorkerSettings.from_environment(), workers=1, max_jobs_per_worker=1)
        owner = WebBacktestQueue(BACKTEST_PROGRESS.task_store)
        lease = wait_for_owner(lambda: owner.enqueue(names, settings), self.settings.busy_wait)
        self.save(task_id=lease.task_id)
        previous = None

        def activity():
            nonlocal previous
            progress = owner.get(lease.task_id) or {}
            if progress.get("cancelled") or progress.get("cancellation_requested"):
                raise RefreshCancelled("Scheduled backtest was cancelled; automatic retries stopped")
            signature = (progress.get("current"), progress.get("completed"), progress.get("status"))
            if signature != previous:
                self.save(progress=progress)
                print(f"Backtest {progress.get('completed', 0)}/{len(names)} {progress.get('current', '')}", flush=True)
                previous = signature
            return signature

        try:
            binding = asdict(lease.worker_binding())
            result = self.worker(
                "backtest",
                {
                    "day": self.day,
                    "library_root": str(LIBRARY_ROOT.resolve()),
                    "names": names,
                    "dates": dates,
                    "binding": binding,
                    "strategy_timeout": self.settings.strategy_timeout,
                    "resource_wait": self.settings.resource_wait,
                },
                timeout=self.settings.batch_timeout,
                idle_timeout=self.settings.strategy_timeout + 120,
                activity=activity,
            )
        finally:
            # run_command has reaped the process tree before we release ownership.
            current = owner.get(lease.task_id) or {}
            if current.get("running") and current.get("cancellation_requested"):
                lease.cancel(reason="user_cancelled")
            _finish_owned(lease)
            owner.slot_count()
        progress = owner.get(lease.task_id) or {}
        if progress.get("cancelled") or progress.get("cancellation_requested"):
            raise RefreshCancelled("Scheduled backtest was cancelled; automatic retries stopped")
        return result, progress

    def backtests(self, dates: dict) -> None:
        successes: set[str] = set()
        versions = strategy_versions(list(dates))
        if self.recovery.get("dates") == dates:
            candidates = set(self.recovery.get("successful", []))
            candidates.update(
                item["name"]
                for item in self.recovery.get("progress", {}).get("results", [])
                if item.get("status") in {"completed", "no_signal"} and not item.get("error")
            )
            successes = {
                name
                for name in candidates
                if name in dates and self.recovery.get("versions", {}).get(name) == versions[name]
            }
        pending = [name for name in dates if name not in successes]
        self.save(versions=versions, successful=sorted(successes, key=str.casefold), pending=pending)
        for attempt in range(1, self.settings.attempts + 1):
            if not pending:
                return
            try:
                result, progress = self.backtest_once(pending, dates)
            except TimeoutError as exc:
                result, progress = {"status": "failed", "error": str(exc)}, {}
            for item in progress.get("results", []):
                if (
                    item.get("status") in {"completed", "no_signal"}
                    and not item.get("error")
                    and item.get("name") in pending
                ):
                    successes.add(item["name"])
            pending = [name for name in dates if name not in successes]
            self.save(successful=sorted(successes, key=str.casefold), pending=pending, progress=progress)
            self.record("backtest", attempt, {**result, "status": "failed" if pending else "completed"})
            if not pending:
                return
            if attempt < self.settings.attempts:
                self.pause(attempt)
        raise RuntimeError(f"{len(pending)} strategies still failed after three attempts")

    def run(self) -> None:
        self.save(phase="calendar")
        try:
            if not self.calendar():
                self.save(status="skipped", reason="exchange_closed", phase="finished")
                return
            self.save(phase="data_update")
            self.update()
            dates = strategy_dates(self.day)
            self.save(phase="backtest", dates=dates, total=len(dates))
            self.backtests(dates)
            self.save(status="completed", phase="finished")
        except BaseException as exc:
            self.save(
                status="cancelled" if isinstance(exc, (RefreshCancelled, KeyboardInterrupt)) else "failed",
                error=str(exc),
            )
            raise


def main(argv: list[str] | None = None) -> int:
    import fcntl

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", help="Explicit YYYYMMDD target; default is the most recent 20:00 Shanghai date")
    parser.add_argument("--plan", action="store_true", help="Show local dates and limits without network or tasks")
    args = parser.parse_args(argv)
    day = datetime.strptime(args.date or scheduled_day(), "%Y%m%d").strftime("%Y%m%d")
    if args.plan:
        print(
            json.dumps(
                {"day": day, "settings": asdict(RefreshSettings()), "dates": strategy_dates(day)},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    STATE_ROOT.mkdir(parents=True, exist_ok=True)
    with (STATE_ROOT / ".lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Daily refresh already running", flush=True)
            return 0
        previous_path = STATE_ROOT / day / "status.json"
        if previous_path.is_file():
            previous = json.loads(previous_path.read_text(encoding="utf-8"))
            if previous.get("status") in {"completed", "skipped"}:
                print(f"{day} already {previous['status']}; no duplicate refresh", flush=True)
                return 0

        def terminate(_signum, _frame):
            raise KeyboardInterrupt("Scheduled service stopped")

        signal.signal(signal.SIGTERM, terminate)
        try:
            DailyRefresh(day).run()
        except (Exception, KeyboardInterrupt) as exc:
            print(str(exc), file=sys.stderr, flush=True)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
