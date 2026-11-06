"""TuShare catalog and MySQL source readers for Panel builds."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd

from core.exceptions import DataSourceError, DataValidationError
from data.mysql_support import _get_mysql_engine, _quote_sql_identifier
from data.tushare_client import create_tushare_client, redact_tushare_error, resolve_required_tushare_token
from tools._support.panel_build_stats import (
    DEFAULT_OUTPUT,
    REQUIRED_COLUMNS,
    STOCK_CODE_RE,
    STOCK_TABLE_RE,
    TUSHARE_META_COLUMNS,
    TUSHARE_STOCK_BASIC_FIELDS,
    TUSHARE_TRADE_CAL_FIELDS,
)


def split_csv(raw: str | None) -> list[str]:
    return [item.strip() for item in str(raw or "").split(",") if item.strip()]


def resolve_output_path(raw: str, *, cfg) -> Path:
    path = Path(str(raw or DEFAULT_OUTPUT).strip())
    if path.is_absolute():
        return path
    repo_root = getattr(cfg, "repo_root", None) or getattr(getattr(cfg, "paths", None), "repo_root", None)
    return (Path(repo_root) if repo_root is not None else Path.cwd()).joinpath(path).resolve()


def dataset_path(output: Path) -> Path:
    return output if output.suffix.lower() == ".parquet" else output.with_suffix(".parquet")


def manifest_path(output: Path) -> Path:
    return dataset_path(output).with_suffix(".manifest.json")


def normalize_columns(columns: Iterable[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in [*REQUIRED_COLUMNS, *columns]:
        col = str(raw or "").strip()
        if not col:
            continue
        if col.casefold() == "ts_code":
            col = "stock_code"
        key = col.casefold()
        if key in seen:
            continue
        _quote_sql_identifier(col, kind="column")
        seen.add(key)
        out.append(col)
    return out


def parse_include_stock_codes(raw: str | None) -> set[str] | None:
    values = split_csv(raw)
    if not values:
        return None
    out: set[str] = set()
    for value in values:
        token = value.strip().upper()
        code_match = STOCK_CODE_RE.fullmatch(token)
        table_match = STOCK_TABLE_RE.fullmatch(value.strip())
        if code_match is not None:
            out.add(f"{code_match.group('code')}.{code_match.group('market').upper()}")
        elif table_match is not None:
            out.add(f"{table_match.group('code')}.{table_match.group('market').upper()}")
        else:
            raise DataValidationError(f"非法股票代码或表名: {value!r}")
    return out


def table_name_from_stock_code(stock_code: str) -> str:
    match = STOCK_CODE_RE.fullmatch(str(stock_code or "").strip().upper())
    if match is None:
        raise DataValidationError(f"非法股票代码: {stock_code!r}")
    return f"{match.group('code')}_{match.group('market').lower()}"


def get_tushare_client(cfg, *, timeout: float | None = None, token: str | None = None):
    token = token or resolve_required_tushare_token(cfg=cfg)
    try:
        return create_tushare_client(token, timeout=timeout)
    except Exception as exc:
        message = redact_tushare_error(exc, token=token)
        raise DataSourceError(f"TuShare pro_api 初始化失败: token=set err={message}") from None


def fetch_tushare_stock_basic(pro, *, token: str) -> pd.DataFrame:
    try:
        df = pro.stock_basic(exchange="", list_status="L", fields=TUSHARE_STOCK_BASIC_FIELDS)
    except Exception as exc:
        raise DataSourceError(f"TuShare stock_basic 获取失败: {redact_tushare_error(exc, token=token)}") from None
    if df is None or df.empty:
        raise DataSourceError("TuShare stock_basic 返回为空")
    if "ts_code" not in df.columns:
        raise DataValidationError("TuShare stock_basic 缺少 ts_code 列")
    work = df.copy()
    work.columns = work.columns.astype(str)
    work["ts_code"] = work["ts_code"].astype(str).str.strip().str.upper()
    work = work.loc[work["ts_code"].map(lambda value: STOCK_CODE_RE.fullmatch(value) is not None)].copy()
    if work.empty:
        raise DataValidationError("TuShare stock_basic 没有正常上市的 A 股")
    work = (
        work.drop_duplicates(subset=["ts_code"], keep="last")
        .sort_values("ts_code", key=lambda series: series.str.casefold(), kind="mergesort")
        .reset_index(drop=True)
    )
    return work.loc[:, [column for column in TUSHARE_STOCK_BASIC_FIELDS.split(",") if column in work.columns]].copy()


def select_tushare_stock_rows(
    stock_basic: pd.DataFrame, *, include: set[str] | None, stock_limit: int
) -> list[dict[str, object]]:
    work = stock_basic if include is None else stock_basic.loc[stock_basic["ts_code"].isin(include)].copy()
    if work.empty:
        raise DataValidationError("TuShare stock_basic 没有匹配的正常上市股票")
    return work.head(stock_limit).to_dict(orient="records") if stock_limit > 0 else work.to_dict(orient="records")


def load_tushare_stock_basic(pro, *, include: set[str] | None, stock_limit: int, token: str) -> list[dict[str, object]]:
    return select_tushare_stock_rows(
        fetch_tushare_stock_basic(pro, token=token), include=include, stock_limit=stock_limit
    )


def load_tushare_trade_calendar(pro, *, exchange: str, start_date: str, end_date: str, token: str) -> pd.DataFrame:
    try:
        frame = pro.trade_cal(
            exchange=exchange, start_date=start_date, end_date=end_date, is_open="1", fields=TUSHARE_TRADE_CAL_FIELDS
        )
    except Exception as exc:
        raise DataSourceError(f"TuShare trade_cal 获取失败: {redact_tushare_error(exc, token=token)}") from None
    if frame is None or frame.empty:
        raise DataSourceError(f"TuShare trade_cal 返回为空: start_date={start_date} end_date={end_date}")
    work = frame.copy()
    work.columns = work.columns.astype(str)
    if "cal_date" not in work.columns:
        raise DataValidationError("TuShare trade_cal 缺少 cal_date 列")
    raw_dates = work["cal_date"].astype(str).str.strip()
    parsed_dates = pd.to_datetime(raw_dates, format="%Y%m%d", errors="coerce")
    if bool(parsed_dates.isna().any()):
        raise DataValidationError(
            f"TuShare trade_cal 包含非法 cal_date: {raw_dates.loc[parsed_dates.isna()].head(5).tolist()}"
        )
    work["cal_date"] = parsed_dates.dt.strftime("%Y%m%d")
    if "is_open" not in work.columns:
        work["is_open"] = "1"
    work = work.loc[work["is_open"].astype(str).str.strip().eq("1")].drop_duplicates("cal_date")
    if work.empty:
        raise DataSourceError("TuShare trade_cal 没有开放交易日")
    work = work.sort_values("cal_date", kind="mergesort").reset_index(drop=True)
    return work.loc[:, [column for column in TUSHARE_TRADE_CAL_FIELDS.split(",") if column in work.columns]].copy()


def table_columns(engine, *, db_name: str, table_name: str) -> set[str]:
    from sqlalchemy import text

    query = text(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = :db_name AND table_name = :table_name"
    )
    with engine.connect() as conn:
        rows = conn.execute(query, {"db_name": db_name, "table_name": table_name}).fetchall()
    return {str(row[0]).lower() for row in rows}


def build_stock_table_query(
    *, table_name: str, stock_meta: dict[str, object], columns: list[str], table_columns: set[str]
) -> tuple[str, dict[str, object]]:
    params: dict[str, object] = {}
    stock_code = str(stock_meta.get("ts_code") or "").strip().upper()
    select_exprs: list[str] = []
    for col in columns:
        ident = _quote_sql_identifier(col, kind="column")
        if col == "stock_code":
            params["stock_code"] = stock_code
            select_exprs.append(f":stock_code AS {ident}")
        elif col in TUSHARE_META_COLUMNS:
            params[f"meta_{col}"] = stock_meta.get(col)
            select_exprs.append(f":meta_{col} AS {ident}")
        elif col == "volume" and "volume" not in table_columns and "vol" in table_columns:
            select_exprs.append(f"`vol` AS {ident}")
        elif col in table_columns:
            select_exprs.append(f"{_quote_sql_identifier(col, kind='column')} AS {ident}")
        else:
            select_exprs.append(f"NULL AS {ident}")
    return (
        f"SELECT {', '.join(select_exprs)} FROM {_quote_sql_identifier(table_name, kind='table')} "
        "WHERE `trade_date` IS NOT NULL ORDER BY `trade_date`",
        params,
    )


def read_stock_table(*, engine, db_name: str, stock_meta: dict[str, object], columns: list[str]) -> pd.DataFrame:
    stock_code = str(stock_meta.get("ts_code") or "").strip().upper()
    table_name = table_name_from_stock_code(stock_code)
    available = table_columns(engine, db_name=db_name, table_name=table_name)
    if (
        not available
        or "trade_date" not in available
        or any(col in columns and col not in available for col in ("open", "high", "low", "close"))
    ):
        return pd.DataFrame(columns=columns)
    from sqlalchemy import text

    query, params = build_stock_table_query(
        table_name=table_name, stock_meta=stock_meta, columns=columns, table_columns=available
    )
    return pd.read_sql(text(query), con=engine, params=params)


def get_panel_mysql_engine(db_name: str, *, cfg, workers: int):
    if workers <= 1:
        return _get_mysql_engine(db_name, cfg=cfg)
    try:
        from sqlalchemy import create_engine, text
        from sqlalchemy.exc import SQLAlchemyError
    except Exception as exc:
        raise DataSourceError(f"SQLAlchemy 未安装，无法连接 MySQL: {exc}") from exc
    try:
        engine = create_engine(
            cfg.mysql.sqlalchemy_url(db_name), pool_pre_ping=True, pool_size=max(1, int(workers)), max_overflow=0
        )
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return engine
    except SQLAlchemyError as exc:
        raise DataSourceError(f"创建 MySQL panel 连接池失败: db={db_name!r} workers={workers} err={exc}") from exc


__all__ = [
    "build_stock_table_query",
    "dataset_path",
    "fetch_tushare_stock_basic",
    "get_panel_mysql_engine",
    "get_tushare_client",
    "load_tushare_stock_basic",
    "load_tushare_trade_calendar",
    "manifest_path",
    "normalize_columns",
    "parse_include_stock_codes",
    "read_stock_table",
    "resolve_output_path",
    "select_tushare_stock_rows",
    "split_csv",
    "table_columns",
    "table_name_from_stock_code",
]
