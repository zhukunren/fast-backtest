"""Update the local stock Panel by trading date with bounded-memory merging."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import tempfile
import threading
import time
from concurrent.futures import FIRST_COMPLETED, CancelledError, ThreadPoolExecutor, wait
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import get_config
from core.exceptions import DataSourceError, DataValidationError
from core.runtime.output_lock import output_run_lock
from data.tushare_client import create_tushare_client, redact_tushare_error, resolve_required_tushare_token
from tools._support.data.panel_build_outputs import normalize_panel_frame
from tools._support.data.panel_build_stats import DEFAULT_OUTPUT
from tools._support.data.panel_daily_catalog import fetch_trade_calendar, refresh_security_catalog
from tools._support.data.panel_daily_checkpoint import QueryCheckpoint, write_json
from tools._support.data.panel_daily_sink import DailyBucketSink
from tools._support.data.panel_daily_sources import (
    DEFAULT_STOCK_COLUMNS,
    ENDPOINTS,
    FIELD_SOURCES,
    RAW_FIELDS,
    STOCK_PRICE_FIRST_DATE,
    fetch_endpoint,
    inconsistent_ohlc_mask,
    normalize_response,
)
from tools._support.data.panel_name_history import HistoricalNames, normalize_name_history
from tools._support.data.panel_online_io import (
    atomic_write_frame,
    publish_panel_bundle,
    recover_panel_publication,
    write_daily_sidecars,
    write_manifest,
)
from tools._support.data.panel_online_stream import load_existing_metadata, verify_streamed_panel


class PanelDataWarnings:
    """Persist observed supplier anomalies without retaining all price rows."""

    columns = ("stock_code", "trade_date", "open", "high", "low", "close", "volume_lots", "issue")

    def __init__(self, output: Path):
        self.summary_path = output.with_suffix(".anomalies.json")
        self.csv_path = output.with_suffix(".anomalies.csv")
        self.lock = threading.Lock()
        self.seen_dates = set()
        self.summary = {
            "report_id": f"{os.getpid()}_{time.time_ns()}",
            "count": 0,
            "status": "running",
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
        self._publish()
        with self.csv_path.open("w", encoding="utf-8-sig", newline="") as stream:
            csv.DictWriter(stream, fieldnames=self.columns).writeheader()

    def _publish(self):
        self.summary["updated_at"] = datetime.now(timezone.utc).isoformat()
        write_json(self.summary_path, self.summary)

    def record(self, date, frame):
        if frame.empty:
            return
        with self.lock:
            if date in self.seen_dates:
                return
            bad = frame.loc[inconsistent_ohlc_mask(frame)].sort_values(["trade_date", "ts_code"], kind="mergesort")
            if not bad.empty:
                with self.csv_path.open("a", encoding="utf-8", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=self.columns)
                    for row in bad.itertuples(index=False):
                        writer.writerow(
                            {
                                "stock_code": str(row.ts_code),
                                "trade_date": pd.Timestamp(str(row.trade_date)).strftime("%Y-%m-%d"),
                                **{name: float(getattr(row, name)) for name in ("open", "high", "low", "close")},
                                "volume_lots": float(row.vol),
                                "issue": "开盘或收盘价超出高低价范围" if row.high >= row.low else "最高价低于最低价",
                            }
                        )
                self.summary["count"] += len(bad)
                self._publish()
            self.seen_dates.add(date)

    def finish(self, status):
        with self.lock:
            self.summary["status"] = status
            self._publish()


def report_progress(args, stage: str, **details) -> None:
    if not args.quiet:
        count = f" {details['completed']}/{details['total']} {details.get('unit', '')}" if details.get("total") else ""
        print(f"[PANEL_UPDATE] {stage}{count}", flush=True)
    path = str(getattr(args, "progress_json", "") or "").strip()
    if path:
        try:
            write_json(Path(path), {"stage": stage, "dry_run": bool(args.dry_run), **details})
        except OSError as exc:
            print(f"[PANEL_PROGRESS_WARN] {exc}", file=sys.stderr, flush=True)
            args.progress_json = ""


def wait_for_request(delay, cancelled=None):
    if cancelled is not None:
        if cancelled.wait(max(0.0, delay)):
            raise CancelledError("panel update cancelled after failure")
    elif delay > 0:
        time.sleep(delay)


def resolve_tushare_timeout(raw: object) -> float:
    text = str(raw if raw is not None else os.getenv("TUSHARE_TIMEOUT_SEC", "30")).strip() or "30"
    try:
        timeout = float(text)
    except ValueError as exc:
        raise DataValidationError(f"--tushare-timeout 必须是正数: {raw!r}") from exc
    if timeout <= 0:
        raise DataValidationError(f"--tushare-timeout 必须是正数: {raw!r}")
    return timeout


class VendorRequests:
    def __init__(self, cfg, timeout, *, cancelled=None):
        self.token = resolve_required_tushare_token(cfg=cfg)
        self.client = create_tushare_client(self.token, timeout=resolve_tushare_timeout(timeout))
        self.lock = threading.Lock()
        self.next_allowed = 0.0
        self.endpoint_next = {}
        self.cancelled = cancelled
        self.interval = max(0.0, float(os.getenv("PANEL_TUSHARE_MIN_INTERVAL_SEC", "0.2")))

    def __call__(self, endpoint, **query):
        attempts = max(1, int(os.getenv("PANEL_TUSHARE_RETRY_ATTEMPTS", "3")))
        trade_date = query.get("trade_date")
        target = f"{endpoint} trade_date={trade_date}" if trade_date else endpoint
        for attempt in range(attempts):
            wait_for_request(0, self.cancelled)
            with self.lock:
                now = time.monotonic()
                due = max(now, self.next_allowed, self.endpoint_next.get(endpoint, 0.0))
                delay = due - now
                self.next_allowed = due + self.interval
                self.endpoint_next[endpoint] = due + (
                    max(self.interval, 0.32) if endpoint == "namechange" else self.interval
                )
            wait_for_request(delay, self.cancelled)
            try:
                return getattr(self.client, endpoint)(**query)
            except Exception as exc:
                wait_for_request(0, self.cancelled)
                message = redact_tushare_error(exc, token=self.token)
                if (
                    "API 2002:" in message
                    or any(text in message for text in ("没有接口", "权限", "token不对", "无效token"))
                    or attempt + 1 == attempts
                ):
                    raise DataSourceError(f"{target}: {message}") from None
                print(f"[PANEL_RETRY] {target} {attempt + 1}/{attempts}: {message}", flush=True)
                if "频率超限" in message or "每分钟" in message:
                    with self.lock:
                        self.endpoint_next[endpoint] = max(
                            self.endpoint_next.get(endpoint, 0.0), time.monotonic() + 61.0
                        )
                wait_for_request(
                    min(30.0, float(os.getenv("PANEL_TUSHARE_RETRY_DELAY_SEC", "1")) * 2**attempt), self.cancelled
                )


def normalize_date(value) -> str:
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(value).strip(), fmt).strftime("%Y%m%d")
        except ValueError:
            pass
    raise DataValidationError(f"invalid date: {value!r}")


def bounded_dates(dates, fetch, *, workers: int, cancelled=None):
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="panel-daily") as executor:
        items = iter(dates)
        pending = {}
        for date in items:
            pending[executor.submit(fetch, date)] = date
            if len(pending) >= workers:
                break
        try:
            while pending:
                done, _ = wait(pending, return_when=FIRST_COMPLETED)
                for future in sorted(done, key=lambda item: pending[item]):
                    date = pending.pop(future)
                    yield date, future.result()
                    following = next(items, None)
                    if following is not None:
                        pending[executor.submit(fetch, following)] = following
        except BaseException:
            if cancelled is not None:
                cancelled.set()
            for future in pending:
                future.cancel()
            raise


def daily_bundle(fetch, date, *, fields, force):
    raw, _ = fetch("daily", {"trade_date": date}, force=force)
    if raw.empty:
        return pd.DataFrame(columns=DEFAULT_STOCK_COLUMNS)
    raw = raw.loc[
        raw["ts_code"].str.lstrip("T").str.startswith(("0", "3", "6")) | raw["ts_code"].str.endswith(".BJ")
    ].copy()
    prices = raw.rename(columns={"ts_code": "stock_code", "vol": "volume"}).reset_index(drop=True)
    prices["volume"] = prices["volume"].astype(float) * 100.0
    keys = pd.MultiIndex.from_frame(prices[["stock_code", "trade_date"]])
    for endpoint, columns in (
        ("adj_factor", ("adj_factor",)),
        ("daily_basic", ("float_share", "total_share")),
        ("moneyflow", ("net_mf_amount",)),
        ("stk_limit", ("up_limit", "down_limit")),
    ):
        wanted = [column for column in columns if column in fields]
        if not wanted:
            continue
        if date < ENDPOINTS[endpoint].first_date:
            for column in wanted:
                prices[column] = np.nan
            continue
        frame, _ = fetch(endpoint, {"trade_date": date}, force=force)
        aligned = frame.set_index(["ts_code", "trade_date"]).reindex(keys)
        for column in wanted:
            prices[column] = pd.to_numeric(aligned[column], errors="raise").to_numpy(dtype=float)
            if endpoint == "stk_limit":
                prices.loc[prices[column].eq(0), column] = np.nan
    prices["stock_name"] = pd.Series(pd.NA, index=prices.index, dtype="string")
    return normalize_panel_frame(prices, incomplete_ohlcv_policy="reject")


def collect_name_history(fetch, catalog, cache_path, *, mode, quiet, refresh=False):
    codes = set(catalog["stock_code"].astype(str))
    old = pd.read_parquet(cache_path) if mode != "full" and cache_path.is_file() else None
    if old is not None and mode != "repair":
        today = datetime.now().date()
        cutoff = (today - timedelta(days=7)).strftime("%Y%m%d")
        try:
            recent, _ = fetch("namechange", {"start_date": cutoff, "end_date": today.strftime("%Y%m%d")}, force=True)
            codes = (codes - set(old["stock_code"].astype(str))) | set(recent["ts_code"].astype(str))
        except (DataSourceError, DataValidationError):
            refresh = True
    parts = []
    records = 0
    for completed, (_, raw) in enumerate(
        bounded_dates(
            sorted(codes, key=str.casefold),
            lambda code: fetch("namechange", {"ts_code": code}, force=refresh)[0],
            workers=4,
        ),
        1,
    ):
        if not raw.empty:
            parts.append(raw)
            records += len(raw)
        if records > 500_000:
            raise DataValidationError("name metadata exceeds its bounded record budget")
        if not quiet and completed % 100 == 0:
            print(f"[PANEL_NAMES] {completed}/{len(codes)} securities", flush=True)
    raw = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=ENDPOINTS["namechange"].fields)
    history = normalize_name_history(raw, allow_conflicts=True)
    if old is not None:
        history = pd.concat([old.loc[~old["stock_code"].isin(codes)], history], ignore_index=True)
    return history.sort_values(["stock_code", "start_date"], kind="mergesort").reset_index(drop=True)


def make_fetch(request, checkpoint, *, cancelled=None, on_daily=None):
    def fetch(endpoint, query, *, force=False):
        wait_for_request(0, cancelled)
        try:
            cached = None if force else checkpoint.load(endpoint, query)
            if cached is not None:
                normalize_response(cached[0], endpoint=endpoint, query=query)
        except (DataValidationError, ValueError, OSError):
            cached = None
        if cached is not None:
            if endpoint == "daily" and on_daily is not None:
                on_daily(query["trade_date"], cached[0])
            return cached
        try:
            for attempt in range(3):
                wait_for_request(0, cancelled)
                frame, record = fetch_endpoint(request, endpoint, **query)
                if endpoint != "daily" or not frame.empty:
                    stored = checkpoint.save(endpoint, query, frame, record)
                    if endpoint == "daily" and on_daily is not None:
                        on_daily(query["trade_date"], frame)
                    return frame, stored
                if attempt < 2:
                    wait_for_request(float(os.getenv("PANEL_TUSHARE_RETRY_DELAY_SEC", "1")), cancelled)
            checkpoint.failure(endpoint, query, status="not_ready", message="empty price response after retry")
            if str(query.get("trade_date", "")) >= datetime.now().strftime("%Y%m%d"):
                return frame, record
            raise DataSourceError(f"daily {query}: historical data not ready after retry")
        except (DataSourceError, DataValidationError) as exc:
            checkpoint.failure(endpoint, query, status="failed", message=str(exc))
            raise

    return fetch


def repair_projection(frame, fields):
    return frame.loc[:, [name for name in frame if name in {"stock_code", "trade_date", *fields}]] if fields else frame


def _collection_dates(args, cfg, request, mode, start, end, manifest):
    calendar = fetch_trade_calendar(
        request,
        start=min(start, str(getattr(cfg.tushare, "trade_cal_start", "") or start)),
        end=max(end, str(getattr(cfg.tushare, "trade_cal_end", "") or end)),
        exchange=cfg.tushare.exchange,
    )
    if mode == "incremental" and not args.start_date:
        historical = calendar.loc[
            calendar["cal_date"].le(normalize_date(manifest["max_trade_date"])), "cal_date"
        ].tolist()
        start = historical[max(0, len(historical) - args.recheck_days)] if historical else start
    dates = calendar.loc[calendar["cal_date"].between(start, end), "cal_date"].tolist()
    if not dates:
        raise DataValidationError("requested interval contains no open trading dates")
    return calendar, start, dates


def _collect_daily_rows(args, fetch, dates, catalog, sink, name_cache, *, mode, repair_fields, cancelled):
    fields = repair_fields or set(DEFAULT_STOCK_COLUMNS)
    workers = min(8, max(1, (os.cpu_count() or 2) // 2)) if args.workers == "auto" else int(args.workers)
    name_repair = mode == "repair" and (not repair_fields or "stock_name" in repair_fields)
    with ThreadPoolExecutor(max_workers=1) as names_executor:
        names_future = (
            names_executor.submit(
                collect_name_history, fetch, catalog, name_cache, mode=mode, quiet=args.quiet, refresh=name_repair
            )
            if "stock_name" in fields
            else None
        )
        seen_codes = set()
        downloaded_rows = 0
        completed = 0
        try:
            for completed, (date, frame) in enumerate(
                bounded_dates(
                    dates,
                    lambda date: daily_bundle(fetch, date, fields=fields, force=mode != "full"),
                    workers=workers,
                    cancelled=cancelled,
                ),
                1,
            ):
                if names_future is not None and names_future.done() and names_future.exception() is not None:
                    raise names_future.exception()
                sink.append(repair_projection(frame, repair_fields), incoming=True)
                seen_codes.update(frame["stock_code"].astype(str))
                downloaded_rows += len(frame)
                report_progress(
                    args,
                    "downloading",
                    completed=completed,
                    total=len(dates),
                    unit="trade_dates",
                    last_trade_date=date,
                    downloaded_rows=downloaded_rows,
                )
            history = names_future.result() if names_future else None
        except BaseException as exc:
            cancelled.set()
            message = str(exc) or type(exc).__name__
            print(f"[PANEL_UPDATE_ERROR] {message}", file=sys.stderr, flush=True)
            report_progress(
                args,
                "cancelled" if isinstance(exc, (KeyboardInterrupt, CancelledError)) else "failed",
                completed=completed,
                total=len(dates),
                unit="trade_dates",
                error=message,
            )
            if names_future is not None:
                names_future.cancel()
            raise
    if history is not None:
        extra_codes = seen_codes - set(catalog["stock_code"])
        if extra_codes:
            extra = collect_name_history(
                fetch,
                pd.DataFrame({"stock_code": sorted(extra_codes, key=str.casefold)}),
                name_cache,
                mode="full",
                quiet=args.quiet,
            )
            history = pd.concat([history, extra], ignore_index=True)
        atomic_write_frame(history, name_cache, dry_run=False)
    return HistoricalNames(history) if history is not None else None


def _collect(args, cfg, output, *, mode, start, end, repair_fields, request, manifest, warnings):
    cancelled = threading.Event()
    request = request or VendorRequests(cfg, args.tushare_timeout, cancelled=cancelled)
    checkpoint = QueryCheckpoint(
        output.parent / f".{output.name}.daily-staging",
        protocol={"fields": list(DEFAULT_STOCK_COLUMNS), "units": FIELD_SOURCES, "collector": "daily-raw-v1"},
    )
    fetch = make_fetch(request, checkpoint, cancelled=cancelled, on_daily=warnings.record)
    calendar, start, dates = _collection_dates(args, cfg, request, mode, start, end, manifest)
    old_basic_path = output.parent / "stock_basic.csv"
    old_basic = pd.read_csv(old_basic_path, dtype=str) if old_basic_path.is_file() else pd.DataFrame()
    report_progress(args, "catalog")
    catalog, catalog_status = refresh_security_catalog(fetch, old_basic)
    name_cache = checkpoint.root / "name_history.parquet"
    with (
        tempfile.TemporaryDirectory(
            prefix=".panel-update-", dir=output.parent, ignore_cleanup_errors=True
        ) as temporary,
        ExitStack() as resources,
    ):
        candidate = Path(temporary)
        assert candidate.resolve().parent == output.parent.resolve()
        schema = pq.read_schema(output) if mode != "full" else None
        columns = list(dict.fromkeys([*(schema.names if schema else ()), *DEFAULT_STOCK_COLUMNS]))
        sink = resources.enter_context(
            DailyBucketSink(
                candidate / "buckets",
                columns=columns,
                max_bucket_rows=args.max_bucket_rows,
                existing_schema=schema,
                buffer_bytes=args.merge_buffer_mb * 1024**2,
            )
        )
        names = _collect_daily_rows(
            args, fetch, dates, catalog, sink, name_cache, mode=mode, repair_fields=repair_fields, cancelled=cancelled
        )
        panel = candidate / output.name
        stats, coverage = sink.finish(
            panel,
            policy="reject",
            preserve_keys=bool(repair_fields),
            names=names,
            progress=lambda stage, **details: report_progress(args, stage, **details),
            existing_path=output if schema is not None else None,
        )
        if not stats.rows:
            raise DataSourceError("TuShare daily returned no price rows for the requested interval")
        if names is not None:
            coverage["name_conflicts"] = names.conflicts
        if args.verify:
            verified = verify_streamed_panel(
                panel, policy="reject", progress=lambda stage, **details: report_progress(args, stage, **details)
            )
            if stats.rows != verified.rows or verified.duplicate_keys:
                raise DataValidationError("written panel disagrees with merged rows")
        sidecars = write_daily_sidecars(
            candidate,
            catalog,
            calendar,
            stats.symbol_coverage,
            previous_basic=old_basic_path,
            stale=catalog_status["status"] == "stale",
        )
        write_manifest(
            output=panel,
            stats=stats,
            sidecars=sidecars,
            source="tushare_daily",
            mode=mode,
            start_date=start,
            end_date=end,
            field_sources=FIELD_SOURCES,
            published_output=output,
        )
        resources.close()
        report_progress(args, "publishing", completed=stats.rows, total=stats.rows, unit="rows")
        publish_panel_bundle(candidate, output)
    result = {
        "mode": mode,
        "source_table": "daily",
        "output": str(output),
        "rows": stats.rows,
        "stocks": stats.stocks,
        "min_trade_date": stats.min_trade_date,
        "max_trade_date": stats.max_trade_date,
        "duplicate_keys": stats.duplicate_keys,
        "coverage": coverage,
    }
    if args.json_out:
        try:
            write_json(Path(args.json_out), result)
        except OSError as exc:
            print(f"[PANEL_REPORT_WARN] {exc}", file=sys.stderr, flush=True)
    report_progress(args, "completed", completed=stats.rows, total=stats.rows, unit="rows")
    return result


def update_panel(args, *, cfg=None, request=None):
    cfg = cfg or get_config(reload=True)
    base = getattr(cfg, "repo_root", None) or cfg.paths.repo_root
    output = Path(str(args.output or DEFAULT_OUTPUT))
    output = output.resolve() if output.is_absolute() else (Path(base) / output).resolve()
    if output.suffix.lower() != ".parquet" or (output.parent / "READY.json").is_file():
        raise DataValidationError("--output must be a mutable .parquet file, not a frozen snapshot")
    if args.dry_run:
        return _update_panel(args, cfg, output, request)
    with output_run_lock(output.parent, purpose="panel_online_update"):
        recover_panel_publication(output.parent)
        return _update_panel(args, cfg, output, request)


def _update_panel(args, cfg, output, request):
    aliases = {
        "enrich-moneyflow": "net_mf_amount",
        "enrich-float-share": "float_share",
        "enrich-total-share": "total_share",
    }
    mode = str(args.mode)
    repair_fields = set(str(args.fields or aliases.get(mode, "")).split(",")) - {""}
    mode = "repair" if mode in aliases else mode
    mode = ("incremental" if output.is_file() else "full") if mode == "auto" else mode
    manifest = load_existing_metadata(output)[1] if mode != "full" else {}
    if manifest and manifest.get("field_units", {}).get("volume") != "share":
        raise DataValidationError("existing panel has legacy units; clear old data and rebuild with --mode full")
    if repair_fields and mode != "repair" or repair_fields - set(RAW_FIELDS):
        raise DataValidationError("--fields is restricted to raw fields in repair mode")
    if len(repair_fields & {"up_limit", "down_limit"}) == 1:
        raise DataValidationError("repair official limits as a pair: --fields up_limit,down_limit")
    if args.include or args.stock_limit:
        raise DataValidationError("production daily collection cannot truncate the market")
    if (
        args.merge_buffer_mb < 1
        or args.recheck_days < 1
        or args.max_bucket_rows < 100
        or (args.workers != "auto" and int(args.workers) < 1)
    ):
        raise DataValidationError("merge buffer, workers, recheck days and bucket row budget must be positive")
    default_start = (
        manifest.get("max_trade_date") or args.calendar_start or cfg.tushare.trade_cal_start or STOCK_PRICE_FIRST_DATE
    )
    start = normalize_date(args.start_date or default_start)
    end = normalize_date(args.end_date or datetime.now().strftime("%Y%m%d"))
    if start > end or end > datetime.now().strftime("%Y%m%d"):
        raise DataValidationError("update date range is reversed or in the future")
    if args.dry_run:
        return {"mode": mode, "output": str(output), "start_date": start, "end_date": end, "dry_run": True}
    output.parent.mkdir(parents=True, exist_ok=True)
    warnings = PanelDataWarnings(output)
    try:
        result = _collect(
            args,
            cfg,
            output,
            mode=mode,
            start=start,
            end=end,
            repair_fields=repair_fields,
            request=request,
            manifest=manifest,
            warnings=warnings,
        )
    except BaseException as exc:
        try:
            warnings.finish("cancelled" if isinstance(exc, (KeyboardInterrupt, CancelledError)) else "failed")
        except OSError as report_error:
            print(f"[PANEL_REPORT_WARN] {report_error}", file=sys.stderr, flush=True)
        raise
    try:
        warnings.finish("completed")
    except OSError as exc:
        print(f"[PANEL_REPORT_WARN] {exc}", file=sys.stderr, flush=True)
    return result


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--mode",
        choices=(
            "auto",
            "full",
            "incremental",
            "repair",
            "enrich-moneyflow",
            "enrich-float-share",
            "enrich-total-share",
        ),
        default="auto",
    )
    parser.add_argument(
        "--full-source", choices=("daily",), default="daily", help="compatibility option; all stock prices use daily"
    )
    parser.add_argument("--start-date", default="")
    parser.add_argument("--end-date", default="")
    parser.add_argument("--calendar-start", default="")
    parser.add_argument("--calendar-end", default="")
    parser.add_argument("--fields", default="", help="raw fields for key-preserving repair")
    parser.add_argument("--include", default="", help=argparse.SUPPRESS)
    parser.add_argument("--stock-limit", type=int, default=0, help=argparse.SUPPRESS)
    parser.add_argument("--recheck-days", type=int, default=5)
    parser.add_argument("--workers", default="auto")
    parser.add_argument("--max-bucket-rows", type=int, default=200_000)
    parser.add_argument("--merge-buffer-mb", type=int, default=64, help="shared Arrow write-buffer budget in MiB")
    parser.add_argument("--tushare-timeout", type=float, default=None)
    parser.add_argument("--verify", action="store_true", help="optionally reread the written panel before publishing")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--json-out", default="")
    parser.add_argument("--progress-json", default="")
    return parser


def main(argv=None):
    try:
        result = update_panel(build_parser().parse_args(argv))
    except (DataSourceError, DataValidationError, OSError, ValueError) as exc:
        print(f"[PANEL_UPDATE_ERROR] 行情更新失败 · {exc}", file=sys.stderr, flush=True)
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
