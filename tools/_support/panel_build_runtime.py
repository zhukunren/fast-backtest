"""Runtime orchestration for the distributable Panel builder."""

from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict
from pathlib import Path

import pandas as pd

from config import get_config
from core.exceptions import DataSourceError, DataValidationError
from data.incomplete_ohlcv import configured_incomplete_ohlcv_policy
from data.tushare_client import resolve_required_tushare_token
from tools._support.panel_build_config import resolve_tushare_timeout, resolve_workers
from tools._support.panel_build_outputs import (
    normalize_panel_frame,
    verify_panel_parquet,
    write_panel_manifest,
    write_panel_sidecars,
)
from tools._support.panel_build_sources import (
    dataset_path,
    fetch_tushare_stock_basic,
    get_panel_mysql_engine,
    get_tushare_client,
    load_tushare_trade_calendar,
    manifest_path,
    normalize_columns,
    parse_include_stock_codes,
    read_stock_table,
    resolve_output_path,
    select_tushare_stock_rows,
    split_csv,
)
from tools._support.panel_build_stats import DEFAULT_COLUMNS, DEFAULT_OUTPUT, BuildStats, StatsAccumulator, VerifyStats


def _replace_output(tmp_path: Path, panel_path: Path) -> None:
    if panel_path.is_dir():
        raise DataValidationError(f"默认 panel 输出必须是单文件，当前路径是目录: {panel_path}")
    os.replace(tmp_path, panel_path)


class PanelBuildSink:
    def __init__(
        self,
        *,
        pa,
        pq,
        args: argparse.Namespace,
        dataset_path: Path,
        tmp_path: Path,
        stock_count: int,
        stats: StatsAccumulator,
        incomplete_ohlcv_policy: str,
    ) -> None:
        self.pa = pa
        self.pq = pq
        self.args = args
        self.dataset_path = dataset_path
        self.tmp_path = tmp_path
        self.stock_count = stock_count
        self.stats = stats
        self.incomplete_ohlcv_policy = incomplete_ohlcv_policy
        self.writer = None
        self.schema = None
        self.written = False
        self.started = time.perf_counter()
        self.progress_every = max(1, int(args.progress_every or 100))

    def handle(self, completed: int, stock_code: str, frame: pd.DataFrame) -> None:
        if not frame.empty:
            panel = normalize_panel_frame(frame, incomplete_ohlcv_policy=self.incomplete_ohlcv_policy)
            self.stats.add_incomplete_ohlcv(panel)
            self.stats.add(panel)
            table = (
                self.pa.Table.from_pandas(panel, schema=self.schema, preserve_index=False)
                if self.schema is not None
                else None
            )
            if not self.args.dry_run:
                if self.schema is None:
                    table = self.pa.Table.from_pandas(panel, preserve_index=False)
                    self.schema = table.schema
                    self.dataset_path.parent.mkdir(parents=True, exist_ok=True)
                    self.writer = self.pq.ParquetWriter(str(self.tmp_path), self.schema, compression="snappy")
                self.writer.write_table(table)
                self.written = True
        should_report = completed == 1 or completed == self.stock_count or completed % self.progress_every == 0
        if not self.args.quiet and should_report:
            elapsed = time.perf_counter() - self.started
            print(
                f"panel_build_progress {completed}/{self.stock_count} stock={stock_code} "
                f"rows={len(frame)} total_rows={self.stats.rows} elapsed_sec={elapsed:.1f}"
            )

    def close(self) -> None:
        if self.writer is not None:
            self.writer.close()
            self.writer = None


def _load_serial_stock_frames(*, stock_rows, engine, db_name: str, columns: list[str], sink: PanelBuildSink) -> None:
    for completed, stock_meta in enumerate(stock_rows, start=1):
        stock_code = str(stock_meta.get("ts_code") or "").strip().upper()
        frame = read_stock_table(engine=engine, db_name=db_name, stock_meta=stock_meta, columns=columns)
        sink.handle(completed, stock_code, frame)


def _load_parallel_stock_frames(
    *, stock_rows, engine, db_name: str, columns: list[str], workers: int, sink: PanelBuildSink
) -> None:
    stock_iter = iter(stock_rows)
    pending: dict[object, tuple[int, dict[str, object]]] = {}
    ready: dict[int, tuple[dict[str, object], pd.DataFrame]] = {}
    next_index = 0
    next_submit_index = 0
    completed = 0

    def submit_next(executor: ThreadPoolExecutor) -> bool:
        nonlocal next_submit_index
        try:
            stock_meta = next(stock_iter)
        except StopIteration:
            return False
        future = executor.submit(
            read_stock_table, engine=engine, db_name=db_name, stock_meta=stock_meta, columns=columns
        )
        pending[future] = (next_submit_index, stock_meta)
        next_submit_index += 1
        return True

    executor = ThreadPoolExecutor(max_workers=workers)
    try:
        for _ in range(workers):
            if not submit_next(executor):
                break
        while pending:
            done, _ = wait(tuple(pending), return_when=FIRST_COMPLETED)
            for future in done:
                index, stock_meta = pending.pop(future)
                ready[index] = (stock_meta, future.result())
                submit_next(executor)
            while next_index in ready:
                stock_meta, frame = ready.pop(next_index)
                completed += 1
                sink.handle(completed, str(stock_meta.get("ts_code") or "").strip().upper(), frame)
                next_index += 1
    except Exception:
        for future in pending:
            future.cancel()
        executor.shutdown(wait=False, cancel_futures=True)
        raise
    else:
        executor.shutdown(wait=True)


def _load_stock_frames(
    *, stock_rows, engine, db_name: str, columns: list[str], workers: int, sink: PanelBuildSink
) -> None:
    ordered = sorted(stock_rows, key=lambda row: str(row.get("ts_code") or "").strip().casefold())
    if workers <= 1:
        return _load_serial_stock_frames(stock_rows=ordered, engine=engine, db_name=db_name, columns=columns, sink=sink)
    return _load_parallel_stock_frames(
        stock_rows=ordered, engine=engine, db_name=db_name, columns=columns, workers=workers, sink=sink
    )


def _validate_and_commit_panel(
    *, stats: StatsAccumulator, sink: PanelBuildSink, db_name: str, dry_run: bool, tmp_path: Path, dataset_path: Path
) -> VerifyStats:
    snapshot = stats.snapshot()
    if snapshot.rows <= 0:
        raise DataSourceError(f"MySQL 单股表未读取到任何行情: db={db_name}")
    if snapshot.duplicate_keys:
        raise DataValidationError(f"源数据存在重复 stock_code+trade_date: {snapshot.duplicate_keys}")
    sink.close()
    if not dry_run:
        if not sink.written:
            raise DataSourceError("没有写入任何 Parquet row group")
        _replace_output(tmp_path, dataset_path)
    return snapshot


def _build_mysql_tables_panel(
    *, cfg, args: argparse.Namespace, db_name: str, columns: list[str], output: Path, stock_rows
) -> VerifyStats:
    policy = configured_incomplete_ohlcv_policy(cfg)
    pa = pq = None
    if not args.dry_run:
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
        except ImportError as exc:
            raise DataSourceError(f"写入 Parquet panel 需要 pyarrow: {exc}") from exc
    workers = resolve_workers(args.workers, stock_count=len(stock_rows))
    engine = get_panel_mysql_engine(db_name, cfg=cfg, workers=workers)
    dispose_engine = workers > 1
    panel_path = dataset_path(output)
    tmp_path = panel_path.with_name(f".{panel_path.name}.tmp-{os.getpid()}-{time.time_ns()}")
    stats = StatsAccumulator(columns, incomplete_ohlcv_policy=policy)
    sink = PanelBuildSink(
        pa=pa,
        pq=pq,
        args=args,
        dataset_path=panel_path,
        tmp_path=tmp_path,
        stock_count=len(stock_rows),
        stats=stats,
        incomplete_ohlcv_policy=policy,
    )
    try:
        if not args.quiet:
            print(f"panel_build_start db={db_name} stocks={len(stock_rows)} workers={workers} output={panel_path}")
        _load_stock_frames(
            stock_rows=stock_rows, engine=engine, db_name=db_name, columns=columns, workers=workers, sink=sink
        )
        return _validate_and_commit_panel(
            stats=stats, sink=sink, db_name=db_name, dry_run=args.dry_run, tmp_path=tmp_path, dataset_path=panel_path
        )
    finally:
        sink.close()
        if dispose_engine:
            dispose_fn = getattr(engine, "dispose", None)
            if callable(dispose_fn):
                dispose_fn()
        tmp_path.unlink(missing_ok=True)


def build_panel_parquet(args: argparse.Namespace) -> BuildStats:
    started = time.perf_counter()
    cfg = get_config(reload=True)
    policy = configured_incomplete_ohlcv_policy(cfg)
    db_name = str(args.db or getattr(cfg.mysql, "stock_db", "") or "").strip()
    if not db_name:
        raise DataSourceError("mysql.stock_db 为空，无法读取 MySQL 单股表；也可以传 --db 指定库名")
    columns = normalize_columns(split_csv(args.columns) if args.columns else DEFAULT_COLUMNS)
    output = resolve_output_path(args.output, cfg=cfg)
    panel_path = dataset_path(output)
    token = resolve_required_tushare_token(cfg=cfg)
    pro = get_tushare_client(cfg, timeout=resolve_tushare_timeout(args.tushare_timeout), token=token)
    stock_basic = fetch_tushare_stock_basic(pro, token=token)
    stock_rows = select_tushare_stock_rows(
        stock_basic, include=parse_include_stock_codes(args.include), stock_limit=max(0, int(args.stock_limit or 0))
    )
    tushare_cfg = getattr(cfg, "tushare", None)
    calendar_start = str(args.calendar_start or getattr(tushare_cfg, "trade_cal_start", "") or "19900101").strip()
    calendar_end = str(args.calendar_end or getattr(tushare_cfg, "trade_cal_end", "") or "20351231").strip()
    trade_calendar = load_tushare_trade_calendar(
        pro,
        exchange=str(getattr(tushare_cfg, "exchange", "") or ""),
        start_date=calendar_start,
        end_date=calendar_end,
        token=token,
    )
    stats = _build_mysql_tables_panel(
        cfg=cfg, args=args, db_name=db_name, columns=columns, output=output, stock_rows=stock_rows
    )
    verify = (
        verify_panel_parquet(panel_path, incomplete_ohlcv_policy=policy) if args.verify and not args.dry_run else None
    )
    manifest = None
    sidecars = None
    if not args.dry_run:
        sidecars = write_panel_sidecars(dataset_path=panel_path, stock_basic=stock_basic, trade_calendar=trade_calendar)
        manifest_file = manifest_path(output)
        write_panel_manifest(
            manifest_path=manifest_file,
            source_db=db_name,
            output=output,
            columns=(verify or stats).columns,
            stats=verify or stats,
            incomplete_ohlcv=stats.incomplete_ohlcv,
            sidecars=sidecars,
        )
        manifest = str(manifest_file)
    return BuildStats(
        source_table="mysql_stock_tables",
        output=str(panel_path),
        rows=stats.rows,
        stocks=stats.stocks,
        min_trade_date=stats.min_trade_date,
        max_trade_date=stats.max_trade_date,
        duplicate_keys=stats.duplicate_keys,
        mode="full",
        manifest=manifest,
        elapsed_sec=float(time.perf_counter() - started),
        verify=verify,
        incomplete_ohlcv=stats.incomplete_ohlcv,
        sidecars=sidecars,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="默认构建：TuShare stock_basic 股票列表 + MySQL 单股表全量数据 -> data/panel_cache/stock_daily.parquet。",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument("--db", default="", help="MySQL 股票行情库；默认 config.mysql.stock_db。")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help=f"输出 Parquet 文件；默认 {DEFAULT_OUTPUT}。")
    parser.add_argument("--columns", default=",".join(DEFAULT_COLUMNS), help="输出字段，逗号分隔。")
    parser.add_argument("--include", default="", help="仅处理这些 TuShare 股票代码或单票表名，逗号分隔。")
    parser.add_argument("--stock-limit", type=int, default=0, help="调试用：最多处理多少只股票；0 表示不限。")
    parser.add_argument("--workers", default="auto", help="MySQL 单股表读取线程数；默认 auto。")
    parser.add_argument("--progress-every", type=int, default=100, help="每处理多少只股票输出一次进度。")
    parser.add_argument("--tushare-timeout", default=None, help="TuShare catalog 请求超时秒数；默认 30。")
    parser.add_argument("--calendar-start", default="", help="trade_calendar.csv 起始日期。")
    parser.add_argument("--calendar-end", default="", help="trade_calendar.csv 结束日期。")
    parser.add_argument("--quiet", action="store_true", help="减少进度输出。")
    parser.add_argument("--verify", action="store_true", help="写入后重新读取 Parquet 校验统计。")
    parser.add_argument("--dry-run", action="store_true", help="只读取并统计，不写 Parquet。")
    parser.add_argument("--json-out", default="", help="可选：写出 BuildStats JSON。")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    stats = build_panel_parquet(args)
    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(asdict(stats), ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        "panel_parquet_done "
        f"source_table={stats.source_table} mode={stats.mode} output={stats.output} rows={stats.rows} "
        f"stocks={stats.stocks} min_trade_date={stats.min_trade_date} max_trade_date={stats.max_trade_date} "
        f"duplicate_keys={stats.duplicate_keys} manifest={stats.manifest} elapsed_sec={stats.elapsed_sec:.3f}"
    )
    if stats.verify is not None:
        print(
            f"panel_parquet_verify rows={stats.verify.rows} stocks={stats.verify.stocks} min_trade_date={stats.verify.min_trade_date} max_trade_date={stats.verify.max_trade_date} duplicate_keys={stats.verify.duplicate_keys}"
        )
    return 0


__all__ = ["PanelBuildSink", "build_panel_parquet", "build_parser", "main"]
