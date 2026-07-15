"""Market data readers (daily bars, THS index data, members)."""
from __future__ import annotations

import logging
from typing import Callable, Iterable, Optional

import pandas as pd

from core.exceptions import ConfigurationError, DataSourceError, DataValidationError, PriceDataError
from core.caching.price_l2 import (
    PriceParquetL2Cache,
    default_price_l2_cache_dir,
    price_l2_cache_enabled_from_env,
    price_l2_cache_write_enabled_from_env,
)
from .local_source import _get_local_data_dir, _read_local_daily
from .local_source import _resolve_local_price_path
from . import market_data_frames as _market_data_frames
from .market_data_frames import (
    _build_mysql_coverage_query_context,
    _build_mysql_select_query,
    _build_ths_index_mysql_column_candidates,
    _build_trade_date_query_window,
    _dedupe_requested_columns,
    _finalize_daily_frame,
    _finalize_ohlcv_frame,
    _finalize_ths_index_daily_frame,
    _mysql_daily_db_name,
    _normalize_daily_requested_columns,
    _normalize_mysql_trade_date_frame,
    _normalize_symbol_table_name,
    _resolve_ohlcv_base_columns,
    _ths_index_daily_table_candidates,
    _thsindex_member_table_name,
)
from .market_data_l2 import (
    _build_mysql_l2_cache_bundle,
    _try_read_local_ohlcv_from_l2,
    _try_read_mysql_ohlcv_from_l2,
    _write_local_ohlcv_to_l2,
    _write_mysql_ohlcv_to_l2,
)
from .mysql_support import (
    TableNotFoundError,
    _format_sa_error,
    _get_mysql_engine,
    _quote_sql_identifier,
)
from .preload_support import build_preload_ohlcv_iterator as _build_preload_ohlcv_iterator


logger = logging.getLogger(__name__)
ConfigLoader = Callable[[], object]


def __getattr__(name: str):
    if name.startswith("_") and hasattr(_market_data_frames, name):
        return getattr(_market_data_frames, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

def _resolve_cfg(*, cfg, config_loader: ConfigLoader | None = None):
    if cfg is not None:
        return cfg
    if config_loader is not None:
        return config_loader()
    raise ConfigurationError("data.market_data 需要显式传入 cfg。")


def _try_read_local_market_daily(
    symbol_code: str,
    *,
    start_date: Optional[str],
    end_date: Optional[str],
    columns: Optional[list[str]],
) -> pd.DataFrame | None:
    local_dir = _get_local_data_dir()
    if local_dir is None:
        return None
    return _read_local_daily(
        local_dir,
        symbol_code,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
    )


def _build_local_l2_cache_bundle(
    cfg,
    *,
    config_loader: ConfigLoader | None = None,
) -> tuple[PriceParquetL2Cache | None, bool, bool]:
    use_l2 = price_l2_cache_enabled_from_env()
    write_l2 = price_l2_cache_write_enabled_from_env(default=use_l2)
    if not use_l2 and not write_l2:
        return None, False, False
    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    return PriceParquetL2Cache(default_price_l2_cache_dir(cfg)), use_l2, write_l2


def _try_read_local_thsindex_daily(
    ths_index_code: str,
    *,
    start_date: Optional[str],
    end_date: Optional[str],
    columns: Optional[list[str]],
) -> pd.DataFrame | None:
    local_df = _try_read_local_market_daily(
        ths_index_code,
        start_date=start_date,
        end_date=end_date,
        columns=None,
    )
    if local_df is None:
        return None
    return _finalize_ths_index_daily_frame(local_df, columns)


def _try_read_local_ohlcv_frame(
    symbol_code: str,
    *,
    start_date: Optional[str],
    end_date: Optional[str],
    base_cols: list[str],
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame | None:
    local_dir = _get_local_data_dir()
    if local_dir is None:
        return None
    source_path = _resolve_local_price_path(local_dir, symbol_code)
    l2_cache, use_l2, write_l2 = _build_local_l2_cache_bundle(cfg, config_loader=config_loader)
    if use_l2:
        l2_df = _try_read_local_ohlcv_from_l2(
            symbol_code,
            l2_cache=l2_cache,
            source_path=source_path,
            start_date=start_date,
            end_date=end_date,
            base_cols=base_cols,
        )
        if l2_df is not None:
            return l2_df

    local_df = _read_local_daily(
        local_dir,
        symbol_code,
        start_date=start_date,
        end_date=end_date,
        columns=None,
    )
    if local_df is None:
        return None
    if write_l2:
        _write_local_ohlcv_to_l2(
            symbol_code,
            local_dir=local_dir,
            l2_cache=l2_cache,
            source_path=source_path,
        )
    return _finalize_ohlcv_frame(local_df, base_cols)


def _resolve_mysql_select_columns(
    columns: Optional[list[str]],
) -> tuple[list[str] | None, str]:
    if columns is None:
        return None, "*"
    wanted_cols = _dedupe_requested_columns(columns)
    return wanted_cols, _quoted_column_list_sql(wanted_cols)


def _build_ohlcv_mysql_probe_columns(base_cols: list[str]) -> list[list[str]]:
    candidates: list[list[str]] = []
    seen: set[tuple[str, ...]] = set()
    for name_col in ["stock_name", None]:
        for vol_col in ("volume", "vol"):
            req_cols: list[str] = []
            volume_requested = False
            for base_col in base_cols:
                if str(base_col).lower() in {"volume", "vol"}:
                    if not volume_requested:
                        req_cols.append(vol_col)
                        volume_requested = True
                    continue
                req_cols.append(base_col)
            if name_col and not any(str(c).lower() == "stock_name" for c in req_cols):
                req_cols.append(name_col)
            if not volume_requested:
                req_cols.append(vol_col)
            deduped_cols = _dedupe_requested_columns(req_cols)
            key = tuple(str(c).lower() for c in deduped_cols)
            if key in seen:
                continue
            seen.add(key)
            candidates.append(deduped_cols)
    return candidates


def _quoted_column_list_sql(wanted_cols: list[str]) -> str:
    return ", ".join(_quote_sql_identifier(c, kind="column") for c in wanted_cols)


def _is_mysql_table_missing_error(err_msg: str) -> bool:
    return "doesn't exist" in err_msg or "Unknown table" in err_msg


def _is_mysql_unknown_column_error(err_msg: str) -> bool:
    return "Unknown column" in err_msg or "unknown column" in err_msg


def _is_missing_column_validation_error(exc: Exception) -> bool:
    msg = str(exc)
    return ("查询列不存在" in msg) or ("缺少列" in msg)


def _missing_mysql_engine_message(
    *,
    db_name: str,
    code_label: str,
    code_value: str,
) -> str:
    return f"MySQL engine 为空: db={db_name!r} {code_label}={code_value!r}"


def _require_mysql_engine(
    db_name: str,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
    code_label: str,
    code_value: str,
):
    engine = (
        _get_mysql_engine(db_name, cfg=cfg)
        if config_loader is None
        else _get_mysql_engine(db_name, cfg=cfg, config_loader=config_loader)
    )
    if engine is None:
        raise DataSourceError(
            _missing_mysql_engine_message(
                db_name=db_name,
                code_label=code_label,
                code_value=code_value,
            )
        )
    return engine


def _build_mysql_read_runtime(
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
    db_name: str,
    code_label: str,
    code_value: str,
    start_date: Optional[str],
    end_date: Optional[str],
):
    engine_kwargs = {
        "cfg": cfg,
        "code_label": code_label,
        "code_value": code_value,
    }
    if config_loader is not None:
        engine_kwargs["config_loader"] = config_loader
    engine = _require_mysql_engine(db_name, **engine_kwargs)
    where, params = _build_trade_date_query_window(start_date, end_date)
    return engine, where, params


def _build_daily_mysql_query_context(
    symbol_code: str,
    *,
    columns: Optional[list[str]],
    where: list[str],
) -> tuple[str, list[str] | None, str]:
    table_name = _normalize_symbol_table_name(symbol_code)
    table_ident = _quote_sql_identifier(table_name, kind="table")

    wanted_cols: list[str] | None = None
    cols_sql = "*"
    if columns is not None:
        wanted_cols, cols_sql = _resolve_mysql_select_columns(
            _normalize_daily_requested_columns(columns)
        )

    query = _build_mysql_select_query(
        table_ident=table_ident,
        cols_sql=cols_sql,
        where=where,
    )
    return table_name, wanted_cols, query


def _empty_mysql_result_message(
    *,
    db_name: str,
    table_name: str,
    code_label: str,
    code_value: str,
    start_date: Optional[str],
    end_date: Optional[str],
) -> str:
    return (
        f"MySQL 查询结果为空: db={db_name!r} table={table_name!r} {code_label}={code_value!r} "
        f"start_date={start_date!r} end_date={end_date!r}"
    )


def _raise_empty_mysql_result(
    *,
    db_name: str,
    table_name: str,
    code_label: str,
    code_value: str,
    start_date: Optional[str],
    end_date: Optional[str],
) -> None:
    raise PriceDataError(
        _empty_mysql_result_message(
            db_name=db_name,
            table_name=table_name,
            code_label=code_label,
            code_value=code_value,
            start_date=start_date,
            end_date=end_date,
        )
    )


def _ensure_nonempty_mysql_result(
    df: pd.DataFrame,
    *,
    db_name: str,
    table_name: str,
    code_label: str,
    code_value: str,
    start_date: Optional[str],
    end_date: Optional[str],
) -> pd.DataFrame:
    if df.empty:
        _raise_empty_mysql_result(
            db_name=db_name,
            table_name=table_name,
            code_label=code_label,
            code_value=code_value,
            start_date=start_date,
            end_date=end_date,
        )
    return df


def _finalize_nonempty_mysql_trade_date_frame(
    df: pd.DataFrame,
    *,
    db_name: str,
    table_name: str,
    code_label: str,
    code_value: str,
    start_date: Optional[str],
    end_date: Optional[str],
) -> pd.DataFrame:
    df = _ensure_nonempty_mysql_result(
        df,
        db_name=db_name,
        table_name=table_name,
        code_label=code_label,
        code_value=code_value,
        start_date=start_date,
        end_date=end_date,
    )
    return _normalize_mysql_trade_date_frame(df)


def _raise_mysql_query_error(
    *,
    exc: Exception,
    db_name: str,
    table_name: str,
    code_label: str,
    code_value: str,
    wanted_cols: list[str] | None,
) -> None:
    err_msg = _format_sa_error(exc)
    if _is_mysql_table_missing_error(err_msg):
        raise FileNotFoundError(
            f"MySQL 表不存在: db={db_name!r} table={table_name!r} {code_label}={code_value!r}"
        ) from exc
    if wanted_cols is not None and _is_mysql_unknown_column_error(err_msg):
        raise DataValidationError(
            f"MySQL 查询列不存在: db={db_name!r} table={table_name!r} wanted_cols={wanted_cols}"
        ) from exc
    raise DataSourceError(
        f"MySQL 查询失败: db={db_name!r} table={table_name!r} {code_label}={code_value!r} err={err_msg}"
    ) from exc


def _read_mysql_query_frame(
    *,
    query: str,
    engine,
    params: dict[str, str] | None,
    db_name: str,
    table_name: str,
    code_label: str,
    code_value: str,
    wanted_cols: list[str] | None,
) -> pd.DataFrame:
    try:
        from sqlalchemy import text
        from sqlalchemy.exc import SQLAlchemyError

        return pd.read_sql(text(query), con=engine, params=params or None)
    except SQLAlchemyError as exc:
        _raise_mysql_query_error(
            exc=exc,
            db_name=db_name,
            table_name=table_name,
            code_label=code_label,
            code_value=code_value,
            wanted_cols=wanted_cols,
        )


def _probe_ths_index_mysql_candidates(
    *,
    engine,
    db_name: str,
    ths_index_code: str,
    table_candidates: list[str],
    col_candidates: list[list[str] | None],
    where: list[str],
    params: dict[str, str],
) -> tuple[pd.DataFrame, str, list[str] | None]:
    last_key_error: KeyError | None = None
    last_col_error: DataValidationError | None = None
    last_table_not_found: FileNotFoundError | None = None

    for table_name in table_candidates:
        table_ident = _quote_sql_identifier(table_name, kind="table", allow_dot=True)
        for raw_cols in col_candidates:
            wanted_cols, cols_sql = _resolve_mysql_select_columns(raw_cols)
            query = _build_mysql_select_query(
                table_ident=table_ident,
                cols_sql=cols_sql,
                where=where,
            )
            try:
                df = _read_mysql_query_frame(
                    query=query,
                    engine=engine,
                    params=params,
                    db_name=db_name,
                    table_name=table_name,
                    code_label="ths_index_code",
                    code_value=ths_index_code,
                    wanted_cols=wanted_cols,
                )
                return df, table_name, raw_cols
            except KeyError as exc:
                last_key_error = exc
                continue
            except DataValidationError as exc:
                if not _is_missing_column_validation_error(exc):
                    raise
                last_col_error = exc
                continue
            except FileNotFoundError as exc:
                last_table_not_found = exc
                break

    if last_key_error is not None:
        raise last_key_error
    if last_col_error is not None:
        raise last_col_error
    if last_table_not_found is not None:
        primary_name = table_candidates[0] if table_candidates else str(ths_index_code)
        alt_table_name = table_candidates[1] if len(table_candidates) > 1 else None
        if alt_table_name and alt_table_name != primary_name:
            raise FileNotFoundError(
                f"MySQL 表不存在: db={db_name!r} table={primary_name!r} or {alt_table_name!r} "
                f"ths_index_code={ths_index_code!r}"
            ) from last_table_not_found
        raise last_table_not_found
    raise DataSourceError(f"MySQL 查询失败: db={db_name!r} ths_index_code={ths_index_code!r} 未知原因")


def _iter_unique_nonempty_symbol_codes(symbol_codes: Iterable[object]) -> Iterable[str]:
    seen: set[str] = set()
    for raw_code in symbol_codes:
        code = str(raw_code or "").strip()
        if not code or code in seen:
            continue
        seen.add(code)
        yield code


def read_daily_from_mysql(
    symbol_code: str,
    symbol_type: str = "stock",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Optional[list[str]] = None,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    """
    Read daily bars from MySQL/local source for stock/index/ETF symbol.
    """
    local_df = _try_read_local_market_daily(
        symbol_code,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
    )
    if local_df is not None:
        return local_df

    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    db_name = _mysql_daily_db_name(cfg, symbol_type)

    engine, where, params = _build_mysql_read_runtime(
        cfg=cfg,
        config_loader=config_loader,
        db_name=db_name,
        code_label="symbol_code",
        code_value=symbol_code,
        start_date=start_date,
        end_date=end_date,
    )

    table_name, wanted_cols, query = _build_daily_mysql_query_context(
        symbol_code,
        columns=columns,
        where=where,
    )

    df = _read_mysql_query_frame(
        query=query,
        engine=engine,
        params=params,
        db_name=db_name,
        table_name=table_name,
        code_label="symbol_code",
        code_value=symbol_code,
        wanted_cols=wanted_cols,
    )

    df = _finalize_nonempty_mysql_trade_date_frame(
        df,
        db_name=db_name,
        table_name=table_name,
        code_label="symbol_code",
        code_value=symbol_code,
        start_date=start_date,
        end_date=end_date,
    )
    return _finalize_daily_frame(df)


def read_thsindex_daily_from_mysql(
    ths_index_code: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Optional[list[str]] = None,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    """
    Read THS index daily bars from MySQL/local source.

    Local CSV fallback stays tolerant of historical column names: `ts_code` and
    `stock_code` are normalized to `ths_index_code`, while `vol` is promoted to
    canonical `volume` output when available and only dropped after all volume
    aliases are exhausted.
    """
    local_df = _try_read_local_thsindex_daily(
        ths_index_code,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
    )
    if local_df is not None:
        return local_df

    table_candidates = _ths_index_daily_table_candidates(ths_index_code)
    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    db_name = cfg.mysql.ths_index_db

    engine, where, params = _build_mysql_read_runtime(
        cfg=cfg,
        config_loader=config_loader,
        db_name=db_name,
        code_label="ths_index_code",
        code_value=ths_index_code,
        start_date=start_date,
        end_date=end_date,
    )

    col_candidates = _build_ths_index_mysql_column_candidates(columns)

    df, used_table_name, used_columns = _probe_ths_index_mysql_candidates(
        engine=engine,
        db_name=db_name,
        ths_index_code=ths_index_code,
        table_candidates=table_candidates,
        col_candidates=col_candidates,
        where=where,
        params=params,
    )

    df = _finalize_nonempty_mysql_trade_date_frame(
        df,
        db_name=db_name,
        table_name=used_table_name,
        code_label="ths_index_code",
        code_value=ths_index_code,
        start_date=start_date,
        end_date=end_date,
    )

    return _finalize_ths_index_daily_frame(df, used_columns)


def _ensure_thsindex_member_mysql_table_exists(
    *,
    engine,
    db_name: str,
    table_name: str,
    ths_index_code: str,
) -> None:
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


def read_thsindex_member_from_mysql(
    ths_index_code: str,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    table_name = _thsindex_member_table_name(ths_index_code)
    table_ident = _quote_sql_identifier(table_name, kind="table")

    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    db_name = cfg.mysql.ths_index_member_db
    engine = _require_mysql_engine(
        db_name,
        cfg=cfg,
        config_loader=config_loader,
        code_label="ths_index_code",
        code_value=ths_index_code,
    )
    _ensure_thsindex_member_mysql_table_exists(
        engine=engine,
        db_name=db_name,
        table_name=table_name,
        ths_index_code=ths_index_code,
    )

    query = f"SELECT * FROM {table_ident}"
    return pd.read_sql(query, con=engine)


def _probe_ohlcv_mysql_candidates(
    *,
    symbol_code: str,
    symbol_type: str,
    start_date: Optional[str],
    end_date: Optional[str],
    base_cols: list[str],
    cfg,
) -> pd.DataFrame:
    last_key_error: KeyError | None = None
    last_col_error: DataValidationError | None = None

    for req_cols in _build_ohlcv_mysql_probe_columns(base_cols):
        try:
            return read_daily_from_mysql(
                symbol_code,
                symbol_type=symbol_type,
                start_date=start_date,
                end_date=end_date,
                columns=req_cols,
                cfg=cfg,
            )
        except KeyError as exc:
            last_key_error = exc
            continue
        except DataValidationError as exc:
            if not _is_missing_column_validation_error(exc):
                raise
            last_col_error = exc
            continue

    if last_key_error is not None:
        raise last_key_error
    if last_col_error is not None:
        raise last_col_error
    raise PriceDataError(f"读取行情失败: symbol_code={symbol_code!r}")


def read_ohlcv_from_mysql(
    symbol_code: str,
    symbol_type: str = "stock",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> pd.DataFrame:
    """
    Read minimum OHLCV columns required by strategies.

    The reader first prefers `stock_name` plus a canonical `volume` column, but
    it will gracefully fall back across `volume`/`vol` and optional
    `stock_name` availability so older schemas do not break the main strategy
    path.
    """
    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    base_cols = _resolve_ohlcv_base_columns(cfg)

    local_df = _try_read_local_ohlcv_frame(
        symbol_code,
        start_date=start_date,
        end_date=end_date,
        base_cols=base_cols,
        cfg=cfg,
        config_loader=config_loader,
    )
    if local_df is not None:
        return local_df

    db_name = _mysql_daily_db_name(cfg, symbol_type)
    l2_cache, l2_mode, write_l2 = _build_mysql_l2_cache_bundle(cfg, db_name=db_name)

    l2_df = _try_read_mysql_ohlcv_from_l2(
        symbol_code,
        l2_cache=l2_cache,
        mode=l2_mode,
        start_date=start_date,
        end_date=end_date,
        base_cols=base_cols,
    )
    if l2_df is not None:
        return l2_df

    df = _probe_ohlcv_mysql_candidates(
        symbol_code=symbol_code,
        symbol_type=symbol_type,
        start_date=start_date,
        end_date=end_date,
        base_cols=base_cols,
        cfg=cfg,
    )
    out = _finalize_ohlcv_frame(df, base_cols)
    _write_mysql_ohlcv_to_l2(
        symbol_code,
        out,
        l2_cache=l2_cache,
        write_l2=write_l2,
    )
    return out


def probe_ohlcv_availability(
    symbol_codes: Iterable[str],
    symbol_type: str = "stock",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
) -> dict[str, bool]:
    """
    Return whether each symbol has at least one price row in the requested window.

    This is a cheap adapter-level probe used before expensive OHLCV reads. It
    intentionally treats missing tables as unavailable while preserving other
    data-source errors as failures.
    """
    symbols = tuple(_iter_unique_nonempty_symbol_codes(symbol_codes))
    if not symbols:
        return {}
    if _get_local_data_dir() is not None:
        return _probe_local_ohlcv_availability(
            symbols,
            start_date=start_date,
            end_date=end_date,
        )

    cfg = _resolve_cfg(cfg=cfg, config_loader=config_loader)
    db_name = _mysql_daily_db_name(cfg, symbol_type)
    engine, where, params = _build_mysql_read_runtime(
        cfg=cfg,
        config_loader=config_loader,
        db_name=db_name,
        code_label="symbol_code",
        code_value=",".join(symbols[:5]),
        start_date=start_date,
        end_date=end_date,
    )
    out: dict[str, bool] = {}
    for symbol in symbols:
        table_name, query = _build_mysql_coverage_query_context(symbol, where=where)
        try:
            df = _read_mysql_query_frame(
                query=query,
                engine=engine,
                params=params,
                db_name=db_name,
                table_name=table_name,
                code_label="symbol_code",
                code_value=symbol,
                wanted_cols=("trade_date",),
            )
        except FileNotFoundError:
            out[symbol] = False
            continue
        if df.empty or "row_count" not in df.columns:
            out[symbol] = False
            continue
        out[symbol] = int(df["row_count"].iloc[0] or 0) > 0
    return out


def _probe_local_ohlcv_availability(
    symbol_codes: tuple[str, ...],
    *,
    start_date: Optional[str],
    end_date: Optional[str],
) -> dict[str, bool]:
    local_dir = _get_local_data_dir()
    if local_dir is None:
        return {symbol: False for symbol in symbol_codes}
    out: dict[str, bool] = {}
    for symbol in symbol_codes:
        try:
            frame = _read_local_daily(
                local_dir,
                symbol,
                start_date=start_date,
                end_date=end_date,
                columns=["trade_date"],
            )
        except (FileNotFoundError, PriceDataError):
            out[symbol] = False
            continue
        out[symbol] = not frame.empty
    return out


def preload_ohlcv_frames(
    symbol_codes: Iterable[str],
    symbol_type: str = "stock",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    *,
    cfg,
    config_loader: ConfigLoader | None = None,
    allow_missing: bool = True,
    progress_desc: str | None = None,
    show_progress: bool = False,
) -> dict[str, pd.DataFrame]:
    """
    Preload OHLCV frames once for a batch session.

    Blank / duplicate codes are ignored after normalization so bulk backtests
    do not pay repeated read costs, and missing symbols are skipped by default
    so the historical per-stock skip behavior stays intact.
    """
    requested = tuple(_iter_unique_nonempty_symbol_codes(symbol_codes))
    normalized_symbol_type = str(symbol_type or "stock").strip().lower()
    if normalized_symbol_type == "stock" and _get_local_data_dir() is None:
        from .market_panel import panel_source_from_env, preload_panel_ohlcv_frames

        if panel_source_from_env(cfg) in {"parquet", "summary_table", "auto"}:
            return preload_panel_ohlcv_frames(
                requested,
                start_date=start_date,
                end_date=end_date,
                cfg=cfg,
                config_loader=config_loader,
            )
    cache: dict[str, pd.DataFrame] = {}
    iterator = _build_preload_ohlcv_iterator(
        requested,
        progress_desc=progress_desc,
        show_progress=show_progress,
    )
    for code in _iter_unique_nonempty_symbol_codes(iterator):
        frame = _read_preload_ohlcv_frame(
            code,
            symbol_type=symbol_type,
            start_date=start_date,
            end_date=end_date,
            cfg=cfg,
            config_loader=config_loader,
            allow_missing=allow_missing,
        )
        if frame is not None:
            cache[code] = frame
    return cache


def _read_preload_ohlcv_frame(
    symbol_code: str,
    *,
    symbol_type: str,
    start_date: Optional[str],
    end_date: Optional[str],
    cfg,
    config_loader: ConfigLoader | None = None,
    allow_missing: bool,
) -> pd.DataFrame | None:
    try:
        return read_ohlcv_from_mysql(
            symbol_code,
            symbol_type=symbol_type,
            start_date=start_date,
            end_date=end_date,
            cfg=cfg,
            config_loader=config_loader,
        )
    except (FileNotFoundError, PriceDataError):
        if not allow_missing:
            raise
        return None


__all__ = [
    "TableNotFoundError",
    "_thsindex_member_table_name",
    "preload_ohlcv_frames",
    "probe_ohlcv_availability",
    "read_daily_from_mysql",
    "read_ohlcv_from_mysql",
    "read_thsindex_daily_from_mysql",
    "read_thsindex_member_from_mysql",
]
