"""Target-table existence and schema checks for summary-table builds."""

from __future__ import annotations

from collections.abc import Sequence

from core.exceptions import DataValidationError
from data.mysql_support import _quote_sql_identifier

from .summary_table_schema import TargetColumn, build_create_table_sql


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


__all__ = ["ensure_target_table", "load_existing_target_columns", "target_has_expected_primary_key"]
