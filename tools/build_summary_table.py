"""
Build an all-stock daily table from per-stock MySQL tables.

The updater stores one table per stock, for example ``000001_sz``. This tool
materializes those rows into one table keyed by ``(stock_code, trade_date)`` so
later full-market reads and cross-sectional features can scan one table.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import get_config  # noqa: E402
from core.exceptions import DataSourceError, DataValidationError  # noqa: E402
from data.mysql_support import (  # noqa: E402
    _format_sa_error,
    _get_mysql_engine,
    _is_access_denied,
    _load_mysql_cfg_from_files,
    _mysql_credentials_match,
    _quote_sql_identifier,
)
from tools._support.summary_table_schema import (  # noqa: E402
    SourceColumn,  # noqa: F401
    SourceTable,
    TargetColumn,
    build_insert_select_sql,
)
from tools._support.summary_table_schema import build_target_columns as _build_target_columns
from tools._support.summary_table_schema import ensure_target_table as _ensure_target_table
from tools._support.summary_table_sources import attach_source_metadata as _attach_source_metadata  # noqa: E402
from tools._support.summary_table_sources import discover_source_table_names as _discover_source_table_names
from tools._support.summary_table_sources import load_source_tables as _load_source_tables
from tools._support.summary_table_sources import load_tushare_stock_basic as _load_tushare_stock_basic
from tools._support.summary_table_sources import metadata_include_tables as _metadata_include_tables
from tools._support.summary_table_sources import (
    normalize_tushare_stock_basic_frame as _normalize_tushare_stock_basic_frame,  # noqa: F401
)
from tools._support.summary_table_sources import parse_include_tables as _parse_include_tables_from_sources

DEFAULT_TARGET_TABLE = "stock_daily_all"
_SQL_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_]+$")


@dataclass(frozen=True)
class BuildResult:
    source_table_count: int
    target_column_count: int
    affected_rows: int
    elapsed_sec: float


@dataclass(frozen=True)
class InsertResult:
    source_table: SourceTable
    affected_rows: int
    elapsed_sec: float


def _split_csv(raw: str | None) -> list[str]:
    if raw is None:
        return []
    return [part.strip() for part in str(raw).split(",") if part.strip()]


def _validate_identifier(identifier: str, *, kind: str) -> str:
    raw = str(identifier or "").strip()
    if not _SQL_IDENTIFIER_RE.fullmatch(raw):
        raise DataValidationError(f"非法 SQL {kind}: {identifier!r}")
    return raw


def _parse_include_tables(raw: str | None) -> set[str] | None:
    return _parse_include_tables_from_sources(raw, split_csv=_split_csv)


def _parse_date(value: str | None, *, field: str) -> date | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    raise DataValidationError(f"{field} 必须是 YYYYMMDD 或 YYYY-MM-DD: {value!r}")


def _parse_requested_columns(raw: str | None) -> tuple[str, ...] | None:
    values = _split_csv(raw)
    if not values:
        return None

    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        col = _validate_identifier(value, kind="column").lower()
        if col in seen:
            continue
        seen.add(col)
        out.append(col)
    return tuple(out)


def _build_engine_for_workers(db_name: str, *, cfg, workers: int):
    if workers <= 1:
        return _get_mysql_engine(db_name, cfg=cfg)

    try:
        from sqlalchemy import create_engine, text
        from sqlalchemy.exc import SQLAlchemyError
    except Exception as exc:
        raise DataSourceError(f"SQLAlchemy 未安装，无法连接 MySQL: {exc}") from exc

    pool_size = max(1, int(workers))
    max_overflow = max(0, min(pool_size, 8))

    def _new_engine(mysql_cfg):
        return create_engine(
            mysql_cfg.sqlalchemy_url(db_name), pool_pre_ping=True, pool_size=pool_size, max_overflow=max_overflow
        )

    def _probe(engine_obj) -> None:
        with engine_obj.connect() as conn:
            conn.execute(text("SELECT 1"))

    try:
        engine = _new_engine(cfg.mysql)
        _probe(engine)
        return engine
    except SQLAlchemyError as exc:
        err_msg = _format_sa_error(exc)
        if not _is_access_denied(err_msg):
            raise DataSourceError(f"创建多线程 SQLAlchemy engine 失败: db={db_name!r} err={err_msg}") from exc

        fallback_cfg = _load_mysql_cfg_from_files()
        if fallback_cfg is None or _mysql_credentials_match(cfg.mysql, fallback_cfg):
            raise DataSourceError(f"SQL 登录被拒绝: db={db_name!r} user={cfg.mysql.user!r} err={err_msg}") from exc

        try:
            engine = _new_engine(fallback_cfg)
            _probe(engine)
            return engine
        except SQLAlchemyError as exc2:
            err_msg2 = _format_sa_error(exc2)
            raise DataSourceError(
                "主凭据与回退凭据均认证失败: "
                f"primary_user={cfg.mysql.user!r} fallback_user={fallback_cfg.user!r} "
                f"db={db_name!r} err_primary={err_msg} err_fallback={err_msg2}"
            ) from exc2


def _is_retryable_mysql_write_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return (
        "deadlock" in text
        or "lock wait timeout" in text
        or "try restarting transaction" in text
        or "1213" in text
        or "1205" in text
    )


def _insert_one_source_table(
    *,
    engine,
    source_table: SourceTable,
    target_table: str,
    target_columns: Sequence[TargetColumn],
    start_date: date | None,
    end_date: date | None,
    retries: int,
    retry_delay: float,
) -> InsertResult:
    from sqlalchemy import text

    sql, params = build_insert_select_sql(
        source_table=source_table,
        target_table=target_table,
        target_columns=target_columns,
        start_date=start_date,
        end_date=end_date,
    )
    started = time.perf_counter()
    attempts = max(1, int(retries) + 1)
    for attempt in range(1, attempts + 1):
        try:
            with engine.begin() as conn:
                result = conn.execute(text(sql), params)
            return InsertResult(
                source_table=source_table,
                affected_rows=int(result.rowcount or 0),
                elapsed_sec=time.perf_counter() - started,
            )
        except Exception as exc:
            if attempt >= attempts or not _is_retryable_mysql_write_error(exc):
                raise
            time.sleep(max(0.0, float(retry_delay)) * attempt)

    raise RuntimeError(f"{source_table.table_name}: unexpected insert retry state")


def _run_insert_serial(
    *,
    engine,
    source_tables: Sequence[SourceTable],
    target_table: str,
    target_columns: Sequence[TargetColumn],
    start_date: date | None,
    end_date: date | None,
    retries: int,
    retry_delay: float,
    progress_every: int,
    quiet: bool,
) -> int:
    affected_total = 0
    for idx, source in enumerate(source_tables, start=1):
        result = _insert_one_source_table(
            engine=engine,
            source_table=source,
            target_table=target_table,
            target_columns=target_columns,
            start_date=start_date,
            end_date=end_date,
            retries=retries,
            retry_delay=retry_delay,
        )
        affected_total += result.affected_rows
        if not quiet and (idx == 1 or idx == len(source_tables) or idx % progress_every == 0):
            print(
                f"[{idx}/{len(source_tables)}] {source.table_name} -> {target_table} "
                f"affected={result.affected_rows} elapsed={result.elapsed_sec:.2f}s"
            )
    return affected_total


def _run_insert_threaded(
    *,
    engine,
    source_tables: Sequence[SourceTable],
    target_table: str,
    target_columns: Sequence[TargetColumn],
    start_date: date | None,
    end_date: date | None,
    workers: int,
    retries: int,
    retry_delay: float,
    progress_every: int,
    quiet: bool,
) -> int:
    affected_total = 0
    completed = 0
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(
                _insert_one_source_table,
                engine=engine,
                source_table=source,
                target_table=target_table,
                target_columns=target_columns,
                start_date=start_date,
                end_date=end_date,
                retries=retries,
                retry_delay=retry_delay,
            ): source
            for source in source_tables
        }
        for future in as_completed(futures):
            source = futures[future]
            result = future.result()
            completed += 1
            affected_total += result.affected_rows
            if not quiet and (completed == 1 or completed == len(source_tables) or completed % progress_every == 0):
                print(
                    f"[{completed}/{len(source_tables)}] {source.table_name} -> {target_table} "
                    f"affected={result.affected_rows} elapsed={result.elapsed_sec:.2f}s"
                )
    return affected_total


def _read_target_counts(engine, *, target_table: str) -> Mapping[str, object]:
    from sqlalchemy import text

    target_ident = _quote_sql_identifier(target_table, kind="table")
    with engine.connect() as conn:
        row = (
            conn.execute(
                text(
                    f"""
                SELECT COUNT(*) AS row_count,
                       COUNT(DISTINCT stock_code) AS stock_count,
                       MIN(trade_date) AS min_trade_date,
                       MAX(trade_date) AS max_trade_date
                FROM {target_ident}
                """
                )
            )
            .mappings()
            .one()
        )
    return dict(row)


def build_summary_table(args: argparse.Namespace) -> BuildResult:
    cfg = get_config()
    db_name = str(args.db or cfg.mysql.stock_db).strip()
    target_table = _validate_identifier(args.target_table, kind="table")
    start_date = _parse_date(args.start_date, field="--start-date")
    end_date = _parse_date(args.end_date, field="--end-date")
    if start_date is not None and end_date is not None and start_date > end_date:
        raise DataValidationError("--start-date 不能晚于 --end-date")

    include_tables = _parse_include_tables(args.include)
    requested_columns = _parse_requested_columns(args.columns)
    workers = max(1, int(args.workers or 1))
    engine = _build_engine_for_workers(db_name, cfg=cfg, workers=workers)
    stock_metadata: dict[str, Mapping[str, object]] = {}
    stock_list_source = str(getattr(args, "stock_list_source", "tushare") or "tushare").strip().lower()
    if stock_list_source == "tushare":
        stock_metadata = _load_tushare_stock_basic(cfg=cfg)
        online_tables = _metadata_include_tables(stock_metadata)
        include_tables = online_tables if include_tables is None else include_tables & online_tables
        if not include_tables:
            raise DataValidationError("TuShare 在线股票列表与 --include 没有交集，无法构建总表")

    table_names = _discover_source_table_names(
        engine,
        db_name=db_name,
        target_table=target_table,
        include_tables=include_tables,
        limit=max(0, int(args.limit or 0)),
    )
    source_tables = _load_source_tables(engine, db_name=db_name, table_names=table_names)
    if not source_tables:
        raise DataValidationError(f"未发现可聚合的单股表: db={db_name!r}")
    source_tables = _attach_source_metadata(source_tables, stock_metadata)

    target_columns = _build_target_columns(source_tables, requested_columns=requested_columns)
    started = time.perf_counter()

    print(
        "summary_table_plan "
        f"db={db_name} target={target_table} sources={len(source_tables)} "
        f"columns={len(target_columns)} workers={workers} dry_run={bool(args.dry_run)} "
        f"replace={bool(args.replace)} "
        f"stock_list_source={stock_list_source} stock_list_count={len(stock_metadata) or 'mysql_tables'}"
    )
    print("summary_table_sources_head " + ", ".join(f"{src.table_name}:{src.stock_code}" for src in source_tables[:8]))
    if args.dry_run:
        print("DRY RUN: 未写入数据库；加 --execute 才会创建/更新目标表。")
        return BuildResult(len(source_tables), len(target_columns), 0, time.perf_counter() - started)

    _ensure_target_table(
        engine, db_name=db_name, target_table=target_table, columns=target_columns, replace=bool(args.replace)
    )

    progress_every = max(1, int(args.progress_every or 1))
    insert_kwargs = {
        "engine": engine,
        "source_tables": source_tables,
        "target_table": target_table,
        "target_columns": target_columns,
        "start_date": start_date,
        "end_date": end_date,
        "retries": max(0, int(args.retries or 0)),
        "retry_delay": max(0.0, float(args.retry_delay or 0.0)),
        "progress_every": progress_every,
        "quiet": bool(args.quiet),
    }
    if workers <= 1:
        affected_total = _run_insert_serial(**insert_kwargs)
    else:
        affected_total = _run_insert_threaded(**insert_kwargs, workers=workers)

    if args.verify:
        counts = _read_target_counts(engine, target_table=target_table)
        print(
            "summary_table_verify "
            f"rows={int(counts.get('row_count') or 0)} "
            f"stocks={int(counts.get('stock_count') or 0)} "
            f"min_trade_date={counts.get('min_trade_date')} "
            f"max_trade_date={counts.get('max_trade_date')}"
        )

    elapsed = time.perf_counter() - started
    print(
        "summary_table_done "
        f"sources={len(source_tables)} columns={len(target_columns)} "
        f"affected={affected_total} elapsed={elapsed:.2f}s"
    )
    return BuildResult(len(source_tables), len(target_columns), affected_total, elapsed)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="逐个读取 MySQL 单股表，聚合为 stock_code/trade_date 主键的全市场总表。"
    )
    parser.add_argument("--db", default="", help="源库/目标库，默认读取 config.ini 的 mysql.stock_db。")
    parser.add_argument(
        "--target-table", default=DEFAULT_TARGET_TABLE, help=f"目标总表名，默认 {DEFAULT_TARGET_TABLE}。"
    )
    parser.add_argument(
        "--stock-list-source",
        choices=["tushare", "mysql_tables"],
        default="tushare",
        help=(
            "股票清单来源：tushare=每次在线获取当前正常上市股票列表并过滤单股表；"
            "mysql_tables=旧行为，直接扫描库内单股表。默认 tushare。"
        ),
    )
    parser.add_argument("--include", default="", help="只处理这些股票代码或表名，逗号分隔，例如 000001.SZ,600000.SH。")
    parser.add_argument("--limit", type=int, default=0, help="最多处理多少张单股表；0 表示不限。")
    parser.add_argument("--start-date", default="", help="可选起始交易日，YYYYMMDD 或 YYYY-MM-DD。")
    parser.add_argument("--end-date", default="", help="可选结束交易日，YYYYMMDD 或 YYYY-MM-DD。")
    parser.add_argument(
        "--columns", default="", help="可选字段白名单，逗号分隔；stock_code/ts_code/trade_date 会自动保留。"
    )
    parser.add_argument("--replace", dest="replace", action="store_true", help="写入前先 DROP 目标表并重建（默认）。")
    parser.add_argument("--no-replace", dest="replace", action="store_false", help="不重建目标表，按主键增量 upsert。")
    parser.add_argument("--execute", dest="dry_run", action="store_false", help="实际创建/更新目标表。")
    parser.add_argument("--dry-run", dest="dry_run", action="store_true", help="只打印计划，不写数据库。")
    parser.set_defaults(dry_run=True, replace=True)
    parser.add_argument("--verify", action="store_true", help="写入后统计目标表行数、股票数和日期范围。")
    parser.add_argument("--workers", type=int, default=1, help="并发写入线程数；默认 1。建议从 4 开始试。")
    parser.add_argument("--retries", type=int, default=2, help="遇到 MySQL 死锁/锁等待超时时的重试次数；默认 2。")
    parser.add_argument("--retry-delay", type=float, default=0.5, help="重试退避基准秒数；默认 0.5。")
    parser.add_argument("--progress-every", type=int, default=100, help="每处理多少张表输出一次进度。")
    parser.add_argument("--quiet", action="store_true", help="减少逐表进度输出。")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    build_summary_table(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
