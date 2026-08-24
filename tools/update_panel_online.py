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
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import get_config  # noqa: E402
from core.exceptions import DataSourceError, DataValidationError  # noqa: E402
from core.panel_identity import (  # noqa: E402
    PANEL_MANIFEST_SCHEMA_VERSION,
    canonical_manifest_hash,
    dataset_id_for_manifest,
    semantic_fingerprint,
    source_config_hash,
)
from core.research_identity import sha256_file  # noqa: E402
from data.incomplete_ohlcv import (  # noqa: E402
    configured_incomplete_ohlcv_policy,
)
from data.local_source import _coerce_trade_date_series  # noqa: E402
from data.tushare_client import (  # noqa: E402
    create_tushare_client,
    redact_tushare_error,
    resolve_required_tushare_token,
)
from tools.build_panel_parquet import (  # noqa: E402
    DEFAULT_COLUMNS,
    DEFAULT_OUTPUT,
    STOCK_BASIC_FILENAME,
    TRADE_CALENDAR_FILENAME,
    TUSHARE_STOCK_BASIC_FIELDS,
    TUSHARE_TRADE_CAL_FIELDS,
    VerifyStats,
    _PanelBuildSink,
    _StatsAccumulator,
    _manifest_path,
    _normalize_columns,
    _normalize_panel_frame,
    _parse_include_stock_codes,
    _select_tushare_stock_rows,
    _stats,
    verify_panel_parquet,
)
from tools.panel_build_config import resolve_tushare_timeout  # noqa: E402


TUSHARE_DAILY_FIELDS = "ts_code,trade_date,open,high,low,close,pre_close,change,pct_chg,vol,amount"
TUSHARE_PRO_BAR_MAX_ROWS = int(os.getenv("PANEL_TUSHARE_MAX_ROWS", "6000"))
TUSHARE_PRO_BAR_MAX_DEPTH = int(os.getenv("PANEL_TUSHARE_MAX_DEPTH", "10"))
TUSHARE_RETRY_ATTEMPTS = max(1, int(os.getenv("PANEL_TUSHARE_RETRY_ATTEMPTS", "3")))
TUSHARE_RETRY_DELAY_SEC = max(0.0, float(os.getenv("PANEL_TUSHARE_RETRY_DELAY_SEC", "1.0")))
TUSHARE_RETRY_BACKOFF = max(1.0, float(os.getenv("PANEL_TUSHARE_RETRY_BACKOFF", "2.0")))
TUSHARE_RETRY_MAX_DELAY_SEC = max(
    TUSHARE_RETRY_DELAY_SEC,
    float(os.getenv("PANEL_TUSHARE_RETRY_MAX_DELAY_SEC", "30.0")),
)
TUSHARE_MIN_INTERVAL_SEC = max(
    0.0,
    float(os.getenv("PANEL_TUSHARE_MIN_INTERVAL_SEC", "0.2")),
)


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


def _resolve_output_path(raw: str, *, cfg) -> Path:
    path = Path(str(raw or DEFAULT_OUTPUT).strip())
    if path.is_absolute():
        return path
    repo_root = getattr(cfg, "repo_root", None) or getattr(
        getattr(cfg, "paths", None), "repo_root", None
    )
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
            delay = min(
                TUSHARE_RETRY_MAX_DELAY_SEC,
                TUSHARE_RETRY_DELAY_SEC * (TUSHARE_RETRY_BACKOFF ** (attempt - 1)),
            )
            if delay > 0:
                time.sleep(delay)
    message = redact_tushare_error(last_error, token=token)
    raise DataSourceError(
        f"{label}失败，已重试 {TUSHARE_RETRY_ATTEMPTS} 次: {message}"
    ) from None


def _client(cfg, *, timeout: float | None, token: str):
    try:
        return create_tushare_client(token, timeout=timeout)
    except Exception as exc:
        message = redact_tushare_error(exc, token=token)
        raise DataSourceError(f"TuShare client 初始化失败: {message}") from None


def _stock_basic(pro, *, token: str) -> pd.DataFrame:
    frame = _call_with_retry(
        lambda: pro.stock_basic(
            exchange="",
            list_status="L",
            fields=TUSHARE_STOCK_BASIC_FIELDS,
        ),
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
    return work.drop_duplicates("ts_code", keep="last").sort_values(
        "ts_code", key=lambda values: values.str.casefold(), kind="mergesort"
    ).reset_index(drop=True)


def _trade_calendar(pro, *, exchange: str, start_date: str, end_date: str, token: str) -> pd.DataFrame:
    frame = _call_with_retry(
        lambda: pro.trade_cal(
            exchange=exchange,
            start_date=start_date,
            end_date=end_date,
            is_open="1",
            fields=TUSHARE_TRADE_CAL_FIELDS,
        ),
        label="TuShare trade_cal 获取",
        token=token,
    )
    if frame is None or frame.empty or "cal_date" not in frame.columns:
        raise DataSourceError("TuShare trade_cal 未返回有效交易日历")
    work = frame.copy()
    work["cal_date"] = pd.to_datetime(
        work["cal_date"].astype(str).str.strip(),
        format="%Y%m%d",
        errors="raise",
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
    return _normalize_daily_frame(frame, columns=columns)


def _pro_bar(pro, *, stock_code: str, start_date: str, end_date: str, columns: list[str], token: str) -> pd.DataFrame:
    import tushare as ts

    frame = _call_with_retry(
        lambda: ts.pro_bar(
            api=pro,
            ts_code=stock_code,
            start_date=start_date,
            end_date=end_date,
            freq="D",
            asset="E",
        ),
        label=f"TuShare pro_bar 获取 {stock_code} {start_date}~{end_date}",
        token=token,
    )
    return _normalize_daily_frame(frame, columns=columns)


def _pro_bar_range(pro, *, stock_code: str, start_date: str, end_date: str, columns: list[str], token: str, depth: int = 0) -> pd.DataFrame:
    frame = _pro_bar(
        pro,
        stock_code=stock_code,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
        token=token,
    )
    if len(frame) < TUSHARE_PRO_BAR_MAX_ROWS or depth >= TUSHARE_PRO_BAR_MAX_DEPTH or start_date >= end_date:
        return frame
    start = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)
    middle = start + (end - start) // 2
    left_end = middle.strftime("%Y%m%d")
    right_start = (middle + pd.Timedelta(days=1)).strftime("%Y%m%d")
    combined = pd.concat(
        [
            _pro_bar_range(pro, stock_code=stock_code, start_date=start_date, end_date=left_end, columns=columns, token=token, depth=depth + 1),
            _pro_bar_range(pro, stock_code=stock_code, start_date=right_start, end_date=end_date, columns=columns, token=token, depth=depth + 1),
        ],
        ignore_index=True,
    )
    if combined.empty:
        return pd.DataFrame(columns=columns)
    combined["trade_date"] = _coerce_trade_date_series(combined["trade_date"])
    return combined.drop_duplicates(["stock_code", "trade_date"], keep="last").sort_values(
        ["stock_code", "trade_date"], kind="mergesort"
    ).reset_index(drop=True)


def _atomic_write_frame(frame: pd.DataFrame, output: Path, *, dry_run: bool) -> None:
    if dry_run:
        return
    try:
        import pyarrow  # noqa: F401
    except ImportError as exc:
        raise DataSourceError(f"写入 Parquet panel 需要 pyarrow: {exc}") from exc
    tmp = output.with_name(f".{output.name}.online-{os.getpid()}-{time.time_ns()}")
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(tmp, index=False, compression="snappy")
        os.replace(tmp, output)
    finally:
        tmp.unlink(missing_ok=True)


def _merge(existing: pd.DataFrame, incoming: pd.DataFrame) -> pd.DataFrame:
    columns = list(dict.fromkeys([*existing.columns.tolist(), *incoming.columns.tolist()]))
    frames = []
    for frame in (existing, incoming):
        work = frame.copy()
        for column in columns:
            if column not in work.columns:
                work[column] = pd.NA
        frames.append(work.loc[:, columns])
    merged = pd.concat(frames, ignore_index=True)
    return merged.drop_duplicates(["stock_code", "trade_date"], keep="last").sort_values(
        ["stock_code", "trade_date"], kind="mergesort"
    ).reset_index(drop=True)


def _load_existing(output: Path, *, policy: str) -> tuple[pd.DataFrame, dict[str, object]]:
    manifest_path = _manifest_path(output)
    if not output.is_file() or not manifest_path.is_file():
        raise DataSourceError("增量更新需要现有 Panel 和 manifest；请先运行 build_panel_parquet.py")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        existing = pd.read_parquet(output)
    except Exception as exc:
        raise DataSourceError(f"现有 Panel/manifest 读取失败: {exc}") from exc
    if not isinstance(manifest, dict):
        raise DataValidationError(f"Panel manifest 格式无效: {manifest_path}")
    normalized = _normalize_panel_frame(existing, incomplete_ohlcv_policy=policy)
    if normalized.empty:
        raise DataSourceError("现有 Panel 为空，无法增量更新")
    return normalized, manifest


def _stage_sidecars(output: Path, stock_basic: pd.DataFrame, trade_calendar: pd.DataFrame):
    frames = {"stock_basic": stock_basic, "trade_calendar": trade_calendar}
    staged = {}
    metadata = {}
    for name, frame in sorted(frames.items(), key=lambda item: item[0].casefold()):
        path = output.parent / (STOCK_BASIC_FILENAME if name == "stock_basic" else TRADE_CALENDAR_FILENAME)
        tmp = path.with_name(f".{path.name}.online-{os.getpid()}-{time.time_ns()}")
        frame.to_csv(tmp, index=False, encoding="utf-8", lineterminator="\n")
        staged[name] = (tmp, path)
        metadata[name] = {"file": path.name, "path": str(path), "file_sha256": sha256_file(tmp), "rows": int(len(frame))}
    return metadata, staged


def _publish_sidecars(staged) -> None:
    for tmp, path in staged.values():
        os.replace(tmp, path)


def _cleanup_sidecars(staged) -> None:
    for tmp, _path in (staged or {}).values():
        tmp.unlink(missing_ok=True)


def _write_manifest(*, output: Path, stats: VerifyStats, sidecars: dict[str, dict[str, object]], source: str, mode: str, start_date: str, end_date: str) -> dict[str, object]:
    source_table = "daily" if source == "tushare_daily" else "pro_bar"
    source_config = {
        "source": source,
        "source_table": source_table,
        "source_provider": "tushare",
        "columns": list(stats.columns),
        "price_adjustment": "source_native",
        "mode": mode,
        "refresh_start_date": start_date,
        "refresh_end_date": end_date,
        "sidecars": {
            name: {
                "file": str(meta.get("file") or ""),
                "file_sha256": str(meta.get("file_sha256") or ""),
                "rows": int(meta.get("rows") or 0),
            }
            for name, meta in sorted(sidecars.items(), key=lambda item: item[0].casefold())
        },
    }
    payload: dict[str, object] = {
        "format": "parquet",
        "schema_version": PANEL_MANIFEST_SCHEMA_VERSION,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "dataset_type": "daily_a_share_price_panel",
        "source": source,
        "source_table": source_table,
        "source_provider": "tushare",
        "source_config": source_config,
        "source_config_hash": source_config_hash({"source_config": source_config}),
        "output": str(output),
        "file_sha256": sha256_file(output) if output.exists() else "",
        "price_adjustment": "source_native",
        "mode": mode,
        "refresh_start_date": start_date,
        "refresh_end_date": end_date,
        "rows": stats.rows,
        "stocks": stats.stocks,
        "min_trade_date": stats.min_trade_date,
        "max_trade_date": stats.max_trade_date,
        "duplicate_keys": stats.duplicate_keys,
        "columns": list(stats.columns),
        "symbol_coverage": list(stats.symbol_coverage),
        "incomplete_ohlcv": dict(stats.incomplete_ohlcv),
        "sidecars": sidecars,
    }
    payload["semantic_fingerprint"] = semantic_fingerprint(payload)
    payload["dataset_id"] = dataset_id_for_manifest(payload)
    payload["canonical_manifest_sha256"] = canonical_manifest_hash(payload)
    path = _manifest_path(output)
    tmp = path.with_name(f".{path.name}.online-{os.getpid()}-{time.time_ns()}")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return payload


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
    worker_args = argparse.Namespace(
        dry_run=args.dry_run,
        quiet=args.quiet,
        progress_every=args.progress_every,
    )
    stats = _StatsAccumulator(columns, incomplete_ohlcv_policy=configured_incomplete_ohlcv_policy(cfg), audit_source="tools.update_panel_online")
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
        return code, _pro_bar_range(pro, stock_code=code, start_date=start_date, end_date=end_date, columns=columns, token=token)

    try:
        if workers <= 1:
            results = [fetch(meta) for meta in ordered]
        else:
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futures = [executor.submit(fetch, meta) for meta in ordered]
                results = [future.result() for future in futures]
        for completed, (code, frame) in enumerate(results, start=1):
            sink.handle(completed, code, frame)
        snapshot = stats.snapshot()
        if snapshot.rows <= 0:
            raise DataSourceError("TuShare pro_bar 未读取到任何行情")
        sink.close()
        if not args.dry_run:
            if not sink.written:
                raise DataSourceError("没有写入任何 Parquet row group")
            os.replace(tmp, output)
        return snapshot
    finally:
        sink.close()
        tmp.unlink(missing_ok=True)


def update_panel(args: argparse.Namespace):
    started = time.perf_counter()
    cfg = get_config(reload=True)
    policy = configured_incomplete_ohlcv_policy(cfg)
    output = _resolve_output_path(args.output, cfg=cfg)
    requested_columns = _normalize_columns(
        [item.strip() for item in str(args.columns or "").split(",") if item.strip()]
        or list(DEFAULT_COLUMNS)
    )
    requested_mode = str(args.mode or "auto").strip().lower()
    existing = None
    manifest = None
    if requested_mode == "incremental" or (requested_mode == "auto" and output.is_file() and _manifest_path(output).is_file()):
        existing, manifest = _load_existing(output, policy=policy)
        mode = "incremental"
    else:
        mode = "full"
    tushare_cfg = getattr(cfg, "tushare", None)
    calendar_start = _normalize_date(args.calendar_start or getattr(tushare_cfg, "trade_cal_start", "") or "19900101", field="calendar_start")
    calendar_end = _normalize_date(args.calendar_end or getattr(tushare_cfg, "trade_cal_end", "") or "20351231", field="calendar_end")
    if mode == "incremental":
        max_date = _normalize_date(manifest.get("max_trade_date"), field="manifest.max_trade_date")
        default_start = (pd.Timestamp(max_date) + pd.Timedelta(days=1)).strftime("%Y%m%d")
        default_end = datetime.now().strftime("%Y%m%d")
    else:
        default_start = calendar_start
        default_end = calendar_end
    start_date = _normalize_date(args.start_date or default_start, field="start_date")
    end_date = _normalize_date(args.end_date or default_end, field="end_date")
    if start_date > end_date:
        raise DataValidationError(f"行情更新起始日期不能晚于截止日期: {start_date} > {end_date}")
    token = resolve_required_tushare_token(cfg=cfg)
    pro = _client(cfg, timeout=resolve_tushare_timeout(args.tushare_timeout), token=token)
    stock_basic = _stock_basic(pro, token=token)
    stock_rows = _select_tushare_stock_rows(stock_basic, include=_parse_include_stock_codes(args.include), stock_limit=max(0, int(args.stock_limit or 0)))
    trade_calendar = _trade_calendar(pro, exchange=str(getattr(tushare_cfg, "exchange", "") or ""), start_date=calendar_start, end_date=calendar_end, token=token)
    if mode == "incremental":
        columns = list(existing.columns)
        dates = sorted({str(value) for value in trade_calendar.loc[trade_calendar["cal_date"].between(start_date, end_date), "cal_date"]})
        incoming_frames = []
        workers = _resolve_workers(args.workers, count=max(1, len(dates)))
        if workers <= 1:
            incoming_frames = [_daily(pro, trade_date=date, columns=columns, token=token) for date in dates]
        else:
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futures = [executor.submit(_daily, pro, trade_date=date, columns=columns, token=token) for date in dates]
                incoming_frames = [future.result() for future in futures]
        incoming = pd.concat([frame for frame in incoming_frames if not frame.empty], ignore_index=True) if any(not frame.empty for frame in incoming_frames) else pd.DataFrame(columns=columns)
        merged = _merge(existing, incoming) if not incoming.empty else existing
        normalized = _normalize_panel_frame(merged, incomplete_ohlcv_policy=policy)
        _atomic_write_frame(normalized, output, dry_run=args.dry_run)
        stats = _stats(normalized, incomplete_ohlcv_policy=policy)
        source = "tushare_daily"
    else:
        columns = requested_columns
        stats = _full_build(args=args, cfg=cfg, pro=pro, token=token, stock_rows=stock_rows, columns=columns, output=output, start_date=start_date, end_date=end_date)
        source = "tushare_pro_bar"
    verify = verify_panel_parquet(output, incomplete_ohlcv_policy=policy) if args.verify and not args.dry_run else None
    sidecars = None
    if not args.dry_run:
        sidecars, staged = _stage_sidecars(output, stock_basic, trade_calendar)
        try:
            _publish_sidecars(staged)
            _write_manifest(output=output, stats=verify or stats, sidecars=sidecars, source=source, mode=mode, start_date=start_date, end_date=end_date)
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
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="使用 TuShare 在线更新本地 Parquet Panel。")
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--mode", choices=("auto", "full", "incremental"), default="auto")
    parser.add_argument("--columns", default=",".join(DEFAULT_COLUMNS))
    parser.add_argument("--include", default="")
    parser.add_argument("--stock-limit", type=int, default=0)
    parser.add_argument("--workers", default="auto")
    parser.add_argument("--progress-every", type=int, default=100)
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
    result = update_panel(build_parser().parse_args(argv))
    print(
        "panel_online_update_done "
        f"source_table={result['source_table']} mode={result['mode']} "
        f"output={result['output']} rows={result['rows']} stocks={result['stocks']} "
        f"max_trade_date={result['max_trade_date']} elapsed_sec={result['elapsed_sec']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
