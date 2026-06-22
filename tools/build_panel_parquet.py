"""Build a local Parquet panel dataset from the MySQL summary table or TuShare."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import threading
import time
from bisect import bisect_left
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import get_config  # noqa: E402
from core.exceptions import DataSourceError, DataValidationError  # noqa: E402
from data.local_source import _coerce_trade_date_series  # noqa: E402
from data.mysql_support import _get_mysql_engine, _quote_sql_identifier  # noqa: E402
from data.trade_calendar import _parse_date_yyyymmdd_or_iso, get_trade_days_cached  # noqa: E402


DEFAULT_SOURCE_TABLE = "stock_daily_all"
DEFAULT_OUTPUT = "data/panel_cache/stock_daily"
SUMMARY_TABLE_DB_FALLBACKS = ("stock_data_qfq",)
PANEL_SOURCE_TUSHARE = "tushare"
PANEL_SOURCE_SUMMARY_TABLE = "summary_table"
DEFAULT_SOURCE = PANEL_SOURCE_SUMMARY_TABLE
TUSHARE_STOCK_BASIC_FIELDS = "ts_code,symbol,name,area,industry,list_date"
TUSHARE_DAILY_BASE_FIELDS = (
    "ts_code",
    "trade_date",
    "open",
    "high",
    "low",
    "close",
    "pre_close",
    "change",
    "pct_chg",
    "vol",
    "amount",
)
TUSHARE_META_COLUMNS = {"symbol", "name", "area", "industry", "list_date"}
TUSHARE_DAILY_COLUMNS = {*TUSHARE_DAILY_BASE_FIELDS, "volume"}
_STOCK_CODE_RE = re.compile(r"^(?P<code>\d{6})\.(?P<market>SZ|SH|BJ)$", re.IGNORECASE)
_STOCK_TABLE_RE = re.compile(r"^(?P<code>\d{6})_(?P<market>sz|sh|bj)$", re.IGNORECASE)
DEFAULT_COLUMNS = (
    "trade_date",
    "stock_code",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "amount",
)
REQUIRED_COLUMNS = ("trade_date", "stock_code")


@dataclass(frozen=True)
class VerifyStats:
    rows: int
    stocks: int
    min_trade_date: str | None
    max_trade_date: str | None
    duplicate_keys: int
    columns: list[str]


@dataclass(frozen=True)
class BuildStats:
    source_table: str
    output: str
    rows: int
    stocks: int
    min_trade_date: str | None
    max_trade_date: str | None
    duplicate_keys: int
    mode: str
    manifest: str | None
    elapsed_sec: float
    verify: VerifyStats | None = None


def _split_csv(raw: str) -> list[str]:
    return [item.strip() for item in str(raw or "").split(",") if item.strip()]


def _normalize_panel_source(raw: str | None) -> str:
    value = str(raw or DEFAULT_SOURCE).strip().lower()
    aliases = {
        "": DEFAULT_SOURCE,
        "ts": PANEL_SOURCE_TUSHARE,
        "tushare": PANEL_SOURCE_TUSHARE,
        "online": PANEL_SOURCE_TUSHARE,
        "mysql": PANEL_SOURCE_SUMMARY_TABLE,
        "summary": PANEL_SOURCE_SUMMARY_TABLE,
        "summary_table": PANEL_SOURCE_SUMMARY_TABLE,
        "stock_daily_all": PANEL_SOURCE_SUMMARY_TABLE,
    }
    if value not in aliases:
        raise DataValidationError(f"--source 仅支持 tushare/summary_table: {raw!r}")
    return aliases[value]


def _resolve_output_path(raw: str, *, cfg) -> Path:
    path = Path(str(raw or DEFAULT_OUTPUT).strip())
    if path.is_absolute():
        return path
    repo_root = getattr(cfg, "repo_root", None)
    if repo_root is None:
        repo_root = getattr(getattr(cfg, "paths", None), "repo_root", None)
    base = Path(repo_root) if repo_root is not None else Path.cwd()
    return (base / path).resolve()


def _dataset_path(output: Path, *, partition_by_year: bool) -> Path:
    if partition_by_year:
        return output
    return output if output.suffix.lower() == ".parquet" else output.with_suffix(".parquet")


def _manifest_path(output: Path, *, partition_by_year: bool) -> Path:
    dataset = _dataset_path(output, partition_by_year=partition_by_year)
    if partition_by_year:
        return dataset.with_name(f"{dataset.name}.manifest.json")
    return dataset.with_suffix(".manifest.json")


def _normalize_columns(columns: Iterable[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in [*REQUIRED_COLUMNS, *columns]:
        col = str(raw or "").strip()
        if not col:
            continue
        if col.lower() == "ts_code":
            col = "stock_code"
        key = col.casefold()
        if key in seen:
            continue
        _quote_sql_identifier(col, kind="column")
        seen.add(key)
        out.append(col)
    return out


def _parse_include_stock_codes(raw: str | None) -> set[str] | None:
    values = _split_csv(raw or "")
    if not values:
        return None
    out: set[str] = set()
    for value in values:
        token = value.strip().upper()
        code_match = _STOCK_CODE_RE.fullmatch(token)
        if code_match is not None:
            out.add(f"{code_match.group('code')}.{code_match.group('market').upper()}")
            continue
        table_match = _STOCK_TABLE_RE.fullmatch(value.strip())
        if table_match is not None:
            out.add(f"{table_match.group('code')}.{table_match.group('market').upper()}")
            continue
        raise DataValidationError(f"非法股票代码或表名: {value!r}")
    return out


def _parse_tushare_date(value: object) -> pd.Timestamp | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        parsed = pd.to_datetime(raw, format=fmt, errors="coerce")
        if pd.notna(parsed):
            return pd.Timestamp(parsed).normalize()
    return None


def _resolve_tushare_window(
    *,
    args: argparse.Namespace,
    cfg,
    refresh_start_date: str | None,
    refresh_end_date: str | None,
) -> tuple[str, str]:
    start_ts = _parse_date_yyyymmdd_or_iso(refresh_start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(refresh_end_date)
    if start_ts is None:
        start_ts = _parse_date_yyyymmdd_or_iso(str(getattr(getattr(cfg, "backtest", None), "start_time", "") or ""))
    if end_ts is None:
        end_ts = _parse_date_yyyymmdd_or_iso(str(getattr(getattr(cfg, "backtest", None), "end_time", "") or ""))
    if start_ts is None:
        raise DataValidationError("TuShare source 需要 --start-date 或 config.backtest.start_time")
    if end_ts is None:
        end_ts = pd.Timestamp.today().normalize()
    if start_ts > end_ts:
        raise DataValidationError("TuShare source start-date 不能晚于 end-date")
    return start_ts.strftime("%Y%m%d"), end_ts.strftime("%Y%m%d")


def _split_date_range_by_year(start_date: str, end_date: str) -> list[tuple[str, str]]:
    start_ts = pd.Timestamp(_parse_date_yyyymmdd_or_iso(start_date)).normalize()
    end_ts = pd.Timestamp(_parse_date_yyyymmdd_or_iso(end_date)).normalize()
    parts: list[tuple[str, str]] = []
    for year in range(int(start_ts.year), int(end_ts.year) + 1):
        seg_start = max(start_ts, pd.Timestamp(year=year, month=1, day=1))
        seg_end = min(end_ts, pd.Timestamp(year=year, month=12, day=31))
        if seg_start <= seg_end:
            parts.append((seg_start.strftime("%Y%m%d"), seg_end.strftime("%Y%m%d")))
    return parts


def _get_tushare_client(cfg, *, timeout: float | None = None):
    try:
        import tushare as ts
    except Exception as exc:
        raise DataSourceError(f"tushare 未安装，无法在线读取行情: {exc}") from exc
    token = str(getattr(getattr(cfg, "tushare", None), "token", "") or "").strip()
    kwargs = {"timeout": float(timeout)} if timeout is not None else {}
    try:
        return ts.pro_api(token, **kwargs) if token else ts.pro_api(**kwargs)
    except Exception as exc:
        raise DataSourceError(
            f"TuShare pro_api 初始化失败: token={'set' if bool(token) else 'missing'} err={exc}"
        ) from exc


def _resolve_tushare_timeout(raw: object) -> float:
    text = str(raw if raw is not None else os.getenv("TUSHARE_TIMEOUT_SEC", "30")).strip()
    if not text:
        text = "30"
    try:
        timeout = float(text)
    except ValueError as exc:
        raise DataValidationError(f"--tushare-timeout 必须是正数: {raw!r}") from exc
    if timeout <= 0:
        raise DataValidationError(f"--tushare-timeout 必须是正数: {raw!r}")
    return timeout


def _resolve_progress_seconds(raw: object) -> float:
    text = str(raw if raw is not None else "15").strip()
    if not text:
        text = "15"
    try:
        seconds = float(text)
    except ValueError as exc:
        raise DataValidationError(f"--progress-seconds 必须是正数: {raw!r}") from exc
    if seconds <= 0:
        raise DataValidationError(f"--progress-seconds 必须是正数: {raw!r}")
    return seconds


def _load_tushare_stock_basic(pro, *, include: set[str] | None, stock_limit: int) -> list[dict[str, object]]:
    try:
        df = pro.stock_basic(
            exchange="",
            list_status="L",
            fields=TUSHARE_STOCK_BASIC_FIELDS,
        )
    except Exception as exc:
        raise DataSourceError(f"TuShare stock_basic 获取失败: {exc}") from exc
    if df is None or df.empty:
        raise DataSourceError("TuShare stock_basic 返回为空")
    if "ts_code" not in df.columns:
        raise DataValidationError("TuShare stock_basic 缺少 ts_code 列")

    work = df.copy()
    work["ts_code"] = work["ts_code"].astype(str).str.strip().str.upper()
    work = work.loc[work["ts_code"].map(lambda value: _STOCK_CODE_RE.fullmatch(value) is not None)].copy()
    if include is not None:
        work = work.loc[work["ts_code"].isin(include)].copy()
    if work.empty:
        raise DataValidationError("TuShare stock_basic 没有匹配的正常上市股票")
    work = work.drop_duplicates(subset=["ts_code"], keep="last")
    work = work.sort_values("ts_code", key=lambda s: s.str.casefold()).reset_index(drop=True)
    if stock_limit > 0:
        work = work.head(stock_limit)
    return work.to_dict(orient="records")


def _resolve_tushare_workers(raw: object, *, stock_count: int) -> int:
    text = str(raw if raw is not None else "auto").strip().lower()
    if text in {"", "auto"}:
        auto_cap = max(1, int(os.getenv("TUSHARE_AUTO_WORKERS_MAX", "24") or "24"))
        cpu_guess = max(1, (os.cpu_count() or 4) // 2)
        return max(1, min(max(1, int(stock_count)), auto_cap, cpu_guess))
    try:
        workers = int(text)
    except ValueError as exc:
        raise DataValidationError(f"--tushare-workers 必须是正整数或 auto: {raw!r}") from exc
    if workers <= 0:
        raise DataValidationError(f"--tushare-workers 必须是正整数或 auto: {raw!r}")
    return max(1, min(workers, max(1, int(stock_count))))


def _tushare_daily_fields(columns: list[str]) -> str:
    fields = {"ts_code", "trade_date"}
    unsupported: list[str] = []
    for col in columns:
        if col in {"stock_code", "trade_date"}:
            continue
        if col == "volume":
            fields.add("vol")
            continue
        if col in TUSHARE_DAILY_BASE_FIELDS:
            fields.add(col)
            continue
        if col in TUSHARE_META_COLUMNS:
            continue
        unsupported.append(col)
    if unsupported:
        raise DataValidationError(f"TuShare source 不支持请求列: {unsupported}")
    return ",".join([col for col in TUSHARE_DAILY_BASE_FIELDS if col in fields])


def _fetch_tushare_daily_one(
    pro,
    *,
    stock_meta: dict[str, object],
    start_date: str,
    end_date: str,
    columns: list[str],
    fields: str,
) -> pd.DataFrame:
    stock_code = str(stock_meta.get("ts_code") or "").strip().upper()
    if not stock_code:
        return pd.DataFrame(columns=columns)

    stock_start = _parse_date_yyyymmdd_or_iso(start_date)
    list_ts = _parse_tushare_date(stock_meta.get("list_date"))
    if list_ts is not None and stock_start is not None:
        stock_start = max(stock_start, list_ts)
    stock_end = _parse_date_yyyymmdd_or_iso(end_date)
    if stock_start is None or stock_end is None or stock_start > stock_end:
        return pd.DataFrame(columns=columns)

    stock_start_str = stock_start.strftime("%Y%m%d")
    stock_end_str = stock_end.strftime("%Y%m%d")
    year_span = int(stock_end.year) - int(stock_start.year) + 1
    ranges = (
        [(stock_start_str, stock_end_str)]
        if year_span <= 3
        else _split_date_range_by_year(stock_start_str, stock_end_str)
    )

    frames: list[pd.DataFrame] = []
    for seg_start, seg_end in ranges:
        try:
            part = pro.daily(ts_code=stock_code, start_date=seg_start, end_date=seg_end, fields=fields)
        except Exception as exc:
            raise DataSourceError(f"TuShare daily 获取失败: stock={stock_code} {seg_start}~{seg_end} err={exc}") from exc
        if part is not None and not part.empty:
            frames.append(part)
    if not frames:
        return pd.DataFrame(columns=columns)

    out = pd.concat(frames, ignore_index=True)
    if "vol" in out.columns and "volume" in columns:
        out["volume"] = out["vol"]
    out["stock_code"] = stock_code
    for meta_col in TUSHARE_META_COLUMNS:
        if meta_col in columns:
            out[meta_col] = stock_meta.get(meta_col)
    out = out.drop_duplicates(subset=["stock_code", "trade_date"], keep="last")
    return out.loc[:, [col for col in columns if col in out.columns]]


def _read_tushare_panel(
    *,
    cfg,
    args: argparse.Namespace,
    columns: list[str],
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    timeout = _resolve_tushare_timeout(getattr(args, "tushare_timeout", None))
    progress_seconds = _resolve_progress_seconds(getattr(args, "progress_seconds", 15))
    pro = _get_tushare_client(cfg, timeout=timeout)
    include = _parse_include_stock_codes(getattr(args, "include", ""))
    stock_limit = max(0, int(getattr(args, "stock_limit", 0) or 0))
    stock_rows = _load_tushare_stock_basic(pro, include=include, stock_limit=stock_limit)
    fields = _tushare_daily_fields(columns)
    workers = _resolve_tushare_workers(getattr(args, "tushare_workers", "auto"), stock_count=len(stock_rows))
    progress_every = max(1, int(getattr(args, "progress_every", 100) or 100))
    quiet = bool(getattr(args, "quiet", False))
    if not quiet:
        print(f"tushare_panel_workers workers={workers} stocks={len(stock_rows)} timeout_sec={timeout:g}")

    frames: list[pd.DataFrame] = []
    if workers <= 1:
        for idx, stock_meta in enumerate(stock_rows, start=1):
            frame = _fetch_tushare_daily_one(
                pro,
                stock_meta=stock_meta,
                start_date=start_date,
                end_date=end_date,
                columns=columns,
                fields=fields,
            )
            if not frame.empty:
                frames.append(frame)
            if not quiet and (idx == 1 or idx == len(stock_rows) or idx % progress_every == 0):
                print(f"tushare_panel_progress {idx}/{len(stock_rows)} stock={stock_meta.get('ts_code')} rows={len(frame)}")
    else:
        thread_state = threading.local()

        def _thread_client():
            client = getattr(thread_state, "pro", None)
            if client is None:
                client = _get_tushare_client(cfg, timeout=timeout)
                thread_state.pro = client
            return client

        def _fetch_in_thread(stock_meta: dict[str, object]) -> pd.DataFrame:
            return _fetch_tushare_daily_one(
                _thread_client(),
                stock_meta=stock_meta,
                start_date=start_date,
                end_date=end_date,
                columns=columns,
                fields=fields,
            )

        stock_iter = iter(stock_rows)
        pending: dict[object, dict[str, object]] = {}
        submitted = 0
        completed = 0
        started = time.perf_counter()

        def _submit_next(executor: ThreadPoolExecutor) -> bool:
            nonlocal submitted
            try:
                stock_meta = next(stock_iter)
            except StopIteration:
                return False
            future = executor.submit(_fetch_in_thread, stock_meta)
            pending[future] = stock_meta
            submitted += 1
            return True

        executor = ThreadPoolExecutor(max_workers=workers)
        try:
            for _ in range(workers):
                if not _submit_next(executor):
                    break
            if not quiet:
                print(
                    "tushare_panel_submit "
                    f"submitted={submitted}/{len(stock_rows)} pending={len(pending)} "
                    f"start_date={start_date} end_date={end_date}"
                )
            while pending:
                done, _ = wait(tuple(pending), timeout=progress_seconds, return_when=FIRST_COMPLETED)
                if not done:
                    if not quiet:
                        elapsed = time.perf_counter() - started
                        print(
                            "tushare_panel_wait "
                            f"completed={completed}/{len(stock_rows)} pending={len(pending)} "
                            f"submitted={submitted} elapsed_sec={elapsed:.1f}"
                        )
                    continue
                for future in done:
                    stock_meta = pending.pop(future)
                    frame = future.result()
                    completed += 1
                    if not frame.empty:
                        frames.append(frame)
                    if not quiet and (
                        completed == 1 or completed == len(stock_rows) or completed % progress_every == 0
                    ):
                        print(
                            f"tushare_panel_progress {completed}/{len(stock_rows)} "
                            f"stock={stock_meta.get('ts_code')} rows={len(frame)}"
                        )
                    _submit_next(executor)
        except Exception:
            for future in pending:
                future.cancel()
            executor.shutdown(wait=False, cancel_futures=True)
            raise
        else:
            executor.shutdown(wait=True)

    if not frames:
        raise DataSourceError(f"TuShare daily 未返回任何行情: start_date={start_date} end_date={end_date}")
    return pd.concat(frames, ignore_index=True)


def _table_columns(engine, *, db_name: str, table_name: str) -> set[str]:
    from sqlalchemy import text

    query = text(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = :db_name
          AND table_name = :table_name
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(query, {"db_name": db_name, "table_name": table_name}).fetchall()
    return {str(row[0]).lower() for row in rows}


def _summary_table_db_candidates(primary_db: str, *, explicit_db: bool) -> list[str]:
    candidates = [primary_db]
    if explicit_db:
        return candidates
    seen = {primary_db.casefold()}
    for db_name in SUMMARY_TABLE_DB_FALLBACKS:
        db_name = str(db_name or "").strip()
        if not db_name:
            continue
        key = db_name.casefold()
        if key in seen:
            continue
        candidates.append(db_name)
        seen.add(key)
    return candidates


def _resolve_summary_table_source(*, cfg, args: argparse.Namespace, table_name: str):
    explicit_db_raw = str(getattr(args, "db", "") or "").strip()
    db_name = explicit_db_raw or str(getattr(cfg.mysql, "stock_db", "") or "").strip()
    if not db_name:
        raise DataSourceError("mysql.stock_db 为空，无法读取 summary table；也可以传 --db 指定库名")

    errors: list[str] = []
    for candidate_db in _summary_table_db_candidates(db_name, explicit_db=bool(explicit_db_raw)):
        try:
            engine = _get_mysql_engine(candidate_db, cfg=cfg)
            table_cols = _table_columns(engine, db_name=candidate_db, table_name=table_name)
        except DataSourceError as exc:
            errors.append(f"{candidate_db}: {exc}")
            continue
        if table_cols:
            if candidate_db != db_name:
                print(
                    "panel_parquet_db_fallback "
                    f"configured_db={db_name} db={candidate_db} table={table_name}"
                )
            return candidate_db, engine, table_cols
        errors.append(f"{candidate_db}: table missing or empty columns")

    detail = "; ".join(errors)
    raise DataSourceError(
        f"summary table 不存在或没有列: {db_name}.{table_name}；"
        "请确认 [mysql] stock_db、创建 config.local.ini，或传 --db 指定总表所在库"
        + (f"；checked={detail}" if detail else "")
    )


def _available_columns(*, requested: list[str], table_columns: set[str]) -> tuple[list[str], bool]:
    has_volume = "volume" in table_columns
    has_vol = "vol" in table_columns
    out: list[str] = []
    missing: list[str] = []
    for col in requested:
        key = col.lower()
        if key in table_columns:
            out.append(col)
            continue
        if key == "volume" and has_vol:
            out.append(col)
            continue
        missing.append(col)
    if missing:
        raise DataValidationError(f"summary table 缺少请求列: {missing}")
    return out, has_volume


def _build_query(
    *,
    table_name: str,
    columns: list[str],
    has_volume: bool,
    start_date: str | None,
    end_date: str | None,
) -> tuple[str, dict[str, object]]:
    table_ident = _quote_sql_identifier(table_name, kind="table")
    select_exprs: list[str] = []
    for col in columns:
        ident = _quote_sql_identifier(col, kind="column")
        if col == "volume" and not has_volume:
            select_exprs.append(f"`vol` AS {ident}")
            continue
        select_exprs.append(ident)

    where: list[str] = []
    params: dict[str, object] = {}
    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    if start_ts is not None:
        where.append("`trade_date` >= :start_date")
        params["start_date"] = start_ts.strftime("%Y%m%d")
    if end_ts is not None:
        where.append("`trade_date` < :end_excl")
        params["end_excl"] = (end_ts + pd.Timedelta(days=1)).strftime("%Y%m%d")

    where_sql = f"WHERE {' AND '.join(where)} " if where else ""
    query = (
        f"SELECT {', '.join(select_exprs)} "
        f"FROM {table_ident} "
        f"{where_sql}"
        f"ORDER BY `stock_code`, `trade_date`"
    )
    return query, params


def _normalize_panel(df: pd.DataFrame) -> pd.DataFrame:
    missing = sorted(set(REQUIRED_COLUMNS) - set(df.columns), key=str.casefold)
    if missing:
        raise DataValidationError(f"panel 缺少必要列: {missing}")
    out = df.copy()
    out["stock_code"] = out["stock_code"].astype(str).str.strip().str.upper()
    out["trade_date"] = _coerce_trade_date_series(out["trade_date"])
    if out["trade_date"].isna().any():
        bad = out.loc[out["trade_date"].isna()].head(5).to_dict(orient="records")
        raise DataValidationError(f"panel trade_date 存在 NaT: {bad}")
    numeric_cols = [col for col in ("open", "high", "low", "close", "volume", "vol", "amount") if col in out.columns]
    for col in numeric_cols:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out.sort_values(["stock_code", "trade_date"], kind="mergesort", inplace=True)
    return out.reset_index(drop=True)


def _resolve_incremental_window(args: argparse.Namespace) -> tuple[str | None, str | None, int]:
    days = max(0, int(getattr(args, "incremental_days", 0) or 0))
    if days <= 0:
        return args.start_date or None, args.end_date or None, 0
    end_ts = _parse_date_yyyymmdd_or_iso(args.end_date) or pd.Timestamp.today().normalize()
    start_ts = end_ts - pd.Timedelta(days=days - 1)
    return start_ts.strftime("%Y%m%d"), end_ts.strftime("%Y%m%d"), days


def _maybe_include_offset_days(
    start_date: str | None,
    *,
    cfg,
    enabled: bool,
) -> tuple[str | None, int]:
    if not enabled or not start_date:
        return start_date, 0

    offset_days = int(getattr(getattr(cfg, "backtest", None), "offset_days", 0) or 0)
    if offset_days <= 0:
        return start_date, 0

    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    if start_ts is None:
        raise DataValidationError(f"start_date 无法解析，不能应用 offset_days: {start_date!r}")

    buffer_days = max(30, offset_days * 2 + 30)
    cal_start = (start_ts - pd.Timedelta(days=buffer_days)).strftime("%Y%m%d")
    cal_end = (start_ts + pd.Timedelta(days=30)).strftime("%Y%m%d")
    trade_days = get_trade_days_cached(cal_start, cal_end, cfg=cfg)
    if not trade_days:
        raise DataValidationError(
            f"交易日历为空，不能应用 offset_days: start_date={start_date!r} offset_days={offset_days}"
        )

    start_idx = bisect_left(trade_days, start_ts)
    if start_idx >= len(trade_days):
        raise DataValidationError(
            f"start_date 超出交易日历范围，不能应用 offset_days: start_date={start_date!r}"
        )

    offset_idx = start_idx - offset_days
    if offset_idx < 0:
        raise DataValidationError(
            "offset_days 超出交易日历范围，请扩大 tushare.trade_cal_start/end 或减少 offset_days。"
        )
    return trade_days[offset_idx].strftime("%Y%m%d"), offset_days


def _merge_incremental_panel(
    *,
    existing_path: Path,
    delta: pd.DataFrame,
    start_date: str | None,
    end_date: str | None,
) -> pd.DataFrame:
    if not existing_path.exists():
        return delta
    try:
        existing = pd.read_parquet(existing_path)
    except ImportError as exc:
        raise DataSourceError(f"读取已有 Parquet panel 需要 pyarrow 或 fastparquet: {exc}") from exc
    except Exception as exc:
        raise DataSourceError(f"读取已有 Parquet panel 失败: {existing_path}; {exc}") from exc
    if existing.empty:
        return delta
    existing = _normalize_panel(existing)
    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    if start_ts is not None and end_ts is not None:
        keep = existing["trade_date"].lt(start_ts) | existing["trade_date"].gt(end_ts)
    elif start_ts is not None:
        keep = existing["trade_date"].lt(start_ts)
    elif end_ts is not None:
        keep = existing["trade_date"].gt(end_ts)
    else:
        keep = pd.Series(False, index=existing.index)
    merged = pd.concat([existing.loc[keep], delta], ignore_index=True)
    return _normalize_panel(merged)


def _stats(df: pd.DataFrame) -> VerifyStats:
    if df.empty:
        return VerifyStats(
            rows=0,
            stocks=0,
            min_trade_date=None,
            max_trade_date=None,
            duplicate_keys=0,
            columns=list(df.columns),
        )
    dates = _coerce_trade_date_series(df["trade_date"])
    dupes = int(df.duplicated(["stock_code", "trade_date"]).sum())
    return VerifyStats(
        rows=int(len(df)),
        stocks=int(df["stock_code"].nunique()),
        min_trade_date=dates.min().strftime("%Y-%m-%d"),
        max_trade_date=dates.max().strftime("%Y-%m-%d"),
        duplicate_keys=dupes,
        columns=list(df.columns),
    )


def _write_parquet(df: pd.DataFrame, output: Path, *, partition_by_year: bool) -> None:
    if output.exists():
        if output.is_dir():
            shutil.rmtree(output)
        else:
            output.unlink()
    output.parent.mkdir(parents=True, exist_ok=True)
    if not partition_by_year:
        file_path = output if output.suffix.lower() == ".parquet" else output.with_suffix(".parquet")
        file_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(file_path, index=False)
        return

    output.mkdir(parents=True, exist_ok=True)
    work = df.copy()
    work["_year"] = work["trade_date"].dt.year.astype("int64")
    for index, (year, group) in enumerate(work.groupby("_year", sort=True)):
        year_dir = output / f"year={int(year)}"
        year_dir.mkdir(parents=True, exist_ok=True)
        drop_cols = ["_year"]
        if "year" in group.columns:
            drop_cols.append("year")
        part = group.drop(columns=drop_cols).reset_index(drop=True)
        part.to_parquet(year_dir / f"part-{index:05d}.parquet", index=False)


def write_panel_manifest(
    *,
    manifest_path: Path,
    source: str,
    source_table: str,
    source_db: str,
    output: Path,
    partition_by_year: bool,
    columns: list[str],
    stats: VerifyStats,
    mode: str,
    refresh_start_date: str | None,
    refresh_end_date: str | None,
) -> dict[str, object]:
    payload = {
        "format": "parquet",
        "schema_version": 1,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "source": source,
        "source_table": source_table,
        "source_db": source_db,
        "output": str(_dataset_path(output, partition_by_year=partition_by_year)),
        "partition_by_year": bool(partition_by_year),
        "mode": mode,
        "refresh_start_date": refresh_start_date,
        "refresh_end_date": refresh_end_date,
        "rows": stats.rows,
        "stocks": stats.stocks,
        "min_trade_date": stats.min_trade_date,
        "max_trade_date": stats.max_trade_date,
        "duplicate_keys": stats.duplicate_keys,
        "columns": list(columns),
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def verify_panel_parquet(path: str | Path) -> VerifyStats:
    panel_path = Path(path)
    if not panel_path.exists():
        raise DataSourceError(f"Parquet panel 路径不存在: {panel_path}")
    try:
        df = pd.read_parquet(panel_path)
    except ImportError as exc:
        raise DataSourceError(f"读取 Parquet panel 需要 pyarrow 或 fastparquet: {exc}") from exc
    except Exception as exc:
        raise DataSourceError(f"读取 Parquet panel 失败: {panel_path}; {exc}") from exc
    return _stats(_normalize_panel(df)) if not df.empty else _stats(df)


def _format_existing_panel_summary(path: Path, stats: VerifyStats) -> str:
    return (
        "panel_parquet_existing "
        f"path={path} rows={stats.rows} stocks={stats.stocks} "
        f"min_trade_date={stats.min_trade_date} max_trade_date={stats.max_trade_date} "
        f"duplicate_keys={stats.duplicate_keys}"
    )


def _confirm_replace_existing_panel(path: Path, *, input_fn=None) -> bool:
    stats = verify_panel_parquet(path)
    print(_format_existing_panel_summary(path, stats))
    if not sys.stdin.isatty():
        raise DataValidationError(f"输出路径已存在，请加 --replace 覆盖: {path}")
    if input_fn is None:
        input_fn = input
    answer = str(input_fn("是否覆盖已有 Parquet panel？输入 yes 覆盖，其他输入取消: ") or "").strip().lower()
    return answer in {"y", "yes"}


def build_panel_parquet(args: argparse.Namespace) -> BuildStats:
    start = time.perf_counter()
    cfg = get_config(reload=True)

    source = _normalize_panel_source(getattr(args, "source", DEFAULT_SOURCE))
    table = str(args.source_table or DEFAULT_SOURCE_TABLE).strip()
    _quote_sql_identifier(table, kind="table")
    columns = _normalize_columns(_split_csv(args.columns) if args.columns else DEFAULT_COLUMNS)
    output = _resolve_output_path(args.output, cfg=cfg)
    partition_by_year = bool(args.partition_by_year)
    dataset_path = _dataset_path(output, partition_by_year=partition_by_year)
    refresh_start_date, refresh_end_date, incremental_days = _resolve_incremental_window(args)
    mode = "incremental" if incremental_days > 0 else "full"

    if not args.dry_run and dataset_path.exists() and mode != "incremental" and not args.replace:
        if not _confirm_replace_existing_panel(dataset_path):
            raise DataValidationError(f"用户取消覆盖已有 Parquet panel: {dataset_path}")

    source_table = table
    source_db = ""
    if source == PANEL_SOURCE_TUSHARE:
        ts_start_date, ts_end_date = _resolve_tushare_window(
            args=args,
            cfg=cfg,
            refresh_start_date=refresh_start_date,
            refresh_end_date=refresh_end_date,
        )
        requested_start_date = ts_start_date
        ts_start_date, applied_offset_days = _maybe_include_offset_days(
            ts_start_date,
            cfg=cfg,
            enabled=bool(getattr(args, "include_offset_days", False)),
        )
        refresh_start_date = ts_start_date
        refresh_end_date = ts_end_date
        source_table = "tushare.daily"
        source_db = "tushare"
        if applied_offset_days and not getattr(args, "quiet", False):
            print(
                "panel_parquet_offset_days "
                f"offset_days={applied_offset_days} requested_start_date={requested_start_date} "
                f"start_date={ts_start_date}"
            )
        df = _read_tushare_panel(
            cfg=cfg,
            args=args,
            columns=columns,
            start_date=ts_start_date,
            end_date=ts_end_date,
        )
    else:
        requested_start_date = refresh_start_date
        refresh_start_date, applied_offset_days = _maybe_include_offset_days(
            refresh_start_date,
            cfg=cfg,
            enabled=bool(getattr(args, "include_offset_days", False)),
        )
        if applied_offset_days:
            print(
                "panel_parquet_offset_days "
                f"offset_days={applied_offset_days} requested_start_date={requested_start_date} "
                f"start_date={refresh_start_date}"
            )
        source_db, engine, table_cols = _resolve_summary_table_source(
            cfg=cfg,
            args=args,
            table_name=table,
        )
        query_cols, has_volume = _available_columns(requested=columns, table_columns=table_cols)
        query, params = _build_query(
            table_name=table,
            columns=query_cols,
            has_volume=has_volume,
            start_date=refresh_start_date,
            end_date=refresh_end_date,
        )

        from sqlalchemy import text

        df = pd.read_sql(text(query), con=engine, params=params)
    panel = _normalize_panel(df)
    if mode == "incremental":
        panel = _merge_incremental_panel(
            existing_path=dataset_path,
            delta=panel,
            start_date=refresh_start_date,
            end_date=refresh_end_date,
        )
    before = _stats(panel)
    if before.duplicate_keys:
        raise DataValidationError(f"源数据存在重复 stock_code+trade_date: {before.duplicate_keys}")
    if not args.dry_run:
        _write_parquet(panel, output, partition_by_year=partition_by_year)
    verify = verify_panel_parquet(dataset_path) if args.verify and not args.dry_run else None
    manifest = None
    if not args.dry_run:
        manifest_path = _manifest_path(output, partition_by_year=partition_by_year)
        manifest_stats = verify or before
        write_panel_manifest(
            manifest_path=manifest_path,
            source=source,
            source_table=source_table,
            source_db=source_db,
            output=output,
            partition_by_year=partition_by_year,
            columns=manifest_stats.columns,
            stats=manifest_stats,
            mode=mode,
            refresh_start_date=refresh_start_date,
            refresh_end_date=refresh_end_date,
        )
        manifest = str(manifest_path)
    return BuildStats(
        source_table=source_table,
        output=str(dataset_path),
        rows=before.rows,
        stocks=before.stocks,
        min_trade_date=before.min_trade_date,
        max_trade_date=before.max_trade_date,
        duplicate_keys=before.duplicate_keys,
        mode=mode,
        manifest=manifest,
        elapsed_sec=float(time.perf_counter() - start),
        verify=verify,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="从 MySQL stock_daily_all 或 TuShare 在线行情构建本地 Parquet panel 数据集。",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python tools/build_panel_parquet.py --db stock_data_qfq --source-table stock_daily_all --output data/panel_cache/stock_daily.parquet --replace --verify\n"
            "  python tools/build_panel_parquet.py --start-date 20240102 --end-date 20260609 --include-offset-days --verify\n"
            "  python tools/build_panel_parquet.py --source tushare --start-date 20240101 --end-date 20260609 --verify\n"
            "  python tools/build_panel_parquet.py --source tushare --include 000001.SZ,600000.SH --start-date 20260601 --end-date 20260609 --dry-run\n"
        ),
    )
    parser.add_argument(
        "--source",
        default=DEFAULT_SOURCE,
        choices=[PANEL_SOURCE_TUSHARE, PANEL_SOURCE_SUMMARY_TABLE],
        help="数据源。默认 summary_table，读取 MySQL stock_daily_all；tushare 才直接在线拉 TuShare。",
    )
    parser.add_argument("--source-table", default=DEFAULT_SOURCE_TABLE, help="--source summary_table 使用的 MySQL 总表。")
    parser.add_argument("--db", default="", help="--source summary_table 使用的 MySQL 库；默认 config.mysql.stock_db，未显式指定时会尝试 stock_data_qfq。")
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--columns", default=",".join(DEFAULT_COLUMNS))
    parser.add_argument("--start-date", default="")
    parser.add_argument("--end-date", default="")
    parser.add_argument(
        "--include",
        default="",
        help="仅处理这些 TuShare 股票代码或单票表名，逗号分隔，例如 000001.SZ,600000.SH。",
    )
    parser.add_argument("--stock-limit", type=int, default=0, help="TuShare source 调试用：最多处理多少只股票；0 表示不限。")
    parser.add_argument(
        "--tushare-workers",
        default="auto",
        help="TuShare daily 并发线程数；默认 auto（上限默认 24，可用 TUSHARE_AUTO_WORKERS_MAX 调整）。",
    )
    parser.add_argument(
        "--tushare-timeout",
        default=None,
        help="TuShare 单次 HTTP 请求超时秒数；默认 30，可用 TUSHARE_TIMEOUT_SEC 调整。",
    )
    parser.add_argument("--progress-every", type=int, default=100, help="TuShare source 每处理多少只股票输出一次进度。")
    parser.add_argument("--progress-seconds", type=float, default=15, help="TuShare 并发请求无完成结果时，每隔多少秒输出等待状态。")
    parser.add_argument("--quiet", action="store_true", help="减少 TuShare source 进度输出。")
    parser.add_argument("--incremental-days", type=int, default=0, help=">0 时只刷新截至 end-date/today 的最近 N 个自然日，并与旧 Parquet 合并。")
    parser.add_argument("--include-offset-days", action="store_true", help="按 config.backtest.offset_days 将实际拉数起点往前扩展，用于预热指标/择时。")
    parser.add_argument("--partition-by-year", action="store_true")
    parser.add_argument("--replace", action="store_true", help="全量模式下不询问，直接覆盖已有输出。")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="只读取并统计，不写 Parquet。")
    parser.add_argument("--json-out", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    stats = build_panel_parquet(args)
    payload = asdict(stats)
    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        "panel_parquet_done "
        f"source_table={stats.source_table} mode={stats.mode} output={stats.output} rows={stats.rows} "
        f"stocks={stats.stocks} min_trade_date={stats.min_trade_date} "
        f"max_trade_date={stats.max_trade_date} duplicate_keys={stats.duplicate_keys} "
        f"manifest={stats.manifest} elapsed_sec={stats.elapsed_sec:.3f}"
    )
    if stats.verify is not None:
        print(
            "panel_parquet_verify "
            f"rows={stats.verify.rows} stocks={stats.verify.stocks} "
            f"min_trade_date={stats.verify.min_trade_date} max_trade_date={stats.verify.max_trade_date} "
            f"duplicate_keys={stats.verify.duplicate_keys}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
