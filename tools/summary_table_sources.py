"""Source table discovery and TuShare metadata for summary-table builds."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
import re
from typing import Mapping, Sequence

import pandas as pd

from core.exceptions import DataSourceError, DataValidationError
from data.tushare_client import create_tushare_client, redact_tushare_error, resolve_required_tushare_token
from .summary_table_schema import SourceColumn, SourceTable, normalize_sql_type


TUSHARE_STOCK_BASIC_FIELDS = "ts_code,symbol,name,area,industry,list_date"
_STOCK_TABLE_RE = re.compile(r"^(?P<code>\d{6})_(?P<market>sz|sh|bj)$", re.IGNORECASE)
_STOCK_CODE_RE = re.compile(r"^(?P<code>\d{6})\.(?P<market>SZ|SH|BJ)$", re.IGNORECASE)
_SQL_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_]+$")


def stock_code_from_table(table_name: str) -> str | None:
    match = _STOCK_TABLE_RE.fullmatch(str(table_name or "").strip())
    if match is None:
        return None
    return f"{match.group('code')}.{match.group('market').upper()}"


def table_name_from_stock_code(stock_code: str) -> str:
    raw = str(stock_code or "").strip()
    match = _STOCK_CODE_RE.fullmatch(raw)
    if match is None:
        raise DataValidationError(f"非法股票代码: {stock_code!r}")
    return f"{match.group('code')}_{match.group('market').lower()}"


def parse_include_tables(raw: str | None, *, split_csv) -> set[str] | None:
    values = split_csv(raw)
    if not values:
        return None
    tables: set[str] = set()
    for value in values:
        tables.add(
            value.lower()
            if stock_code_from_table(value) is not None
            else table_name_from_stock_code(value).lower()
        )
    return tables


def parse_tushare_date(value: object) -> date | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def clean_tushare_text(value: object) -> str | None:
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    return text or None


def normalize_tushare_stock_basic_frame(df: pd.DataFrame) -> dict[str, Mapping[str, object]]:
    if df is None or df.empty:
        raise DataSourceError("TuShare stock_basic 返回为空")
    if "ts_code" not in df.columns:
        raise DataValidationError("TuShare stock_basic 缺少 ts_code 列")
    work = df.copy()
    work["ts_code"] = work["ts_code"].astype(str).str.strip().str.upper()
    work = work.loc[work["ts_code"].map(lambda value: _STOCK_CODE_RE.fullmatch(value) is not None)].copy()
    if work.empty:
        raise DataValidationError("TuShare stock_basic 未返回合法 A 股 ts_code")
    work = work.drop_duplicates(subset=["ts_code"], keep="last").sort_values(
        "ts_code", key=lambda values: values.str.casefold()
    )
    result: dict[str, Mapping[str, object]] = {}
    for row in work.to_dict(orient="records"):
        ts_code = str(row["ts_code"]).strip().upper()
        meta: dict[str, object] = {"ts_code": ts_code}
        for col in ("symbol", "name", "area", "industry"):
            value = clean_tushare_text(row.get(col))
            if value is not None:
                meta[col] = value
        list_date = parse_tushare_date(row.get("list_date"))
        if list_date is not None:
            meta["list_date"] = list_date
        result[ts_code] = meta
    return result


def load_tushare_stock_basic(*, cfg) -> dict[str, Mapping[str, object]]:
    token = resolve_required_tushare_token(cfg=cfg)
    try:
        pro = create_tushare_client(token)
        data = pro.stock_basic(exchange="", list_status="L", fields=TUSHARE_STOCK_BASIC_FIELDS)
    except Exception as exc:
        message = redact_tushare_error(exc, token=token)
        raise DataSourceError(f"TuShare stock_basic 获取失败: token=set err={message}") from None
    return normalize_tushare_stock_basic_frame(data)


def metadata_include_tables(metadata_by_stock: Mapping[str, Mapping[str, object]]) -> set[str]:
    return {table_name_from_stock_code(stock_code).lower() for stock_code in metadata_by_stock}


def attach_source_metadata(
    source_tables: Sequence[SourceTable],
    metadata_by_stock: Mapping[str, Mapping[str, object]],
) -> list[SourceTable]:
    if not metadata_by_stock:
        return list(source_tables)
    return [
        SourceTable(
            table_name=source.table_name,
            stock_code=source.stock_code,
            columns=source.columns,
            metadata=metadata_by_stock.get(source.stock_code),
        )
        for source in source_tables
    ]


def discover_source_table_names(
    engine,
    *,
    db_name: str,
    target_table: str,
    include_tables: set[str] | None,
    limit: int,
) -> list[str]:
    from sqlalchemy import text

    query = text(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = :db_name
          AND table_type = 'BASE TABLE'
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(query, {"db_name": db_name}).fetchall()
    target_lower = target_table.lower()
    names = []
    for row in rows:
        table_name = str(row[0])
        table_lower = table_name.lower()
        if table_lower == target_lower:
            continue
        if include_tables is not None and table_lower not in include_tables:
            continue
        if stock_code_from_table(table_name) is not None:
            names.append(table_name)
    names = sorted(names, key=str.casefold)
    return names[:limit] if limit > 0 else names


def load_source_tables(engine, *, db_name: str, table_names: Sequence[str]) -> list[SourceTable]:
    if not table_names:
        return []
    from sqlalchemy import bindparam, text

    table_name_set = {name.lower() for name in table_names}
    table_name_by_lower = {name.lower(): name for name in table_names}
    query = text(
        """
        SELECT table_name AS table_name, column_name AS column_name,
               data_type AS data_type, character_maximum_length AS character_maximum_length,
               numeric_precision AS numeric_precision, numeric_scale AS numeric_scale,
               ordinal_position AS ordinal_position
        FROM information_schema.columns
        WHERE table_schema = :db_name AND table_name IN :table_names
        ORDER BY table_name, ordinal_position
        """
    ).bindparams(bindparam("table_names", expanding=True))
    rows_by_table: dict[str, list[Mapping[str, object]]] = defaultdict(list)
    with engine.connect() as conn:
        rows = conn.execute(query, {"db_name": db_name, "table_names": list(table_names)}).mappings()
        for row in rows:
            table_lower = str(row.get("table_name") or "").lower()
            if table_lower in table_name_set:
                rows_by_table[table_lower].append(row)

    out: list[SourceTable] = []
    for table_lower in sorted(table_name_set, key=str.casefold):
        table_name = table_name_by_lower[table_lower]
        stock_code = stock_code_from_table(table_name)
        if stock_code is None:
            continue
        columns: dict[str, SourceColumn] = {}
        for row in rows_by_table.get(table_lower, []):
            source_name = str(row.get("column_name") or "").strip()
            if not _SQL_IDENTIFIER_RE.fullmatch(source_name):
                continue
            target_name = source_name.lower()
            if target_name not in columns:
                columns[target_name] = SourceColumn(
                    name=target_name,
                    source_name=source_name,
                    sql_type=normalize_sql_type(row, target_name=target_name),
                )
        if "trade_date" in columns:
            out.append(SourceTable(table_name=table_name, stock_code=stock_code, columns=columns))
    return out


__all__ = [
    "SourceColumn", "SourceTable", "attach_source_metadata", "discover_source_table_names",
    "load_source_tables", "load_tushare_stock_basic", "metadata_include_tables",
    "normalize_tushare_stock_basic_frame", "parse_include_tables", "stock_code_from_table",
    "table_name_from_stock_code",
]
