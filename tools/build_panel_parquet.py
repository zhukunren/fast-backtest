"""Build a local Parquet panel dataset from the MySQL all-stock summary table."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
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
from data.trade_calendar import _parse_date_yyyymmdd_or_iso  # noqa: E402


DEFAULT_SOURCE_TABLE = "stock_daily_all"
DEFAULT_OUTPUT = "data/panel_cache/stock_daily"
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


def build_panel_parquet(args: argparse.Namespace) -> BuildStats:
    start = time.perf_counter()
    cfg = get_config(reload=True)
    db_name = str(getattr(cfg.mysql, "stock_db", "") or "").strip()
    if not db_name:
        raise DataSourceError("mysql.stock_db 为空，无法读取 summary table")

    table = str(args.source_table or DEFAULT_SOURCE_TABLE).strip()
    _quote_sql_identifier(table, kind="table")
    columns = _normalize_columns(_split_csv(args.columns) if args.columns else DEFAULT_COLUMNS)
    output = _resolve_output_path(args.output, cfg=cfg)
    partition_by_year = bool(args.partition_by_year)
    dataset_path = _dataset_path(output, partition_by_year=partition_by_year)
    refresh_start_date, refresh_end_date, incremental_days = _resolve_incremental_window(args)
    mode = "incremental" if incremental_days > 0 else "full"

    engine = _get_mysql_engine(db_name, cfg=cfg)
    table_cols = _table_columns(engine, db_name=db_name, table_name=table)
    if not table_cols:
        raise DataSourceError(f"summary table 不存在或没有列: {db_name}.{table}")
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
        if dataset_path.exists() and mode != "incremental" and not args.replace:
            raise DataValidationError(f"输出路径已存在，请加 --replace 覆盖: {dataset_path}")
        _write_parquet(panel, output, partition_by_year=partition_by_year)
    verify = verify_panel_parquet(dataset_path) if args.verify and not args.dry_run else None
    manifest = None
    if not args.dry_run:
        manifest_path = _manifest_path(output, partition_by_year=partition_by_year)
        manifest_stats = verify or before
        write_panel_manifest(
            manifest_path=manifest_path,
            source_table=table,
            source_db=db_name,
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
        source_table=table,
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
        description="从 MySQL stock_daily_all 构建本地 Parquet panel 数据集。",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python tools/build_panel_parquet.py --source-table stock_daily_all --output data/panel_cache/stock_daily --partition-by-year --replace --verify\n"
            "  python tools/build_panel_parquet.py --source-table stock_daily_all --output data/panel_cache/stock_daily.parquet --replace --verify\n"
        ),
    )
    parser.add_argument("--source-table", default=DEFAULT_SOURCE_TABLE)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--columns", default=",".join(DEFAULT_COLUMNS))
    parser.add_argument("--start-date", default="")
    parser.add_argument("--end-date", default="")
    parser.add_argument("--incremental-days", type=int, default=0, help=">0 时只从 MySQL 刷新截至 end-date/today 的最近 N 个自然日，并与旧 Parquet 合并。")
    parser.add_argument("--partition-by-year", action="store_true")
    parser.add_argument("--replace", action="store_true")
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
