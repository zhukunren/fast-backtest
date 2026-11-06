"""Schema discovery, SQL generation and target validation for summary-table builds."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Mapping, Sequence

from core.exceptions import DataValidationError
from data.mysql_support import _quote_sql_identifier

_FRONT_COLUMNS = (
    "stock_code",
    "ts_code",
    "symbol",
    "name",
    "area",
    "industry",
    "list_date",
    "trade_date",
    "open",
    "high",
    "low",
    "close",
    "pre_close",
    "change",
    "pct_chg",
    "volume",
    "vol",
    "amount",
)
_KEY_COLUMNS = {"stock_code", "trade_date"}
_INTEGER_TYPES = ("tinyint", "smallint", "mediumint", "int", "bigint")
_TEXT_TYPES = {"tinytext", "text", "mediumtext", "longtext"}
_CANONICAL_ALIASES = {"volume": ("volume", "vol"), "vol": ("vol", "volume")}
_TUSHARE_STOCK_BASIC_COLUMN_TYPES = {
    "ts_code": "VARCHAR(20)",
    "symbol": "VARCHAR(20)",
    "name": "VARCHAR(100)",
    "area": "VARCHAR(100)",
    "industry": "VARCHAR(100)",
    "list_date": "DATE",
}


@dataclass(frozen=True)
class SourceColumn:
    name: str
    source_name: str
    sql_type: str


@dataclass(frozen=True)
class SourceTable:
    table_name: str
    stock_code: str
    columns: Mapping[str, SourceColumn]
    metadata: Mapping[str, object] | None = None


@dataclass(frozen=True)
class TargetColumn:
    name: str
    sql_type: str


def _to_int(value: object, default: int) -> int:
    try:
        if value is None:
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def _mapping_get_ci(row: Mapping[str, object], key: str) -> object:
    if key in row:
        return row[key]
    key_lower = key.lower()
    for row_key, value in row.items():
        if str(row_key).lower() == key_lower:
            return value
    return None


def normalize_sql_type(row: Mapping[str, object], *, target_name: str) -> str:
    name = target_name.lower()
    if name in {"stock_code", "ts_code"}:
        return "VARCHAR(20)"
    if name in {"name", "industry", "area", "suspend_type", "suspend_timing"}:
        return "VARCHAR(100)"
    if name == "trade_date":
        return "DATE"

    data_type = str(_mapping_get_ci(row, "data_type") or "").strip().lower()
    char_len = _to_int(_mapping_get_ci(row, "character_maximum_length"), 0)
    precision = _to_int(_mapping_get_ci(row, "numeric_precision"), 20)
    scale = _to_int(_mapping_get_ci(row, "numeric_scale"), 4)
    if data_type in {"varchar", "char"}:
        return f"{data_type.upper()}({min(max(char_len, 1), 16383)})"
    if data_type in _TEXT_TYPES:
        return data_type.upper()
    if data_type in {"date", "datetime", "timestamp", "time"}:
        return data_type.upper()
    if data_type in _INTEGER_TYPES:
        return data_type.upper()
    if data_type in {"decimal", "numeric"}:
        precision = min(max(precision, 1), 65)
        scale = min(max(scale, 0), min(30, precision))
        return f"DECIMAL({precision},{scale})"
    if data_type in {"float", "double", "real"}:
        return "DOUBLE"
    return "TEXT"


def _parse_varchar_length(sql_type: str) -> int | None:
    match = re.search(r"\b(?:var)?char\((\d+)\)", str(sql_type).lower())
    return int(match.group(1)) if match else None


def _parse_decimal_type(sql_type: str) -> tuple[int, int] | None:
    match = re.search(r"\bdecimal\((\d+),(\d+)\)", str(sql_type).lower())
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2))


def _integer_rank(sql_type: str) -> int | None:
    lowered = str(sql_type).lower()
    for idx, name in enumerate(_INTEGER_TYPES):
        if re.search(rf"\b{name}\b", lowered):
            return idx
    return None


def merge_sql_types(left: str, right: str) -> str:
    left_l = str(left).lower()
    right_l = str(right).lower()
    if left_l == right_l:
        return str(left).upper()
    if left_l in _TEXT_TYPES or right_l in _TEXT_TYPES:
        return "TEXT"
    left_varchar = _parse_varchar_length(left)
    right_varchar = _parse_varchar_length(right)
    if left_varchar is not None or right_varchar is not None:
        return f"VARCHAR({min(max(left_varchar or 0, right_varchar or 0, 1), 16383)})"
    left_decimal = _parse_decimal_type(left)
    right_decimal = _parse_decimal_type(right)
    left_int_rank = _integer_rank(left)
    right_int_rank = _integer_rank(right)
    if left_decimal or right_decimal:
        precision = max((left_decimal or (20, 4))[0], (right_decimal or (20, 4))[0])
        scale = max((left_decimal or (20, 4))[1], (right_decimal or (20, 4))[1])
        return f"DECIMAL({min(precision, 65)},{min(scale, 30)})"
    if left_int_rank is not None and right_int_rank is not None:
        return _INTEGER_TYPES[max(left_int_rank, right_int_rank)].upper()
    if any(kind in left_l or kind in right_l for kind in ("double", "float", "real")):
        return "DOUBLE"
    if left_l == "date" and right_l == "date":
        return "DATE"
    if left_l in {"date", "datetime", "timestamp"} or right_l in {"date", "datetime", "timestamp"}:
        return "DATETIME"
    return "TEXT"


def _front_sorted_columns(columns: Sequence[str]) -> list[str]:
    column_set = set(columns)
    front = [col for col in _FRONT_COLUMNS if col in column_set]
    rest = sorted((col for col in column_set if col not in front), key=str.casefold)
    return [*front, *rest]


def _quote_columns(columns: Sequence[str]) -> str:
    return ", ".join(_quote_sql_identifier(col, kind="column") for col in columns)


def build_target_columns(
    source_tables: Sequence[SourceTable], *, requested_columns: tuple[str, ...] | None
) -> list[TargetColumn]:
    requested = set(requested_columns or ())
    sql_types: dict[str, str] = {"stock_code": "VARCHAR(20)", "ts_code": "VARCHAR(20)", "trade_date": "DATE"}
    for source in source_tables:
        for col_name, sql_type in _TUSHARE_STOCK_BASIC_COLUMN_TYPES.items():
            if col_name == "ts_code" or not source.metadata or col_name not in source.metadata:
                continue
            if requested_columns is not None and col_name not in requested:
                continue
            existing = sql_types.get(col_name)
            sql_types[col_name] = sql_type if existing is None else merge_sql_types(existing, sql_type)
        for col_name, col in source.columns.items():
            if col_name == "stock_code":
                continue
            if (
                requested_columns is not None
                and col_name not in requested
                and col_name not in {"ts_code", "trade_date"}
            ):
                continue
            existing = sql_types.get(col_name)
            sql_types[col_name] = col.sql_type if existing is None else merge_sql_types(existing, col.sql_type)
        volume_col = source.columns.get("volume") or source.columns.get("vol")
        if volume_col is not None and (requested_columns is None or "volume" in requested):
            existing = sql_types.get("volume")
            sql_types["volume"] = (
                volume_col.sql_type if existing is None else merge_sql_types(existing, volume_col.sql_type)
            )
    return [TargetColumn(name=name, sql_type=sql_types[name]) for name in _front_sorted_columns(tuple(sql_types))]


def _source_column_for_target(source_table: SourceTable, target_col: str) -> SourceColumn | None:
    source_col = source_table.columns.get(target_col)
    if source_col is not None:
        return source_col
    for alias in _CANONICAL_ALIASES.get(target_col, ()):
        source_col = source_table.columns.get(alias)
        if source_col is not None:
            return source_col
    return None


def build_create_table_sql(target_table: str, columns: Sequence[TargetColumn]) -> str:
    target_ident = _quote_sql_identifier(target_table, kind="table")
    column_defs: list[str] = []
    column_names = {col.name for col in columns}
    for col in columns:
        col_ident = _quote_sql_identifier(col.name, kind="column")
        if col.name == "stock_code":
            column_defs.append(f"{col_ident} VARCHAR(20) NOT NULL")
        elif col.name == "trade_date":
            column_defs.append(f"{col_ident} DATE NOT NULL")
        else:
            column_defs.append(f"{col_ident} {col.sql_type}")
    column_defs.append("PRIMARY KEY (`stock_code`, `trade_date`)")
    column_defs.append("KEY `idx_trade_date_stock_code` (`trade_date`, `stock_code`)")
    if "ts_code" in column_names:
        column_defs.append("KEY `idx_ts_code_trade_date` (`ts_code`, `trade_date`)")
    body = ",\n    ".join(column_defs)
    return f"CREATE TABLE IF NOT EXISTS {target_ident} (\n    {body}\n) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"


def build_insert_select_sql(
    *,
    source_table: SourceTable,
    target_table: str,
    target_columns: Sequence[TargetColumn],
    start_date: date | None,
    end_date: date | None,
) -> tuple[str, dict[str, object]]:
    target_ident = _quote_sql_identifier(target_table, kind="table")
    source_ident = _quote_sql_identifier(source_table.table_name, kind="table")
    target_col_names = [col.name for col in target_columns]
    select_exprs: list[str] = []
    metadata = dict(source_table.metadata or {})
    metadata["ts_code"] = metadata.get("ts_code") or source_table.stock_code
    meta_params: dict[str, object] = {}
    for col_name in target_col_names:
        col_ident = _quote_sql_identifier(col_name, kind="column")
        if col_name == "stock_code":
            select_exprs.append(f":stock_code AS {col_ident}")
        elif col_name == "ts_code":
            meta_params["meta_ts_code"] = metadata.get("ts_code") or source_table.stock_code
            select_exprs.append(f":meta_ts_code AS {col_ident}")
        elif col_name in metadata:
            param_name = f"meta_{col_name}"
            meta_params[param_name] = metadata[col_name]
            select_exprs.append(f":{param_name} AS {col_ident}")
        else:
            source_col = _source_column_for_target(source_table, col_name)
            select_exprs.append(
                f"NULL AS {col_ident}"
                if source_col is None
                else f"{_quote_sql_identifier(source_col.source_name, kind='column')} AS {col_ident}"
            )
    update_cols = [name for name in target_col_names if name not in _KEY_COLUMNS]
    update_sql = (
        ", ".join(
            f"{_quote_sql_identifier(name, kind='column')} = VALUES({_quote_sql_identifier(name, kind='column')})"
            for name in update_cols
        )
        or "`stock_code` = `stock_code`"
    )
    clauses = ["`trade_date` IS NOT NULL"]
    params: dict[str, object] = {}
    if start_date is not None:
        clauses.append("`trade_date` >= :start_date")
        params["start_date"] = start_date
    if end_date is not None:
        clauses.append("`trade_date` <= :end_date")
        params["end_date"] = end_date
    params["stock_code"] = source_table.stock_code
    params.update(meta_params)
    select_sql = ",\n       ".join(select_exprs)
    sql = (
        f"INSERT INTO {target_ident} ({_quote_columns(target_col_names)})\n"
        f"SELECT {select_sql}\n"
        f"FROM {source_ident} WHERE {' AND '.join(clauses)}\n"
        f"ON DUPLICATE KEY UPDATE {update_sql}"
    )
    return sql, params


def load_existing_target_columns(engine, *, db_name: str, target_table: str) -> set[str]:
    from sqlalchemy import text

    query = text(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = :db_name AND table_name = :target_table
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(query, {"db_name": db_name, "target_table": target_table}).fetchall()
    return {str(row[0]).lower() for row in rows}


def target_has_expected_primary_key(engine, *, db_name: str, target_table: str) -> bool:
    from sqlalchemy import text

    query = text(
        """
        SELECT column_name
        FROM information_schema.statistics
        WHERE table_schema = :db_name
          AND table_name = :target_table
          AND index_name = 'PRIMARY'
        ORDER BY seq_in_index
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(query, {"db_name": db_name, "target_table": target_table}).fetchall()
    return [str(row[0]).lower() for row in rows] == ["stock_code", "trade_date"]


def ensure_target_table(
    engine, *, db_name: str, target_table: str, columns: Sequence[TargetColumn], replace: bool
) -> None:
    from sqlalchemy import text

    target_ident = _quote_sql_identifier(target_table, kind="table")
    if replace:
        with engine.begin() as conn:
            conn.execute(text(f"DROP TABLE IF EXISTS {target_ident}"))
    with engine.begin() as conn:
        conn.execute(text(build_create_table_sql(target_table, columns)))

    existing = load_existing_target_columns(engine, db_name=db_name, target_table=target_table)
    required = {"stock_code", "trade_date"}
    if not required.issubset(existing):
        missing = sorted(required - existing, key=str.casefold)
        raise DataValidationError(f"目标表 {target_table!r} 缺少主键列 {missing}；请使用 --replace 重建。")
    if not target_has_expected_primary_key(engine, db_name=db_name, target_table=target_table):
        raise DataValidationError(
            f"目标表 {target_table!r} 的主键不是 (stock_code, trade_date)；请使用 --replace 重建。"
        )

    missing_columns = [col for col in columns if col.name not in existing]
    if not missing_columns:
        return
    with engine.begin() as conn:
        for col in missing_columns:
            col_ident = _quote_sql_identifier(col.name, kind="column")
            conn.execute(text(f"ALTER TABLE {target_ident} ADD COLUMN {col_ident} {col.sql_type}"))


__all__ = [
    "SourceColumn",
    "SourceTable",
    "TargetColumn",
    "build_create_table_sql",
    "build_insert_select_sql",
    "build_target_columns",
    "ensure_target_table",
    "load_existing_target_columns",
    "merge_sql_types",
    "normalize_sql_type",
    "target_has_expected_primary_key",
]
