"""
为数据库创建trade_date索引的工具脚本
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Iterable

repo_root = Path(__file__).resolve().parent.parent
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from sqlalchemy import create_engine, text

from config import get_config


def _escape_ident(name: str) -> str:
    return name.replace("`", "``")


def _list_tables(conn) -> list[str]:
    rows = conn.execute(text("SHOW TABLES")).fetchall()
    return [row[0] for row in rows]


def _has_trade_date_column(conn, table: str) -> bool:
    table_q = _escape_ident(table)
    row = conn.execute(text(f"SHOW COLUMNS FROM `{table_q}` LIKE 'trade_date'")).fetchone()
    return row is not None


def _has_trade_date_index(conn, table: str) -> bool:
    table_q = _escape_ident(table)
    rows = conn.execute(text(f"SHOW INDEX FROM `{table_q}`")).fetchall()
    for row in rows:
        m = row._mapping
        col = str(m.get("Column_name", "")).lower()
        try:
            seq = int(m.get("Seq_in_index", 0) or 0)
        except Exception:
            seq = 0
        if col == "trade_date" and seq == 1:
            return True
    return False


def _iter_db_names(cfg, selection: str) -> Iterable[str]:
    if selection == "stock":
        return [cfg.mysql.stock_db]
    if selection == "index":
        return [cfg.mysql.index_db]
    return [cfg.mysql.stock_db, cfg.mysql.index_db]


def _write_sql(out_path: Path, statements: list[str]) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for stmt in statements:
            f.write(stmt)
            if not stmt.endswith(";\n"):
                if stmt.endswith(";"):
                    f.write("\n")
                else:
                    f.write(";\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Create trade_date indexes for MySQL tables.")
    parser.add_argument("--db", choices=["stock", "index", "both"], default="both")
    parser.add_argument("--apply", action="store_true", help="Execute DDL statements.")
    parser.add_argument("--out", help="Write SQL statements to a file.")
    args = parser.parse_args()

    cfg = get_config()

    total_tables = 0
    tables_with_trade_date = 0
    already_indexed = 0
    to_create = 0
    executed_ok = 0
    executed_fail = 0
    statements: list[str] = []

    for db_name in _iter_db_names(cfg, args.db):
        engine = create_engine(
            cfg.mysql.sqlalchemy_url(db_name),
            pool_pre_ping=True,
            pool_size=1,
            max_overflow=0,
        )
        try:
            with engine.connect() as conn:
                tables = _list_tables(conn)
                total_tables += len(tables)
                for table in tables:
                    if not _has_trade_date_column(conn, table):
                        continue
                    tables_with_trade_date += 1
                    if _has_trade_date_index(conn, table):
                        already_indexed += 1
                        continue
                    table_q = _escape_ident(table)
                    stmt = f"CREATE INDEX idx_trade_date ON `{table_q}` (`trade_date`)"
                    statements.append(stmt)
                    to_create += 1
                    if args.apply:
                        try:
                            conn.execute(text(stmt))
                            executed_ok += 1
                        except Exception as exc:
                            executed_fail += 1
                            print(f"[ERROR] {db_name}.{table}: {exc}")
        finally:
            engine.dispose()

    if args.out:
        _write_sql(Path(args.out), statements)

    if (not args.apply) and (not args.out):
        for stmt in statements:
            print(stmt + ";")

    print(
        "[SUMMARY] tables=%s trade_date_tables=%s indexed=%s to_create=%s applied_ok=%s applied_fail=%s"
        % (total_tables, tables_with_trade_date, already_indexed, to_create, executed_ok, executed_fail)
    )

    return 0 if executed_fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
