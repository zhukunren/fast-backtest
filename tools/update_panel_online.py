"""Update the local Panel without a MySQL dependency.

Existing panels are refreshed with TuShare ``daily(trade_date=...)``.  A
missing panel falls back to a full per-stock ``pro_bar`` build.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from tqdm import tqdm

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import get_config  # noqa: E402
from core.exceptions import DataSourceError, DataValidationError  # noqa: E402
from data.incomplete_ohlcv import configured_incomplete_ohlcv_policy  # noqa: E402
from data.local_source import _coerce_trade_date_series  # noqa: E402
from data.tushare_client import (  # noqa: E402
    create_tushare_client,
    redact_tushare_error,
    resolve_required_tushare_token,
)
from tools._support.panel_build_config import resolve_tushare_timeout  # noqa: E402
from tools._support.panel_build_moneyflow import (  # noqa: E402
    FLOAT_SHARE_FIELD,
    MONEYFLOW_FIELD,
    TOTAL_SHARE_FIELD,
    attach_moneyflow,
    attach_raw_field,
    fetch_moneyflow,
    fetch_raw_field,
)
from tools._support.panel_build_outputs import normalize_panel_frame as _normalize_panel_frame  # noqa: E402
from tools._support.panel_build_outputs import stats as _stats
from tools._support.panel_build_outputs import verify_panel_parquet
from tools._support.panel_build_runtime import PanelBuildSink as _PanelBuildSink  # noqa: E402
from tools._support.panel_build_sources import manifest_path as _manifest_path  # noqa: E402
from tools._support.panel_build_sources import normalize_columns as _normalize_columns
from tools._support.panel_build_sources import parse_include_stock_codes as _parse_include_stock_codes
from tools._support.panel_build_sources import select_tushare_stock_rows as _select_tushare_stock_rows
from tools._support.panel_build_stats import (  # noqa: E402
    DEFAULT_COLUMNS,
    DEFAULT_OUTPUT,
    TUSHARE_STOCK_BASIC_FIELDS,
    TUSHARE_TRADE_CAL_FIELDS,
    VerifyStats,
)
from tools._support.panel_build_stats import StatsAccumulator as _StatsAccumulator
from tools._support.panel_daily_cache import DailyFrameCache
from tools._support.panel_online_io import atomic_write_frame as _atomic_write_frame  # noqa: E402
from tools._support.panel_online_io import cleanup_sidecars as _cleanup_sidecars
from tools._support.panel_online_io import publish_sidecars as _publish_sidecars
from tools._support.panel_online_io import stage_sidecars as _stage_sidecars
from tools._support.panel_online_io import write_manifest as _write_manifest
from tools._support.panel_online_stream import load_existing_metadata as _load_existing_metadata
from tools._support.panel_online_stream import stream_incremental_update as _stream_incremental_update

TUSHARE_DAILY_FIELDS = "ts_code,trade_date,open,high,low,close,pre_close,change,pct_chg,vol,amount"
TUSHARE_PRO_BAR_MAX_ROWS = int(os.getenv("PANEL_TUSHARE_MAX_ROWS", "6000"))
TUSHARE_PRO_BAR_MAX_DEPTH = int(os.getenv("PANEL_TUSHARE_MAX_DEPTH", "10"))
TUSHARE_RETRY_ATTEMPTS = max(1, int(os.getenv("PANEL_TUSHARE_RETRY_ATTEMPTS", "3")))
TUSHARE_RETRY_DELAY_SEC = max(0.0, float(os.getenv("PANEL_TUSHARE_RETRY_DELAY_SEC", "1.0")))
TUSHARE_RETRY_BACKOFF = max(1.0, float(os.getenv("PANEL_TUSHARE_RETRY_BACKOFF", "2.0")))
TUSHARE_RETRY_MAX_DELAY_SEC = max(
    TUSHARE_RETRY_DELAY_SEC, float(os.getenv("PANEL_TUSHARE_RETRY_MAX_DELAY_SEC", "30.0"))
)
TUSHARE_MIN_INTERVAL_SEC = max(0.0, float(os.getenv("PANEL_TUSHARE_MIN_INTERVAL_SEC", "0.2")))


class _CallLimiter:
    def __init__(self, interval: float) -> None:
        self.interval = max(0.0, float(interval))
        self._lock = threading.Lock()
        self._next_allowed = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = max(0.0, self._next_allowed - now)
            self._next_allowed = max(now, self._next_allowed) + self.interval
        if delay > 0:
            time.sleep(delay)


_CALL_LIMITER = _CallLimiter(TUSHARE_MIN_INTERVAL_SEC)
_LOG_LOCK = threading.Lock()


def _resolve_output_path(raw: str, *, cfg) -> Path:
    path = Path(str(raw or DEFAULT_OUTPUT).strip())
    if path.is_absolute():
        return path
    repo_root = getattr(cfg, "repo_root", None) or getattr(getattr(cfg, "paths", None), "repo_root", None)
    base = Path(repo_root) if repo_root is not None else Path.cwd()
    return (base / path).resolve()


def _normalize_date(value: Any, *, field: str) -> str:
    text = str(value or "").strip()
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y%m%d")
        except ValueError:
            continue
    raise DataValidationError(f"{field} 日期格式无效: {value!r}")


def _resolve_workers(raw: object, *, count: int) -> int:
    text = str(raw or "auto").strip().lower()
    if text in {"", "auto"}:
        cap = max(1, int(os.getenv("PANEL_TUSHARE_AUTO_WORKERS_MAX", "8")))
        cpu = max(1, (os.cpu_count() or 4) // 2)
        return max(1, min(max(1, count), cap, cpu))
    try:
        workers = int(text)
    except ValueError as exc:
        raise DataValidationError(f"--workers 必须是正整数或 auto: {raw!r}") from exc
    if workers <= 0:
        raise DataValidationError(f"--workers 必须是正整数或 auto: {raw!r}")
    return max(1, min(workers, max(1, count)))


def _fetch_many(
    items: list[Any],
    fetch: Callable[[Any], Any],
    *,
    workers: int,
    description: str,
    unit: str,
    quiet: bool,
    progress_every: int,
    item_label: Callable[[Any], str],
) -> list[Any]:
    if not items:
        return []

    results: list[Any] = [None] * len(items)
    progress_interval = max(1, int(progress_every or 1))
    completed = 0

    def record_result(index: int, item: Any, value: Any, progress) -> None:
        nonlocal completed
        results[index] = value
        completed += 1
        progress.update(1)
        if completed % progress_interval == 0 or completed == len(items):
            progress.set_postfix_str(item_label(item), refresh=False)

    with tqdm(total=len(items), desc=description, unit=unit, dynamic_ncols=True, disable=quiet) as progress:
        if workers <= 1:
            for index, item in enumerate(items):
                record_result(index, item, fetch(item), progress)
        else:
            with ThreadPoolExecutor(max_workers=workers) as executor:
                future_indexes = {executor.submit(fetch, item): index for index, item in enumerate(items)}
                for future in as_completed(future_indexes):
                    index = future_indexes[future]
                    record_result(index, items[index], future.result(), progress)
    return results


def _call_with_retry(operation, *, label: str, token: str):
    last_error: Exception | None = None
    for attempt in range(1, TUSHARE_RETRY_ATTEMPTS + 1):
        _CALL_LIMITER.wait()
        try:
            return operation()
        except Exception as exc:
            last_error = exc
            if attempt >= TUSHARE_RETRY_ATTEMPTS:
                break
            delay = min(TUSHARE_RETRY_MAX_DELAY_SEC, TUSHARE_RETRY_DELAY_SEC * (TUSHARE_RETRY_BACKOFF ** (attempt - 1)))
            message = redact_tushare_error(exc, token=token)
            _print_update_log(
                f"{label}失败 · 第 {attempt}/{TUSHARE_RETRY_ATTEMPTS} 次尝试 · {delay:.1f} 秒后重试 · {message}"
            )
            if delay > 0:
                time.sleep(delay)
    message = redact_tushare_error(last_error, token=token)
    raise DataSourceError(f"{label}失败，已重试 {TUSHARE_RETRY_ATTEMPTS} 次: {message}") from None


def _client(cfg, *, timeout: float | None, token: str):
    try:
        return create_tushare_client(token, timeout=timeout)
    except Exception as exc:
        message = redact_tushare_error(exc, token=token)
        raise DataSourceError(f"TuShare client 初始化失败: {message}") from None


def _stock_basic(pro, *, token: str) -> pd.DataFrame:
    frame = _call_with_retry(
        lambda: pro.stock_basic(exchange="", list_status="L", fields=TUSHARE_STOCK_BASIC_FIELDS),
        label="TuShare stock_basic 获取",
        token=token,
    )
    if frame is None or frame.empty or "ts_code" not in frame.columns:
        raise DataSourceError("TuShare stock_basic 未返回有效股票列表")
    work = frame.copy()
    work.columns = work.columns.astype(str)
    work["ts_code"] = work["ts_code"].astype(str).str.strip().str.upper()
    work = work.loc[work["ts_code"].str.match(r"^\d{6}\.(SZ|SH|BJ)$", case=False)].copy()
    if work.empty:
        raise DataSourceError("TuShare stock_basic 没有正常上市的 A 股")
    return (
        work.drop_duplicates("ts_code", keep="last")
        .sort_values("ts_code", key=lambda values: values.str.casefold(), kind="mergesort")
        .reset_index(drop=True)
    )


def _trade_calendar(pro, *, exchange: str, start_date: str, end_date: str, token: str) -> pd.DataFrame:
    frame = _call_with_retry(
        lambda: pro.trade_cal(
            exchange=exchange, start_date=start_date, end_date=end_date, is_open="1", fields=TUSHARE_TRADE_CAL_FIELDS
        ),
        label="TuShare trade_cal 获取",
        token=token,
    )
    if frame is None or frame.empty or "cal_date" not in frame.columns:
        raise DataSourceError("TuShare trade_cal 未返回有效交易日历")
    work = frame.copy()
    work["cal_date"] = pd.to_datetime(
        work["cal_date"].astype(str).str.strip(), format="%Y%m%d", errors="raise"
    ).dt.strftime("%Y%m%d")
    if "is_open" in work.columns:
        work = work.loc[work["is_open"].astype(str).str.strip().eq("1")].copy()
    if work.empty:
        raise DataSourceError("TuShare trade_cal 没有开放交易日")
    return work.drop_duplicates("cal_date").sort_values("cal_date", kind="mergesort").reset_index(drop=True)


def _normalize_daily_frame(frame: pd.DataFrame | None, *, columns: list[str]) -> pd.DataFrame:
    if frame is None or frame.empty:
        return pd.DataFrame(columns=columns)
    work = frame.copy()
    work.columns = work.columns.astype(str)
    if "stock_code" not in work.columns and "ts_code" in work.columns:
        work = work.rename(columns={"ts_code": "stock_code"})
    if "volume" not in work.columns and "vol" in work.columns:
        work = work.rename(columns={"vol": "volume"})
    for column in columns:
        if column not in work.columns:
            work[column] = pd.NA
    return work.loc[:, columns].copy()


def _daily(pro, *, trade_date: str, columns: list[str], token: str) -> pd.DataFrame:
    frame = _call_with_retry(
        lambda: pro.daily(trade_date=trade_date, fields=TUSHARE_DAILY_FIELDS),
        label=f"TuShare daily 获取 {trade_date}",
        token=token,
    )
    if MONEYFLOW_FIELD in columns and frame is not None and not frame.empty:
        frame = attach_moneyflow(frame, _moneyflow(pro, token=token, trade_date=trade_date))
    if FLOAT_SHARE_FIELD in columns and frame is not None and not frame.empty:
        frame = attach_raw_field(frame, _float_share(pro, token=token, trade_date=trade_date), field=FLOAT_SHARE_FIELD)
    if TOTAL_SHARE_FIELD in columns and frame is not None and not frame.empty:
        frame = attach_raw_field(frame, _total_share(pro, token=token, trade_date=trade_date), field=TOTAL_SHARE_FIELD)
    return _normalize_daily_frame(frame, columns=columns)


def _moneyflow(pro, *, token: str, **query) -> pd.DataFrame:
    def request(**parameters):
        return _call_with_retry(lambda: pro.moneyflow(**parameters), label="TuShare moneyflow", token=token)

    return fetch_moneyflow(request, **query)


def _float_share(pro, *, token: str, **query) -> pd.DataFrame:
    def request(**parameters):
        return _call_with_retry(lambda: pro.daily_basic(**parameters), label="TuShare daily_basic", token=token)

    return fetch_raw_field(request, field=FLOAT_SHARE_FIELD, **query)


def _total_share(pro, *, token: str, **query) -> pd.DataFrame:
    def request(**parameters):
        return _call_with_retry(lambda: pro.daily_basic(**parameters), label="TuShare daily_basic", token=token)

    return fetch_raw_field(request, field=TOTAL_SHARE_FIELD, **query)


def _pro_bar(pro, *, stock_code: str, start_date: str, end_date: str, columns: list[str], token: str) -> pd.DataFrame:
    import tushare as ts

    frame = _call_with_retry(
        lambda: ts.pro_bar(api=pro, ts_code=stock_code, start_date=start_date, end_date=end_date, freq="D", asset="E"),
        label=f"TuShare pro_bar 获取 {stock_code} {start_date}~{end_date}",
        token=token,
    )
    if MONEYFLOW_FIELD in columns and frame is not None and not frame.empty:
        moneyflow = _moneyflow(
            pro, token=token, stock_code=stock_code, start_date=start_date, end_date=end_date, allow_empty=True
        )
        frame = attach_moneyflow(frame, moneyflow)
    if FLOAT_SHARE_FIELD in columns and frame is not None and not frame.empty:
        shares = _float_share(
            pro, token=token, stock_code=stock_code, start_date=start_date, end_date=end_date, allow_empty=True
        )
        frame = attach_raw_field(frame, shares, field=FLOAT_SHARE_FIELD)
    if TOTAL_SHARE_FIELD in columns and frame is not None and not frame.empty:
        shares = _total_share(
            pro, token=token, stock_code=stock_code, start_date=start_date, end_date=end_date, allow_empty=True
        )
        frame = attach_raw_field(frame, shares, field=TOTAL_SHARE_FIELD)
    return _normalize_daily_frame(frame, columns=columns)


def _pro_bar_range(
    pro, *, stock_code: str, start_date: str, end_date: str, columns: list[str], token: str, depth: int = 0
) -> pd.DataFrame:
    frame = _pro_bar(pro, stock_code=stock_code, start_date=start_date, end_date=end_date, columns=columns, token=token)
    if len(frame) < TUSHARE_PRO_BAR_MAX_ROWS or depth >= TUSHARE_PRO_BAR_MAX_DEPTH or start_date >= end_date:
        return frame
    start = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)
    middle = start + (end - start) // 2
    left_end = middle.strftime("%Y%m%d")
    right_start = (middle + pd.Timedelta(1, unit="D")).strftime("%Y%m%d")
    combined = pd.concat(
        [
            _pro_bar_range(
                pro,
                stock_code=stock_code,
                start_date=start_date,
                end_date=left_end,
                columns=columns,
                token=token,
                depth=depth + 1,
            ),
            _pro_bar_range(
                pro,
                stock_code=stock_code,
                start_date=right_start,
                end_date=end_date,
                columns=columns,
                token=token,
                depth=depth + 1,
            ),
        ],
        ignore_index=True,
    )
    if combined.empty:
        return pd.DataFrame(columns=columns)
    combined["trade_date"] = _coerce_trade_date_series(combined["trade_date"])
    return (
        combined.drop_duplicates(["stock_code", "trade_date"], keep="last")
        .sort_values(["stock_code", "trade_date"], kind="mergesort")
        .reset_index(drop=True)
    )


def _full_build(*, args, cfg, pro, token, stock_rows, columns, output, start_date, end_date) -> VerifyStats:
    pa = None
    pq = None
    if not args.dry_run:
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
        except ImportError as exc:
            raise DataSourceError(f"写入 Parquet panel 需要 pyarrow: {exc}") from exc
    workers = _resolve_workers(args.workers, count=len(stock_rows))
    tmp = output.with_name(f".{output.name}.online-{os.getpid()}-{time.time_ns()}")
    worker_args = argparse.Namespace(dry_run=args.dry_run, quiet=True, progress_every=args.progress_every)
    stats = _StatsAccumulator(
        columns,
        incomplete_ohlcv_policy=configured_incomplete_ohlcv_policy(cfg),
        audit_source="tools.update_panel_online",
    )
    sink = _PanelBuildSink(
        pa=pa,
        pq=pq,
        args=worker_args,
        dataset_path=output,
        tmp_path=tmp,
        stock_count=len(stock_rows),
        stats=stats,
        incomplete_ohlcv_policy=configured_incomplete_ohlcv_policy(cfg),
    )
    ordered = sorted(stock_rows, key=lambda row: str(row.get("ts_code") or "").casefold())

    def fetch(meta):
        code = str(meta.get("ts_code") or "").strip().upper()
        return code, _pro_bar_range(
            pro, stock_code=code, start_date=start_date, end_date=end_date, columns=columns, token=token
        )

    try:
        results = _fetch_many(
            ordered,
            fetch,
            workers=workers,
            description="TuShare pro_bar",
            unit="stock",
            quiet=args.quiet,
            progress_every=args.progress_every,
            item_label=lambda meta: str(meta.get("ts_code") or "").strip().upper(),
        )
        with tqdm(
            total=len(results), desc="Build Panel", unit="stock", dynamic_ncols=True, disable=args.quiet
        ) as progress:
            for completed, result in enumerate(results, start=1):
                code, frame = result
                sink.handle(completed, code, frame)
                progress.update(1)
                if completed % max(1, int(args.progress_every or 1)) == 0 or completed == len(results):
                    progress.set_postfix_str(code, refresh=False)
        snapshot = stats.snapshot()
        if snapshot.rows <= 0:
            raise DataSourceError("TuShare pro_bar 未读取到任何行情")
        if snapshot.duplicate_keys:
            raise DataValidationError(f"TuShare pro_bar 存在重复 stock_code+trade_date: {snapshot.duplicate_keys}")
        sink.close()
        if not args.dry_run:
            if not sink.written:
                raise DataSourceError("没有写入任何 Parquet row group")
            os.replace(tmp, output)
        return snapshot
    finally:
        sink.close()
        tmp.unlink(missing_ok=True)


def _print_update_log(message: str) -> None:
    with _LOG_LOCK:
        print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


def _report_progress(
    args,
    stage: str,
    *,
    completed: int = 0,
    total: int = 0,
    unit: str = "",
    last_trade_date: str = "",
    downloaded_rows: int = 0,
    current_rows: int = 0,
    cached: bool = False,
    saved_to_disk: bool = False,
) -> None:
    if not getattr(args, "quiet", False):
        started = getattr(args, "_progress_started", None)
        if started is None:
            started = args._progress_started = time.perf_counter()
        labels = {
            "preparing": "开始更新行情",
            "loading_history": "读取本地历史行情元数据",
            "catalog": "获取股票列表与交易日历",
            "downloading": "下载全市场行情",
            "merging": "合并并整理行情",
            "writing": "检查行情数据（试运行）" if args.dry_run else "保存行情",
            "verifying": "校验行情",
            "publishing": "发布行情目录与最新日期",
            "completed": "行情更新完成",
        }
        message = labels.get(stage, stage)
        if stage == "downloading":
            if cached:
                message = "复用已落盘的全市场行情"
            percent = completed / total * 100 if total else 0
            if last_trade_date:
                date = datetime.strptime(last_trade_date, "%Y%m%d").strftime("%Y-%m-%d")
                message += f" · {date} · 本日 {current_rows:,} 条 · 累计 {downloaded_rows:,} 条"
                if saved_to_disk and not cached:
                    message += " · 已落盘"
            message += f" · {completed}/{total} 个交易日 ({percent:.1f}%)"
        elif unit == "rows" and total:
            message += f" · {completed:,}/{total:,} 行 ({completed / total * 100:.1f}%)"
        elapsed = time.perf_counter() - started
        _print_update_log(f"{message} · 已耗时 {elapsed:.1f} 秒")
    raw_path = getattr(args, "progress_json", "")
    if not raw_path:
        return
    path = Path(raw_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    payload = {"stage": stage, "completed": completed, "total": total, "unit": unit, "dry_run": bool(args.dry_run)}
    if unit == "trade_dates":
        payload.update(last_trade_date=last_trade_date, downloaded_rows=downloaded_rows)
    try:
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _download_daily_dates(*, args, pro, token: str, dates: list[str], columns: list[str], cache=None) -> pd.DataFrame:
    frames: dict[str, pd.DataFrame] = {}
    downloaded_rows = 0
    completed = 0
    workers = _resolve_workers(args.workers, count=max(1, len(dates)))
    _report_progress(args, "downloading", total=len(dates), unit="trade_dates")

    def fetch(date: str):
        cached_frame = cache.load(date) if cache is not None else None
        if cached_frame is not None:
            return cached_frame, True
        frame = _daily(pro, trade_date=date, columns=columns, token=token)
        if cache is not None:
            cache.save(date, frame)
        return frame, False

    def record(date: str, result) -> None:
        nonlocal downloaded_rows, completed
        frame, cached = result
        if cache is None:
            frames[date] = frame
        completed += 1
        downloaded_rows += len(frame)
        _report_progress(
            args,
            "downloading",
            completed=completed,
            total=len(dates),
            unit="trade_dates",
            last_trade_date=date,
            downloaded_rows=downloaded_rows,
            current_rows=len(frame),
            cached=cached,
            saved_to_disk=cache is not None,
        )

    if workers <= 1:
        for date in dates:
            record(date, fetch(date))
    else:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            date_iterator = iter(dates)
            futures = {executor.submit(fetch, date): date for date in dates[:workers]}
            for _ in range(min(workers, len(dates))):
                next(date_iterator)
            while futures:
                done, _ = wait(futures, return_when=FIRST_COMPLETED)
                for future in sorted(done, key=lambda item: futures[item]):
                    record(futures.pop(future), future.result())
                    date = next(date_iterator, None)
                    if date is not None:
                        futures[executor.submit(fetch, date)] = date
    if cache is not None:
        return cache.read_dates(dates)
    nonempty = [frames[date] for date in sorted(frames) if not frames[date].empty]
    return pd.concat(nonempty, ignore_index=True) if nonempty else pd.DataFrame(columns=columns)


def update_panel(args: argparse.Namespace):
    started = time.perf_counter()
    _report_progress(args, "preparing")
    cfg = get_config(reload=True)
    policy = configured_incomplete_ohlcv_policy(cfg)
    output = _resolve_output_path(args.output, cfg=cfg)
    requested_columns = _normalize_columns(
        [item.strip() for item in str(args.columns or "").split(",") if item.strip()] or list(DEFAULT_COLUMNS)
    )
    requested_mode = str(args.mode or "auto").strip().lower()
    enrichment_fields = {
        "enrich-moneyflow": (MONEYFLOW_FIELD, _moneyflow),
        "enrich-float-share": (FLOAT_SHARE_FIELD, _float_share),
        "enrich-total-share": (TOTAL_SHARE_FIELD, _total_share),
    }
    if requested_mode in enrichment_fields:
        from tools._support.panel_build_enrichment import enrich_raw_field

        field, fetch = enrichment_fields[requested_mode]

        canonical = _resolve_output_path(str(cfg.panel.path), cfg=cfg)
        if output != canonical:
            raise DataValidationError("raw-field enrichment must use the global panel.path")
        client = None
        token = ""

        def fetch_day(date):
            nonlocal client, token
            if client is None:
                token = resolve_required_tushare_token(cfg=cfg)
                client = _client(cfg, timeout=resolve_tushare_timeout(args.tushare_timeout), token=token)
            return fetch(client, token=token, trade_date=date)

        return enrich_raw_field(args, output=output, fetch_day=fetch_day, field=field)
    existing_columns = None
    manifest = None
    if requested_mode == "incremental" or (
        requested_mode == "auto" and output.is_file() and _manifest_path(output).is_file()
    ):
        _report_progress(args, "loading_history")
        existing_columns, manifest = _load_existing_metadata(output)
        mode = "incremental"
    else:
        mode = "full"
    tushare_cfg = getattr(cfg, "tushare", None)
    calendar_start = _normalize_date(
        args.calendar_start or getattr(tushare_cfg, "trade_cal_start", "") or "19900101", field="calendar_start"
    )
    calendar_end = _normalize_date(
        args.calendar_end or getattr(tushare_cfg, "trade_cal_end", "") or "20351231", field="calendar_end"
    )
    if mode == "incremental":
        max_date = _normalize_date(manifest.get("max_trade_date"), field="manifest.max_trade_date")
        default_start = (pd.Timestamp(max_date) + pd.Timedelta(1, unit="D")).strftime("%Y%m%d")
        default_end = datetime.now().strftime("%Y%m%d")
    else:
        default_start = calendar_start
        default_end = min(calendar_end, datetime.now().strftime("%Y%m%d"))
    start_date = _normalize_date(args.start_date or default_start, field="start_date")
    end_date = _normalize_date(args.end_date or default_end, field="end_date")
    if start_date > end_date:
        raise DataValidationError(f"行情更新起始日期不能晚于截止日期: {start_date} > {end_date}")
    token = resolve_required_tushare_token(cfg=cfg)
    pro = _client(cfg, timeout=resolve_tushare_timeout(args.tushare_timeout), token=token)
    _report_progress(args, "catalog")
    stock_basic = _stock_basic(pro, token=token)
    stock_rows = _select_tushare_stock_rows(
        stock_basic, include=_parse_include_stock_codes(args.include), stock_limit=max(0, int(args.stock_limit or 0))
    )
    trade_calendar = _trade_calendar(
        pro,
        exchange=str(getattr(tushare_cfg, "exchange", "") or ""),
        start_date=calendar_start,
        end_date=calendar_end,
        token=token,
    )
    cache = None
    dates = []
    if mode == "incremental" or getattr(args, "full_source", "pro_bar") == "daily":
        columns = existing_columns if mode == "incremental" else requested_columns
        dates = sorted(
            str(value)
            for value in trade_calendar.loc[
                trade_calendar["cal_date"].between(start_date, end_date), "cal_date"
            ].unique()
        )
        cache = DailyFrameCache(output, columns=columns, fields=TUSHARE_DAILY_FIELDS)
        incoming = _download_daily_dates(args=args, pro=pro, token=token, dates=dates, columns=columns, cache=cache)
        _report_progress(args, "merging")
        if mode == "incremental":
            stats, verify = _stream_incremental_update(
                output,
                incoming,
                policy=policy,
                dry_run=args.dry_run,
                verify=args.verify,
                progress=lambda stage, **details: _report_progress(args, stage, **details),
            )
        else:
            if args.include or args.stock_limit:
                included = {str(row["ts_code"]).upper() for row in stock_rows}
                incoming = incoming.loc[incoming["stock_code"].astype(str).str.upper().isin(included)]
            if incoming.empty:
                raise DataSourceError(f"TuShare daily 在 {start_date}~{end_date} 未读取到任何行情")
            normalized = _normalize_panel_frame(incoming, incomplete_ohlcv_policy=policy)
            stats = _stats(normalized, incomplete_ohlcv_policy=policy)
            if stats.duplicate_keys:
                raise DataValidationError(f"Panel 存在重复 stock_code+trade_date: {stats.duplicate_keys}")
            _report_progress(args, "writing")
            _atomic_write_frame(normalized, output, dry_run=args.dry_run)
            _report_progress(args, "verifying")
            verify = (
                verify_panel_parquet(output, incomplete_ohlcv_policy=policy)
                if args.verify and not args.dry_run
                else None
            )
        source = "tushare_daily"
    else:
        stats = _full_build(
            args=args,
            cfg=cfg,
            pro=pro,
            token=token,
            stock_rows=stock_rows,
            columns=requested_columns,
            output=output,
            start_date=start_date,
            end_date=end_date,
        )
        source = "tushare_pro_bar"
        verify = (
            verify_panel_parquet(output, incomplete_ohlcv_policy=policy) if args.verify and not args.dry_run else None
        )
    sidecars = None
    if not args.dry_run:
        _report_progress(args, "publishing")
        sidecars, staged = _stage_sidecars(output, stock_basic, trade_calendar)
        try:
            _publish_sidecars(staged)
            _write_manifest(
                output=output,
                stats=verify or stats,
                sidecars=sidecars,
                source=source,
                mode=mode,
                start_date=start_date,
                end_date=end_date,
            )
        finally:
            _cleanup_sidecars(staged)
    result = {
        "source_table": source,
        "output": str(output),
        "rows": stats.rows,
        "stocks": stats.stocks,
        "min_trade_date": stats.min_trade_date,
        "max_trade_date": stats.max_trade_date,
        "duplicate_keys": stats.duplicate_keys,
        "mode": mode,
        "manifest": str(_manifest_path(output)) if not args.dry_run else None,
        "elapsed_sec": round(time.perf_counter() - started, 3),
        "verify": asdict(verify) if verify is not None else None,
        "sidecars": sidecars,
    }
    if args.json_out:
        path = Path(args.json_out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    _report_progress(args, "completed", completed=1, total=1)
    if cache is not None and not args.dry_run:
        cache.cleanup(dates)
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="使用 TuShare 在线更新本地 Parquet Panel。")
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--mode",
        choices=("auto", "full", "incremental", "enrich-moneyflow", "enrich-float-share", "enrich-total-share"),
        default="auto",
    )
    parser.add_argument("--full-source", choices=("pro_bar", "daily"), default="pro_bar")
    parser.add_argument("--progress-json", default="", help="原子写入实时更新进度 JSON，供维护台轮询。")
    parser.add_argument("--columns", default=",".join(DEFAULT_COLUMNS))
    parser.add_argument("--include", default="")
    parser.add_argument("--stock-limit", type=int, default=0)
    parser.add_argument("--workers", default="auto")
    parser.add_argument("--progress-every", type=int, default=100, help="每 N 个请求更新一次进度项标注。")
    parser.add_argument("--tushare-timeout", default=None)
    parser.add_argument("--calendar-start", default="")
    parser.add_argument("--calendar-end", default="")
    parser.add_argument("--start-date", default="")
    parser.add_argument("--end-date", default="")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json-out", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        result = update_panel(build_parser().parse_args(argv))
    except (DataSourceError, DataValidationError, OSError) as exc:
        print(f"[{datetime.now():%H:%M:%S}] 行情更新失败 · {exc}", file=sys.stderr, flush=True)
        return 1
    print(
        "panel_online_update_done "
        f"source_table={result['source_table']} mode={result['mode']} "
        f"output={result['output']} rows={result['rows']} stocks={result['stocks']} "
        f"max_trade_date={result['max_trade_date']} elapsed_sec={result['elapsed_sec']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
