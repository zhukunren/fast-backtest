"""
Market data readers (daily bars, THS index data, members).
"""
from __future__ import annotations

from typing import Iterable, Optional

import pandas as pd
from config import get_config

from core.exceptions import DataSourceError, DataValidationError, PriceDataError
from .local_source import _coerce_trade_date_series, _get_local_data_dir, _read_local_daily
from .mysql_support import TableNotFoundError, _get_mysql_engine, _quote_sql_identifier
from .trade_calendar import _parse_date_yyyymmdd_or_iso


def _normalize_ths_index_code_column(df: pd.DataFrame) -> pd.DataFrame:
    if "ths_index_code" in df.columns:
        return df
    if "ts_code" in df.columns:
        return df.rename(columns={"ts_code": "ths_index_code"})
    if "stock_code" in df.columns:
        return df.rename(columns={"stock_code": "ths_index_code"})
    return df


def _select_ths_index_columns(df: pd.DataFrame, columns: Optional[list[str]]) -> pd.DataFrame:
    if columns is None:
        return df

    raw_cols: list[str] = []
    for c in columns:
        if c is None:
            continue
        cs = str(c).strip()
        if not cs:
            continue
        cl = cs.lower()
        if cl in {"index_code", "ths_index_code", "ts_code", "stock_code"}:
            cs = "ths_index_code"
        raw_cols.append(cs)

    if not any(str(c).lower() == "trade_date" for c in raw_cols):
        raw_cols.insert(0, "trade_date")

    seen = set()
    wanted: list[str] = []
    for c in raw_cols:
        cl = str(c).lower()
        if cl in seen:
            continue
        seen.add(cl)
        wanted.append(c)

    missing = [c for c in wanted if c not in df.columns]
    if missing:
        raise DataValidationError(f"行情缺少列: {missing}")

    return df.loc[:, wanted].copy()


def read_daily_from_mysql(
    symbol_code: str,
    symbol_type: str = "stock",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Optional[list[str]] = None,
    *,
    cfg=None,
) -> pd.DataFrame:
    """
    Read daily bars from MySQL/local source for stock/index symbol.
    """
    local_dir = _get_local_data_dir()
    if local_dir is not None:
        return _read_local_daily(
            local_dir,
            symbol_code,
            start_date=start_date,
            end_date=end_date,
            columns=columns,
        )

    table_name = symbol_code.replace(".", "_")
    table_ident = _quote_sql_identifier(table_name, kind="table")
    cfg = cfg or get_config()
    db_name = cfg.mysql.stock_db if symbol_type == "stock" else cfg.mysql.index_db

    engine = _get_mysql_engine(db_name, cfg=cfg)
    if engine is None:
        raise DataSourceError(f"MySQL engine 为空: db={db_name!r} symbol_code={symbol_code!r}")

    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)

    cols_sql = "*"
    wanted_cols: list[str] | None = None
    if columns is not None:
        raw_cols: list[str] = []
        for c in columns:
            if c is None:
                continue
            cs = str(c).strip()
            if cs == "":
                continue
            if cs.lower() == "stock_code":
                cs = "ts_code"
            raw_cols.append(cs)

        if not any(str(c).lower() == "trade_date" for c in raw_cols):
            raw_cols.insert(0, "trade_date")

        seen = set()
        wanted_cols = []
        for c in raw_cols:
            cl = str(c).lower()
            if cl in seen:
                continue
            seen.add(cl)
            wanted_cols.append(c)

        cols_sql = ", ".join([_quote_sql_identifier(c, kind="column") for c in wanted_cols])

    query = f"SELECT {cols_sql} FROM {table_ident}"
    where: list[str] = []
    params: dict[str, str] = {}
    if start_ts is not None:
        where.append("`trade_date` >= :start_date")
        params["start_date"] = start_ts.strftime("%Y%m%d")
    if end_ts is not None:
        end_excl = (end_ts + pd.Timedelta(days=1)).strftime("%Y%m%d")
        where.append("`trade_date` < :end_excl")
        params["end_excl"] = end_excl
    if where:
        query += " WHERE " + " AND ".join(where)

    try:
        from sqlalchemy import text
        from sqlalchemy.exc import SQLAlchemyError

        df = pd.read_sql(text(query), con=engine, params=params or None)
    except SQLAlchemyError as exc:
        err_msg = str(exc.__dict__.get("orig")) or str(exc)
        if "doesn't exist" in err_msg or "Unknown table" in err_msg:
            raise FileNotFoundError(
                f"MySQL 表不存在: db={db_name!r} table={table_name!r} symbol_code={symbol_code!r}"
            ) from exc
        if wanted_cols is not None and ("Unknown column" in err_msg or "unknown column" in err_msg):
            raise DataValidationError(
                f"MySQL 查询列不存在: db={db_name!r} table={table_name!r} wanted_cols={wanted_cols}"
            ) from exc
        raise DataSourceError(
            f"MySQL 查询失败: db={db_name!r} table={table_name!r} symbol_code={symbol_code!r} err={err_msg}"
        ) from exc

    if df.empty:
        raise PriceDataError(
            f"MySQL 查询结果为空: db={db_name!r} table={table_name!r} symbol_code={symbol_code!r} "
            f"start_date={start_date!r} end_date={end_date!r}"
        )

    trade_date = _coerce_trade_date_series(df["trade_date"])
    df["trade_date"] = trade_date
    if trade_date.isna().any():
        bad = df.loc[trade_date.isna()].head(5).to_dict(orient="records")
        raise DataValidationError(f"MySQL 返回的 trade_date 存在 NaT: 示例={bad}")

    if not trade_date.is_monotonic_increasing:
        df.sort_values(by="trade_date", kind="mergesort", inplace=True)
        df.reset_index(drop=True, inplace=True)
    elif not isinstance(df.index, pd.RangeIndex):
        df.reset_index(drop=True, inplace=True)

    if "ts_code" in df.columns:
        df.rename(columns={"ts_code": "stock_code"}, inplace=True)
    if "vol" in df.columns and "volume" not in df.columns:
        df["volume"] = df["vol"]
    return df


def read_thsindex_daily_from_mysql(
    ths_index_code: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Optional[list[str]] = None,
    *,
    cfg=None,
) -> pd.DataFrame:
    """
    Read THS index daily bars from MySQL/local source.

    Local CSV fallback stays tolerant of historical column names: `ts_code` and
    `stock_code` are normalized to `ths_index_code`, and `vol` can be promoted
    to `volume` when the caller explicitly requests volume data.
    """
    local_dir = _get_local_data_dir()
    if local_dir is not None:
        df = _read_local_daily(
            local_dir,
            ths_index_code,
            start_date=start_date,
            end_date=end_date,
            columns=None,
        )
        df = _normalize_ths_index_code_column(df)
        return _select_ths_index_columns(df, columns)

    table_name = ths_index_code
    alt_table_name = None
    if "." in ths_index_code:
        alt_table_name = ths_index_code.replace(".", "_")
    cfg = cfg or get_config()
    db_name = cfg.mysql.ths_index_db

    engine = _get_mysql_engine(db_name, cfg=cfg)
    if engine is None:
        raise DataSourceError(f"MySQL engine 为空: db={db_name!r} ths_index_code={ths_index_code!r}")

    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)

    def _dedupe_cols(raw_cols: list[str]) -> tuple[list[str], str]:
        seen = set()
        wanted_cols: list[str] = []
        for c in raw_cols:
            cl = str(c).lower()
            if cl in seen:
                continue
            seen.add(cl)
            wanted_cols.append(c)
        cols_sql = ", ".join([_quote_sql_identifier(c, kind="column") for c in wanted_cols])
        return wanted_cols, cols_sql

    col_candidates: list[list[str] | None] = []
    if columns is None:
        col_candidates = [None]
    else:
        raw_cols: list[str] = []
        for c in columns:
            if c is None:
                continue
            cs = str(c).strip()
            if cs == "":
                continue
            if cs.lower() in {"index_code", "ths_index_code", "stock_code", "ts_code"}:
                cs = "ts_code"
            raw_cols.append(cs)

        if not any(str(c).lower() == "trade_date" for c in raw_cols):
            raw_cols.insert(0, "trade_date")

        candidates: list[list[str]] = [raw_cols]
        has_volume = any(str(c).lower() == "volume" for c in raw_cols)
        has_vol = any(str(c).lower() == "vol" for c in raw_cols)
        if has_volume and not has_vol:
            raw_cols_alt = ["vol" if str(c).lower() == "volume" else c for c in raw_cols]
            candidates.append(raw_cols_alt)
        if has_volume:
            raw_cols_no_volume = [c for c in raw_cols if str(c).lower() != "volume"]
            candidates.append(raw_cols_no_volume)
        if has_vol:
            raw_cols_no_vol = [c for c in raw_cols if str(c).lower() != "vol"]
            candidates.append(raw_cols_no_vol)

        seen_candidates: set[tuple[str, ...]] = set()
        for cols in candidates:
            key = tuple(str(c).lower() for c in cols)
            if key in seen_candidates:
                continue
            seen_candidates.add(key)
            col_candidates.append(cols)

    where: list[str] = []
    params: dict[str, str] = {}
    if start_ts is not None:
        where.append("`trade_date` >= :start_date")
        params["start_date"] = start_ts.strftime("%Y%m%d")
    if end_ts is not None:
        end_excl = (end_ts + pd.Timedelta(days=1)).strftime("%Y%m%d")
        where.append("`trade_date` < :end_excl")
        params["end_excl"] = end_excl

    def _build_query(tname: str, cols_sql: str) -> str:
        table_ident = _quote_sql_identifier(tname, kind="table", allow_dot=True)
        q = f"SELECT {cols_sql} FROM {table_ident}"
        if where:
            q += " WHERE " + " AND ".join(where)
        return q

    def _read_table(tname: str, cols_sql: str, wanted_cols: list[str] | None) -> pd.DataFrame:
        query = _build_query(tname, cols_sql)
        try:
            from sqlalchemy import text
            from sqlalchemy.exc import SQLAlchemyError

            return pd.read_sql(text(query), con=engine, params=params or None)
        except SQLAlchemyError as exc:
            err_msg = str(exc.__dict__.get("orig")) or str(exc)
            if "doesn't exist" in err_msg or "Unknown table" in err_msg:
                raise FileNotFoundError(
                    f"MySQL 表不存在: db={db_name!r} table={tname!r} ths_index_code={ths_index_code!r}"
                ) from exc
            if wanted_cols is not None and ("Unknown column" in err_msg or "unknown column" in err_msg):
                raise DataValidationError(
                    f"MySQL 查询列不存在: db={db_name!r} table={tname!r} wanted_cols={wanted_cols}"
                ) from exc
            raise DataSourceError(
                f"MySQL 查询失败: db={db_name!r} table={tname!r} ths_index_code={ths_index_code!r} err={err_msg}"
            ) from exc

    table_candidates = [table_name]
    if alt_table_name and alt_table_name != table_name:
        table_candidates.append(alt_table_name)

    df = None
    used_table_name: str | None = None
    used_columns: list[str] | None = None
    last_key_error: KeyError | None = None
    last_col_error: DataValidationError | None = None
    last_table_not_found: FileNotFoundError | None = None
    for tname in table_candidates:
        for raw_cols in col_candidates:
            if raw_cols is None:
                wanted_cols = None
                cols_sql = "*"
            else:
                wanted_cols, cols_sql = _dedupe_cols(raw_cols)
            try:
                df = _read_table(tname, cols_sql, wanted_cols)
                used_table_name = tname
                used_columns = raw_cols
                break
            except KeyError as exc:
                last_key_error = exc
                continue
            except DataValidationError as exc:
                msg = str(exc)
                if ("查询列不存在" not in msg) and ("缺少列" not in msg):
                    raise
                last_col_error = exc
                continue
            except FileNotFoundError as exc:
                last_table_not_found = exc
                break
        if df is not None:
            break

    if df is None:
        if last_key_error is not None:
            raise last_key_error
        if last_col_error is not None:
            raise last_col_error
        if last_table_not_found is not None:
            if alt_table_name and alt_table_name != table_name:
                raise FileNotFoundError(
                    f"MySQL 表不存在: db={db_name!r} table={table_name!r} or {alt_table_name!r} "
                    f"ths_index_code={ths_index_code!r}"
                ) from last_table_not_found
            raise last_table_not_found
        raise DataSourceError(f"MySQL 查询失败: db={db_name!r} ths_index_code={ths_index_code!r} 未知原因")

    if df.empty:
        raise PriceDataError(
            f"MySQL 查询结果为空: db={db_name!r} table={used_table_name!r} ths_index_code={ths_index_code!r} "
            f"start_date={start_date!r} end_date={end_date!r}"
        )

    trade_date = _coerce_trade_date_series(df["trade_date"])
    df["trade_date"] = trade_date
    if trade_date.isna().any():
        bad = df.loc[trade_date.isna()].head(5).to_dict(orient="records")
        raise DataValidationError(f"MySQL 返回的 trade_date 存在 NaT: 示例={bad}")

    if not trade_date.is_monotonic_increasing:
        df.sort_values(by="trade_date", kind="mergesort", inplace=True)
        df.reset_index(drop=True, inplace=True)
    elif not isinstance(df.index, pd.RangeIndex):
        df.reset_index(drop=True, inplace=True)

    df = _normalize_ths_index_code_column(df)
    if "vol" in df.columns and "volume" not in df.columns:
        df["volume"] = df["vol"]
    return _select_ths_index_columns(df, used_columns)


def read_thsindex_member_from_mysql(ths_index_code: str, *, cfg=None) -> pd.DataFrame:
    table_name = ths_index_code.lower().replace(".", "_")
    table_ident = _quote_sql_identifier(table_name, kind="table")

    cfg = cfg or get_config()
    db_name = cfg.mysql.ths_index_member_db
    engine = _get_mysql_engine(db_name, cfg=cfg)
    if engine is None:
        raise DataSourceError(
            f"MySQL engine 为空: db={db_name!r} ths_index_code={ths_index_code!r}"
        )

    with engine.connect() as conn:
        from sqlalchemy import text

        exists = conn.execute(
            text(
                """
                SELECT 1
                FROM information_schema.tables
                WHERE table_schema = :db
                  AND table_name = :tbl
            """
            ),
            {"db": db_name, "tbl": table_name},
        ).fetchone()
        if not exists:
            raise TableNotFoundError(
                f"表不存在: {db_name}.{table_name} (由 {ths_index_code} 映射)"
            )

    query = f"SELECT * FROM {table_ident}"
    return pd.read_sql(query, con=engine)


def read_ohlcv_from_mysql(
    symbol_code: str,
    symbol_type: str = "stock",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    *,
    cfg=None,
) -> pd.DataFrame:
    """
    Read minimum OHLCV columns required by strategies.

    The reader first prefers `stock_name` plus a canonical `volume` column, but
    it will gracefully fall back across `volume`/`vol` and optional
    `stock_name` availability so older schemas do not break the main strategy
    path.
    """
    base_cols = ["trade_date", "stock_code", "open", "high", "low", "close"]

    local_dir = _get_local_data_dir()
    if local_dir is not None:
        df = _read_local_daily(
            local_dir,
            symbol_code,
            start_date=start_date,
            end_date=end_date,
            columns=None,
        )
        if "volume" not in df.columns and "vol" in df.columns:
            df["volume"] = df["vol"]
        keep_cols = [c for c in base_cols if c in df.columns]
        if "stock_name" in df.columns:
            keep_cols.append("stock_name")
        if "volume" in df.columns:
            keep_cols.append("volume")
        if "vol" in df.columns and "vol" not in keep_cols:
            keep_cols.append("vol")
        return df.loc[:, keep_cols]

    # 优先读取 stock_name，缺失时自动回退，不影响主流程。
    name_candidates = ["stock_name", None]
    vol_candidates = ("volume", "vol")
    last_key_error = None
    last_col_error: DataValidationError | None = None
    for name_col in name_candidates:
        for vol_col in vol_candidates:
            req_cols = list(base_cols)
            if name_col:
                req_cols.append(name_col)
            req_cols.append(vol_col)
            try:
                df = read_daily_from_mysql(
                    symbol_code,
                    symbol_type=symbol_type,
                    start_date=start_date,
                    end_date=end_date,
                    columns=req_cols,
                    cfg=cfg,
                )
                if "volume" not in df.columns and "vol" in df.columns:
                    df["volume"] = df["vol"]
                keep_cols = [c for c in base_cols if c in df.columns]
                if "stock_name" in df.columns:
                    keep_cols.append("stock_name")
                if "volume" in df.columns:
                    keep_cols.append("volume")
                if "vol" in df.columns and "vol" not in keep_cols:
                    keep_cols.append("vol")
                return df.loc[:, keep_cols]
            except KeyError as exc:
                last_key_error = exc
                continue
            except DataValidationError as exc:
                msg = str(exc)
                if ("查询列不存在" not in msg) and ("缺少列" not in msg):
                    raise
                last_col_error = exc
                continue

    if last_key_error is not None:
        raise last_key_error
    if last_col_error is not None:
        raise last_col_error
    raise PriceDataError(f"读取行情失败: symbol_code={symbol_code!r}")


def preload_ohlcv_frames(
    symbol_codes: Iterable[str],
    symbol_type: str = "stock",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    *,
    cfg=None,
    allow_missing: bool = True,
    progress_desc: str | None = None,
    show_progress: bool = False,
) -> dict[str, pd.DataFrame]:
    """
    Preload OHLCV frames once for a batch session.

    Missing symbols are skipped by default so bulk backtests retain the
    historical per-stock skip behavior.
    """
    cache: dict[str, pd.DataFrame] = {}
    iterator = symbol_codes
    if show_progress:
        from tqdm import tqdm

        iterator = tqdm(
            symbol_codes,
            desc=progress_desc or "Preload",
            unit="stock",
            dynamic_ncols=True,
        )
    for raw_code in iterator:
        code = str(raw_code or "").strip()
        if not code or code in cache:
            continue
        try:
            cache[code] = read_ohlcv_from_mysql(
                code,
                symbol_type=symbol_type,
                start_date=start_date,
                end_date=end_date,
                cfg=cfg,
            )
        except (FileNotFoundError, PriceDataError):
            if not allow_missing:
                raise
    return cache


__all__ = [
    "TableNotFoundError",
    "preload_ohlcv_frames",
    "read_daily_from_mysql",
    "read_ohlcv_from_mysql",
    "read_thsindex_daily_from_mysql",
    "read_thsindex_member_from_mysql",
]
