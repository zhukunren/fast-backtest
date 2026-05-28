"""Check composite indexes required by the all-stock summary table fast path."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from typing import Iterable, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from config import get_config  # noqa: E402
from core.exceptions import DataSourceError, DataValidationError  # noqa: E402
from data.mysql_support import _get_mysql_engine, _quote_sql_identifier  # noqa: E402


DEFAULT_TABLE = "stock_daily_all"


@dataclass(frozen=True)
class IndexRequirement:
    name: str
    columns: tuple[str, ...]
    ddl_name: str


REQUIRED_INDEXES: tuple[IndexRequirement, ...] = (
    IndexRequirement(
        name="stock_code_trade_date",
        columns=("stock_code", "trade_date"),
        ddl_name="idx_stock_code_trade_date",
    ),
    IndexRequirement(
        name="trade_date_stock_code",
        columns=("trade_date", "stock_code"),
        ddl_name="idx_trade_date_stock_code",
    ),
)


def _index_columns_from_rows(rows: Iterable[Mapping[str, object]]) -> dict[str, tuple[str, ...]]:
    grouped: dict[str, list[tuple[int, str]]] = {}
    for row in rows:
        index_name = str(row.get("INDEX_NAME") or row.get("index_name") or row.get("Key_name") or "").strip()
        column_name = str(row.get("COLUMN_NAME") or row.get("column_name") or row.get("Column_name") or "").strip()
        if not index_name or not column_name:
            continue
        try:
            seq = int(row.get("SEQ_IN_INDEX") or row.get("seq_in_index") or row.get("Seq_in_index") or 0)
        except Exception:
            seq = 0
        grouped.setdefault(index_name, []).append((seq, column_name))
    return {
        name: tuple(col for _, col in sorted(cols, key=lambda item: item[0]))
        for name, cols in sorted(grouped.items(), key=lambda item: item[0].casefold())
    }


def _find_covering_index(
    indexes: Mapping[str, Sequence[str]],
    required_columns: Sequence[str],
) -> str | None:
    required = tuple(str(col).lower() for col in required_columns)
    for index_name, columns in sorted(indexes.items(), key=lambda item: item[0].casefold()):
        prefix = tuple(str(col).lower() for col in columns[: len(required)])
        if prefix == required:
            return index_name
    return None


def _build_add_index_statement(table_name: str, requirement: IndexRequirement) -> str:
    table_ident = _quote_sql_identifier(table_name, kind="table")
    index_ident = _quote_sql_identifier(requirement.ddl_name, kind="index")
    column_sql = ", ".join(_quote_sql_identifier(col, kind="column") for col in requirement.columns)
    return f"ALTER TABLE {table_ident} ADD INDEX {index_ident} ({column_sql})"


def evaluate_summary_table_indexes(
    indexes: Mapping[str, Sequence[str]],
    *,
    table_name: str,
) -> dict[str, object]:
    checks: list[dict[str, object]] = []
    missing: list[dict[str, object]] = []
    for requirement in REQUIRED_INDEXES:
        covering = _find_covering_index(indexes, requirement.columns)
        check = {
            "requirement": requirement.name,
            "columns": list(requirement.columns),
            "ok": covering is not None,
            "covering_index": covering,
        }
        checks.append(check)
        if covering is None:
            missing.append(
                {
                    "requirement": requirement.name,
                    "columns": list(requirement.columns),
                    "ddl": _build_add_index_statement(table_name, requirement),
                }
            )
    return {
        "ok": not missing,
        "table": table_name,
        "indexes": {name: list(cols) for name, cols in sorted(indexes.items(), key=lambda item: item[0].casefold())},
        "checks": checks,
        "missing": missing,
    }


def _fetch_indexes(engine, *, db_name: str, table_name: str) -> dict[str, tuple[str, ...]]:
    from sqlalchemy import text

    query = text(
        """
        SELECT INDEX_NAME, SEQ_IN_INDEX, COLUMN_NAME
        FROM information_schema.statistics
        WHERE table_schema = :db_name
          AND table_name = :table_name
        ORDER BY INDEX_NAME, SEQ_IN_INDEX
        """
    )
    with engine.connect() as conn:
        rows = [dict(row._mapping) for row in conn.execute(query, {"db_name": db_name, "table_name": table_name})]
    return _index_columns_from_rows(rows)


def _apply_missing_indexes(engine, missing: Sequence[Mapping[str, object]]) -> list[dict[str, object]]:
    from sqlalchemy import text

    results: list[dict[str, object]] = []
    with engine.begin() as conn:
        for item in missing:
            ddl = str(item.get("ddl") or "").strip()
            if not ddl:
                continue
            try:
                conn.execute(text(ddl))
                results.append({"ddl": ddl, "ok": True, "error": ""})
            except Exception as exc:
                results.append({"ddl": ddl, "ok": False, "error": str(exc)})
    return results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="检查 stock_daily_all 是否具备 panel 快路径需要的复合索引。",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "示例:\n"
            "  python tools/check_summary_table_indexes.py --table stock_daily_all\n"
            "  python tools/check_summary_table_indexes.py --table stock_daily_all --apply\n"
        ),
    )
    parser.add_argument("--table", default=DEFAULT_TABLE, help="summary table 名称，默认 stock_daily_all。")
    parser.add_argument("--apply", action="store_true", help="创建缺失索引；默认只检查。")
    parser.add_argument("--json-out", default="", help="可选：写出 JSON 检查结果。")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    table_name = str(args.table or "").strip() or DEFAULT_TABLE
    _quote_sql_identifier(table_name, kind="table")

    cfg = get_config(reload=True)
    db_name = str(getattr(cfg.mysql, "stock_db", "") or "").strip()
    if not db_name:
        raise DataSourceError("mysql.stock_db 为空，无法检查 summary table 索引")

    engine = _get_mysql_engine(db_name, cfg=cfg)
    indexes = _fetch_indexes(engine, db_name=db_name, table_name=table_name)
    if not indexes:
        raise DataValidationError(f"未找到表或索引信息: {db_name}.{table_name}")
    payload = evaluate_summary_table_indexes(indexes, table_name=table_name)
    payload["database"] = db_name

    if args.apply and payload["missing"]:
        payload["apply_results"] = _apply_missing_indexes(engine, payload["missing"])
        indexes = _fetch_indexes(engine, db_name=db_name, table_name=table_name)
        payload["after_apply"] = evaluate_summary_table_indexes(indexes, table_name=table_name)

    output = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.json_out:
        out_path = Path(args.json_out)
        if not out_path.is_absolute():
            out_path = ROOT / out_path
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output, encoding="utf-8")
        print(f"[OK] summary table index report written: {out_path}")
    else:
        print(output)

    final_ok = bool(payload.get("after_apply", payload).get("ok"))
    return 0 if final_ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
