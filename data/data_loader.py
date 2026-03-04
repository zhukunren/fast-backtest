"""
数据加载模块 - MySQL/Tushare数据读取
"""
from __future__ import annotations

import os
import re
import hashlib
import configparser
import datetime as dt
import time
from pathlib import Path
from typing import Optional, List
from bisect import bisect_left, bisect_right
from functools import lru_cache

import pandas as pd
from config import get_config, MysqlConfig


class TableNotFoundError(Exception):
    """MySQL 表不存在异常"""
    pass


_MYSQL_ENGINE_CACHE = {}
_OFFSET_CLAMP_WARNED = False
_SQL_TABLE_IDENT_RE = re.compile(r"^[A-Za-z0-9_.]+$")
_SQL_COLUMN_IDENT_RE = re.compile(r"^[A-Za-z0-9_]+$")
_DEFAULT_STOCK_BASIC_CACHE_TTL_SEC = 24 * 60 * 60
_DEFAULT_THS_INDEX_DAILY_CACHE_TTL_SEC = 6 * 60 * 60
_DEFAULT_TRADE_CAL_CACHE_TTL_SEC = 24 * 60 * 60


def _read_cache_ttl_seconds(env_key: str, default_ttl: int) -> int:
    raw = os.environ.get(env_key)
    if raw is None or str(raw).strip() == "":
        return max(int(default_ttl), 0)
    try:
        return max(int(str(raw).strip()), 0)
    except Exception:
        return max(int(default_ttl), 0)


def _is_cache_fresh(path: Path, *, ttl_seconds: int) -> bool:
    if not path.exists():
        return False
    if int(ttl_seconds) <= 0:
        return False
    try:
        age = time.time() - float(path.stat().st_mtime)
    except Exception:
        return False
    return age <= float(ttl_seconds)


def _quote_sql_identifier(identifier: str, *, kind: str, allow_dot: bool = False) -> str:
    """
    对动态 SQL 标识符做白名单校验并安全引用。
    仅允许字母/数字/下划线（表名可选允许点号）。
    """
    raw = str(identifier or "").strip()
    if raw == "":
        raise ValueError(f"SQL {kind} 不能为空")
    pattern = _SQL_TABLE_IDENT_RE if allow_dot else _SQL_COLUMN_IDENT_RE
    if not pattern.fullmatch(raw):
        raise ValueError(f"非法 SQL {kind}: {identifier!r}")
    return f"`{raw}`"


def _get_local_data_dir() -> Path | None:
    """
    获取本地数据目录（如果设置了环境变量）
    """
    env_val = os.environ.get("LOCAL_DATA_DIR") or os.environ.get("SAMPLE_DATA_DIR")
    if env_val:
        return Path(env_val).resolve()
    return None


def _resolve_local_price_path(local_dir: Path, symbol_code: str) -> Path | None:
    candidates = [
        local_dir / "prices" / f"{symbol_code}.csv",
        local_dir / f"{symbol_code}.csv",
        local_dir / "prices" / f"{symbol_code.replace('.', '_')}.csv",
        local_dir / f"{symbol_code.replace('.', '_')}.csv",
    ]
    for path in candidates:
        if path.exists():
            return path
    return None


def _read_local_daily(
    local_dir: Path,
    symbol_code: str,
    *,
    start_date: Optional[str],
    end_date: Optional[str],
    columns: Optional[List[str]],
) -> pd.DataFrame:
    path = _resolve_local_price_path(local_dir, symbol_code)
    if path is None:
        raise FileNotFoundError(f"本地行情文件不存在: {symbol_code} dir={local_dir}")

    df = pd.read_csv(path)
    if df.empty:
        raise RuntimeError(f"本地行情文件为空: {path}")

    df.columns = df.columns.astype(str)
    if "trade_date" not in df.columns:
        raise KeyError(f"本地行情文件缺少 trade_date 列: {path}")

    td_raw = df["trade_date"].astype(str).str.strip()
    if td_raw.str.fullmatch(r"\d{8}").all():
        trade_dates = pd.to_datetime(td_raw, format="%Y%m%d", errors="raise")
    else:
        trade_dates = pd.to_datetime(td_raw, errors="raise")
    if trade_dates.isna().any():
        bad = df.loc[trade_dates.isna()].head(5).to_dict(orient="records")
        raise ValueError(f"本地行情 trade_date 存在 NaT: {bad}")
    df["trade_date"] = trade_dates

    if "stock_code" not in df.columns:
        if "ts_code" in df.columns:
            df["stock_code"] = df["ts_code"]
        else:
            df["stock_code"] = symbol_code

    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    if start_ts is not None:
        df = df.loc[df["trade_date"] >= start_ts]
    if end_ts is not None:
        df = df.loc[df["trade_date"] <= end_ts]

    if columns is not None:
        raw_cols = []
        for c in columns:
            if c is None:
                continue
            cs = str(c).strip()
            if not cs:
                continue
            if cs.lower() == "ts_code":
                cs = "stock_code"
            raw_cols.append(cs)

        if not any(str(c).lower() == "trade_date" for c in raw_cols):
            raw_cols.insert(0, "trade_date")

        seen = set()
        wanted = []
        for c in raw_cols:
            cl = str(c).lower()
            if cl in seen:
                continue
            seen.add(cl)
            wanted.append(c)

        missing = [c for c in wanted if c not in df.columns]
        if missing:
            raise KeyError(f"本地行情缺少列: {missing} file={path}")
        df = df.loc[:, wanted].copy()

    df.sort_values(by="trade_date", kind="mergesort", inplace=True)
    if not df["trade_date"].is_monotonic_increasing:
        raise AssertionError(f"本地行情 trade_date 未升序排序: {path}")
    df.reset_index(drop=True, inplace=True)

    if "vol" in df.columns and "volume" not in df.columns:
        df["volume"] = df["vol"]

    return df


def _normalize_ths_index_code_column(df: pd.DataFrame) -> pd.DataFrame:
    if "ths_index_code" in df.columns:
        return df
    if "ts_code" in df.columns:
        return df.rename(columns={"ts_code": "ths_index_code"})
    if "stock_code" in df.columns:
        return df.rename(columns={"stock_code": "ths_index_code"})
    return df

def _select_ths_index_columns(df: pd.DataFrame, columns: Optional[List[str]]) -> pd.DataFrame:
    if columns is None:
        return df

    raw_cols = []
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
    wanted = []
    for c in raw_cols:
        cl = str(c).lower()
        if cl in seen:
            continue
        seen.add(cl)
        wanted.append(c)

    missing = [c for c in wanted if c not in df.columns]
    if missing:
        raise KeyError(f"行情缺少列: {missing}")

    return df.loc[:, wanted].copy()


def _offset_clamp_log_enabled() -> bool:
    val = os.environ.get("OFFSET_CLAMP_LOG", "")
    if val is None or str(val).strip() == "":
        return True
    return str(val).strip().lower() not in {"0", "false", "no", "off"}


def _format_sa_error(exc) -> str:
    return str(getattr(exc, "__dict__", {}).get("orig")) or str(exc)


def _is_access_denied(err_msg: str) -> bool:
    return "access denied" in err_msg.lower()


def _load_mysql_cfg_from_files() -> MysqlConfig | None:
    """
    从 config.ini/config.local.ini 直接读取 MySQL 配置（不受环境变量影响）。
    用于 env 凭据 1045 被拒时的兜底重试。
    """
    config_dir = Path(__file__).resolve().parent.parent / "config"
    repo_root = config_dir.parent
    parser = configparser.ConfigParser(
        interpolation=None,
        inline_comment_prefixes=("#", ";"),
    )
    parser.read(
        [
            str(config_dir / "config.ini"),
            str(config_dir / "config.local.ini"),
            str(repo_root / "config.ini"),
            str(repo_root / "config.local.ini"),
        ],
        encoding="utf-8",
    )
    if not parser.has_section("mysql"):
        return None

    def _get(name: str, default: str) -> str:
        return parser.get("mysql", name, fallback=default).strip() or default

    host = _get("host", "localhost")
    port = int(_get("port", "3306") or "3306")
    user = _get("user", "root")
    password = parser.get("mysql", "password", fallback="")
    charset = _get("charset", "utf8mb4")
    stock_db = _get("stock_db", "stock_data")
    index_db = _get("index_db", "index_data")
    ths_index_db = _get("ths_index_db", "ths_index_daily")
    ths_index_member_db = _get("ths_index_member_db", "ths_index_member")
    driver = _get("driver", "pymysql")

    return MysqlConfig(
        host=host,
        port=port,
        user=user,
        password=password,
        charset=charset,
        stock_db=stock_db,
        index_db=index_db,
        ths_index_db=ths_index_db,
        ths_index_member_db=ths_index_member_db,
        driver=driver,
    )


def _get_mysql_engine(db_name: str):
    cfg = get_config()
    url = cfg.mysql.sqlalchemy_url(db_name)

    engine = _MYSQL_ENGINE_CACHE.get(url)
    if engine is not None:
        return engine
    try:
        from sqlalchemy import create_engine, text
        from sqlalchemy.exc import SQLAlchemyError
    except Exception as e:
        raise RuntimeError(f"SQLAlchemy 未安装，无法连接 MySQL: {e}") from e

    def _build_engine(mysql_cfg: MysqlConfig):
        return create_engine(
            mysql_cfg.sqlalchemy_url(db_name),
            pool_pre_ping=True,
            pool_size=1,
            max_overflow=0,
        )

    def _probe_engine(engine_obj):
        with engine_obj.connect() as conn:
            conn.execute(text("SELECT 1"))

    # 首选使用当前配置（可能被环境变量覆盖）
    try:
        engine = _build_engine(cfg.mysql)
        _probe_engine(engine)
        _MYSQL_ENGINE_CACHE[url] = engine
        return engine
    except SQLAlchemyError as e:
        err_msg = _format_sa_error(e)
        if not _is_access_denied(err_msg):
            raise ConnectionError(f"创建/验证 SQLAlchemy engine 失败: db={db_name!r} url={url!r} err={err_msg}") from e
        # 仅 1045 场景尝试回退到纯配置文件凭据
        fallback_cfg = _load_mysql_cfg_from_files()
        if fallback_cfg is None:
            raise ConnectionError(f"SQL 登录被拒绝，且无法加载本地配置进行回退: db={db_name!r} user={cfg.mysql.user!r}") from e
        if fallback_cfg.user == cfg.mysql.user and fallback_cfg.password == cfg.mysql.password:
            raise ConnectionError(f"SQL 登录被拒绝: db={db_name!r} user={cfg.mysql.user!r} err={err_msg}") from e
        try:
            fallback_engine = _build_engine(fallback_cfg)
            _probe_engine(fallback_engine)
            print(
                f"[WARN] MySQL 登录失败(user={cfg.mysql.user}), 已回退到 config.ini 凭据 user={fallback_cfg.user}"
            )
            _MYSQL_ENGINE_CACHE[url] = fallback_engine
            return fallback_engine
        except SQLAlchemyError as e2:
            err_msg2 = _format_sa_error(e2)
            raise ConnectionError(
                f"主凭据与回退凭据均认证失败: primary_user={cfg.mysql.user!r} fallback_user={fallback_cfg.user!r} "
                f"db={db_name!r} err_primary={err_msg} err_fallback={err_msg2}"
            ) from e2


def _parse_date_yyyymmdd_or_iso(value):
    if value is None or value == "":
        return None
    if isinstance(value, (pd.Timestamp, dt.datetime, dt.date)):
        return pd.Timestamp(value).normalize()

    s = str(value).strip()
    if s == "":
        return None
    if re.fullmatch(r"\d{8}", s):
        ts_val = pd.to_datetime(s, format="%Y%m%d", errors="raise")
    else:
        ts_val = pd.to_datetime(s, errors="raise")
    if pd.isna(ts_val):
        raise ValueError(f"无法解析日期: {value!r}")
    return pd.Timestamp(ts_val).normalize()


def _coerce_trade_date_series(td: pd.Series) -> pd.Series:
    """
    交易日期快速解析：
    - 已是 datetime64 直接复用
    - 优先按 YYYYMMDD 解析，失败再回退通用解析
    """
    if pd.api.types.is_datetime64_any_dtype(td):
        return td
    try:
        return pd.to_datetime(td, format="%Y%m%d", errors="raise")
    except Exception:
        return pd.to_datetime(td, errors="raise")




def read_daily_from_mysql(
    symbol_code: str,
    symbol_type: str = 'stock',
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Optional[List[str]] = None
) -> pd.DataFrame:
    """
    从 MySQL 数据库读取指定股票/指数的日线行情数据。

    参数:
        symbol_code: 股票代码，如 "000001.SZ"
        symbol_type: 'stock' 或 'index'
        start_date: 起始日期 (YYYYMMDD)
        end_date: 结束日期 (YYYYMMDD)
        columns: 需要读取的列，None表示全部

    返回:
        DataFrame，包含行情数据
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

    table_name = symbol_code.replace('.', '_')
    table_ident = _quote_sql_identifier(table_name, kind="table")
    cfg = get_config()
    db_name = cfg.mysql.stock_db if symbol_type == 'stock' else cfg.mysql.index_db

    engine = _get_mysql_engine(db_name)
    if engine is None:
        raise ConnectionError(f"MySQL engine 为空: db={db_name!r} symbol_code={symbol_code!r}")

    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)

    cols_sql = "*"
    wanted_cols = None
    if columns is not None:
        raw_cols = []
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
    where = []
    if start_ts is not None:
        where.append(f"`trade_date` >= '{start_ts.strftime('%Y%m%d')}'")
    if end_ts is not None:
        end_excl = (end_ts + pd.Timedelta(days=1)).strftime('%Y%m%d')
        where.append(f"`trade_date` < '{end_excl}'")
    if where:
        query += " WHERE " + " AND ".join(where)

    try:
        from sqlalchemy.exc import SQLAlchemyError
        df = pd.read_sql(query, con=engine)
    except SQLAlchemyError as e:
        err_msg = str(e.__dict__.get('orig')) or str(e)
        if 'doesn\'t exist' in err_msg or 'Unknown table' in err_msg:
            raise FileNotFoundError(
                f"MySQL 表不存在: db={db_name!r} table={table_name!r} symbol_code={symbol_code!r}"
            ) from e
        if wanted_cols is not None and ("Unknown column" in err_msg or "unknown column" in err_msg):
            raise KeyError(
                f"MySQL 查询列不存在: db={db_name!r} table={table_name!r} wanted_cols={wanted_cols}"
            ) from e
        raise RuntimeError(
            f"MySQL 查询失败: db={db_name!r} table={table_name!r} symbol_code={symbol_code!r} err={err_msg}"
        ) from e

    if df.empty:
        raise RuntimeError(
            f"MySQL 查询结果为空: db={db_name!r} table={table_name!r} symbol_code={symbol_code!r} "
            f"start_date={start_date!r} end_date={end_date!r}"
        )

    trade_date = _coerce_trade_date_series(df['trade_date'])
    df['trade_date'] = trade_date
    if trade_date.isna().any():
        bad = df.loc[trade_date.isna()].head(5).to_dict(orient="records")
        raise ValueError(f"MySQL 返回的 trade_date 存在 NaT: 示例={bad}")

    if not trade_date.is_monotonic_increasing:
        df.sort_values(by='trade_date', kind="mergesort", inplace=True)
        df.reset_index(drop=True, inplace=True)
    elif not isinstance(df.index, pd.RangeIndex):
        df.reset_index(drop=True, inplace=True)
    if 'ts_code' in df.columns:
        df.rename(columns={'ts_code': 'stock_code'}, inplace=True)

    if 'vol' in df.columns and 'volume' not in df.columns:
        df['volume'] = df['vol']

    return df

def read_thsindex_daily_from_mysql(
    ths_index_code: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    columns: Optional[List[str]] = None
) -> pd.DataFrame:
    """
    从 MySQL 数据库读取同花顺板块指数日线行情数据。

    参数:
        ths_index_code: 同花顺指数代码，如 "7000001.ti"
        start_date: 起始日期 (YYYYMMDD)
        end_date: 结束日期 (YYYYMMDD)
        columns: 需要读取的列，None表示全部

    返回:
        DataFrame，包含行情数据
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
    cfg = get_config()
    db_name = cfg.mysql.ths_index_db

    engine = _get_mysql_engine(db_name)
    if engine is None:
        raise ConnectionError(f"MySQL engine 为空: db={db_name!r} ths_index_code={ths_index_code!r}")

    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    cache_enabled = str(os.environ.get("THS_INDEX_DAILY_CACHE", "1")).strip().lower() not in {
        "0", "false", "no", "off"
    }
    cache_ttl_sec = _read_cache_ttl_seconds(
        "THS_INDEX_DAILY_CACHE_TTL_SEC",
        _DEFAULT_THS_INDEX_DAILY_CACHE_TTL_SEC,
    )
    cache_root = Path(cfg.paths.signal_data).parent / "cache"
    start_key = start_ts.strftime("%Y%m%d") if start_ts is not None else "NONE"
    end_key = end_ts.strftime("%Y%m%d") if end_ts is not None else "NONE"
    if columns is None:
        cols_sig = "__all__"
    else:
        norm_cols = []
        for c in columns:
            if c is None:
                continue
            cs = str(c).strip().lower()
            if not cs:
                continue
            if cs in {"index_code", "ths_index_code", "stock_code", "ts_code"}:
                cs = "ths_index_code"
            norm_cols.append(cs)
        cols_sig = ",".join(norm_cols)
    cols_hash = hashlib.md5(cols_sig.encode("utf-8")).hexdigest()[:10]
    code_key = str(ths_index_code).replace("/", "_").replace("\\", "_").replace(":", "_")
    cache_path = cache_root / f"thsindex_daily_{code_key}_{start_key}_{end_key}_{cols_hash}.csv"
    if cache_enabled and _is_cache_fresh(cache_path, ttl_seconds=cache_ttl_sec):
        try:
            df_cache = pd.read_csv(cache_path)
            df_cache.columns = df_cache.columns.astype(str)
            if "trade_date" not in df_cache.columns:
                raise KeyError("cached thsindex data missing trade_date")
            td_cache = _coerce_trade_date_series(df_cache["trade_date"])
            df_cache["trade_date"] = td_cache
            if td_cache.isna().any():
                raise ValueError("cached thsindex trade_date contains NaT")
            if not td_cache.is_monotonic_increasing:
                df_cache = df_cache.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)
            elif not isinstance(df_cache.index, pd.RangeIndex):
                df_cache = df_cache.reset_index(drop=True)
            df_cache = _normalize_ths_index_code_column(df_cache)
            if "vol" in df_cache.columns and "volume" not in df_cache.columns:
                df_cache["volume"] = df_cache["vol"]
            return _select_ths_index_columns(df_cache, columns)
        except Exception:
            pass

    def _dedupe_cols(raw_cols: list[str]) -> tuple[list[str], str]:
        seen = set()
        wanted_cols = []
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
        raw_cols = []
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

        col_candidates.append(raw_cols)
        if any(str(c).lower() == "volume" for c in raw_cols) and not any(str(c).lower() == "vol" for c in raw_cols):
            raw_cols_alt = ["vol" if str(c).lower() == "volume" else c for c in raw_cols]
            col_candidates.append(raw_cols_alt)

    where = []
    if start_ts is not None:
        where.append(f"`trade_date` >= '{start_ts.strftime('%Y%m%d')}'")
    if end_ts is not None:
        end_excl = (end_ts + pd.Timedelta(days=1)).strftime('%Y%m%d')
        where.append(f"`trade_date` < '{end_excl}'")
    def _build_query(tname: str, cols_sql: str) -> str:
        table_ident = _quote_sql_identifier(tname, kind="table", allow_dot=True)
        q = f"SELECT {cols_sql} FROM {table_ident}"
        if where:
            q += " WHERE " + " AND ".join(where)
        return q

    def _read_table(tname: str, cols_sql: str, wanted_cols: list[str] | None) -> pd.DataFrame:
        query = _build_query(tname, cols_sql)
        try:
            from sqlalchemy.exc import SQLAlchemyError
            return pd.read_sql(query, con=engine)
        except SQLAlchemyError as e:
            err_msg = str(e.__dict__.get('orig')) or str(e)
            if 'doesn\'t exist' in err_msg or 'Unknown table' in err_msg:
                raise FileNotFoundError(
                    f"MySQL 表不存在: db={db_name!r} table={tname!r} ths_index_code={ths_index_code!r}"
                ) from e
            if wanted_cols is not None and ("Unknown column" in err_msg or "unknown column" in err_msg):
                raise KeyError(
                    f"MySQL 查询列不存在: db={db_name!r} table={tname!r} wanted_cols={wanted_cols}"
                ) from e
            raise RuntimeError(
                f"MySQL 查询失败: db={db_name!r} table={tname!r} ths_index_code={ths_index_code!r} err={err_msg}"
            ) from e

    table_candidates = [table_name]
    if alt_table_name and alt_table_name != table_name:
        table_candidates.append(alt_table_name)

    df = None
    used_table_name = None
    last_key_error: KeyError | None = None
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
                break
            except KeyError as e:
                last_key_error = e
                continue
            except FileNotFoundError as e:
                last_table_not_found = e
                break
        if df is not None:
            break

    if df is None:
        if last_key_error is not None:
            raise last_key_error
        if last_table_not_found is not None:
            if alt_table_name and alt_table_name != table_name:
                raise FileNotFoundError(
                    f"MySQL 表不存在: db={db_name!r} table={table_name!r} or {alt_table_name!r} "
                    f"ths_index_code={ths_index_code!r}"
                ) from last_table_not_found
            raise last_table_not_found
        raise RuntimeError(f"MySQL 查询失败: db={db_name!r} ths_index_code={ths_index_code!r} 未知原因")

    if df.empty:
        raise RuntimeError(
            f"MySQL 查询结果为空: db={db_name!r} table={used_table_name!r} ths_index_code={ths_index_code!r} "
            f"start_date={start_date!r} end_date={end_date!r}"
        )

    trade_date = _coerce_trade_date_series(df['trade_date'])
    df['trade_date'] = trade_date
    if trade_date.isna().any():
        bad = df.loc[trade_date.isna()].head(5).to_dict(orient="records")
        raise ValueError(f"MySQL 返回的 trade_date 存在 NaT: 示例={bad}")

    if not trade_date.is_monotonic_increasing:
        df.sort_values(by='trade_date', kind="mergesort", inplace=True)
        df.reset_index(drop=True, inplace=True)
    elif not isinstance(df.index, pd.RangeIndex):
        df.reset_index(drop=True, inplace=True)
    df = _normalize_ths_index_code_column(df)

    if 'vol' in df.columns and 'volume' not in df.columns:
        df['volume'] = df['vol']

    if cache_enabled:
        try:
            cache_root.mkdir(parents=True, exist_ok=True)
            out = df.copy()
            out["trade_date"] = out["trade_date"].dt.strftime("%Y%m%d")
            out.to_csv(cache_path, index=False, encoding="utf-8-sig")
        except Exception:
            pass

    return _select_ths_index_columns(df, columns)

def read_thsindex_member_from_mysql(ths_index_code: str) -> pd.DataFrame:
    table_name = ths_index_code.lower().replace(".", "_")
    table_ident = _quote_sql_identifier(table_name, kind="table")

    cfg = get_config()
    db_name = cfg.mysql.ths_index_member_db
    engine = _get_mysql_engine(db_name)
    if engine is None:
        raise ConnectionError(
            f"MySQL engine 为空: db={db_name!r} ths_index_code={ths_index_code!r}"
        )

    with engine.connect() as conn:
        from sqlalchemy import text
        exists = conn.execute(
            text("""
                SELECT 1
                FROM information_schema.tables
                WHERE table_schema = :db
                  AND table_name = :tbl
            """),
            {"db": db_name, "tbl": table_name}
        ).fetchone()

        if not exists:
            raise TableNotFoundError(
                f"表不存在: {db_name}.{table_name} (由 {ths_index_code} 映射)"
            )

    query = f"SELECT * FROM {table_ident}"
    return pd.read_sql(query, con=engine)


def read_ohlcv_from_mysql(
    symbol_code: str,
    symbol_type: str = 'stock',
    start_date: Optional[str] = None,
    end_date: Optional[str] = None
) -> pd.DataFrame:
    """
    读取策略所需的最小行情列（trade_date + OHLC + 成交量 + stock_code）。
    """
    base_cols = ['trade_date', 'stock_code', 'open', 'high', 'low', 'close']

    # Prefer "volume" to avoid a failed query when "vol" is absent.
    last_key_error = None
    for vol_col in ("volume", "vol"):
        try:
            df = read_daily_from_mysql(
                symbol_code,
                symbol_type=symbol_type,
                start_date=start_date,
                end_date=end_date,
                columns=base_cols + [vol_col],
            )
            if "volume" not in df.columns and "vol" in df.columns:
                df["volume"] = df["vol"]
            keep_cols = [c for c in base_cols if c in df.columns]
            if "volume" in df.columns:
                keep_cols.append("volume")
            if "vol" in df.columns and "vol" not in keep_cols:
                keep_cols.append("vol")
            df = df.loc[:, keep_cols]
            return df
        except KeyError as e:
            last_key_error = e
            continue

    if last_key_error is not None:
        raise last_key_error
    raise RuntimeError(f"读取行情失败: symbol_code={symbol_code!r}")


def get_all_stocks() -> pd.DataFrame:
    """
    获取所有A股股票列表
    """
    local_dir = _get_local_data_dir()
    if local_dir is not None:
        path = local_dir / "stock_basic.csv"
        if not path.exists():
            raise FileNotFoundError(f"本地 stock_basic.csv 不存在: {path}")
        data = pd.read_csv(path)
        data.columns = data.columns.astype(str)
        if "ts_code" in data.columns and "stock_code" not in data.columns:
            data.rename(columns={"ts_code": "stock_code"}, inplace=True)
        if "name" in data.columns and "stock_name" not in data.columns:
            data.rename(columns={"name": "stock_name"}, inplace=True)
        missing = [c for c in ["stock_code", "stock_name"] if c not in data.columns]
        if missing:
            raise KeyError(f"本地 stock_basic.csv 缺少列: {missing}")
        return data

    cfg = get_config()
    cache_root = Path(cfg.paths.signal_data).parent / "cache"
    cache_path = cache_root / "stock_basic_L.csv"
    cache_ttl_sec = _read_cache_ttl_seconds(
        "STOCK_BASIC_CACHE_TTL_SEC",
        _DEFAULT_STOCK_BASIC_CACHE_TTL_SEC,
    )
    force_refresh = str(os.environ.get("STOCK_BASIC_FORCE_REFRESH", "")).strip().lower() in {
        "1",
        "true",
        "yes",
        "y",
        "on",
    }

    if (not force_refresh) and _is_cache_fresh(cache_path, ttl_seconds=cache_ttl_sec):
        try:
            data = pd.read_csv(cache_path, dtype=str, encoding="utf-8-sig")
            data.columns = data.columns.astype(str)
            if "ts_code" in data.columns and "stock_code" not in data.columns:
                data.rename(columns={"ts_code": "stock_code"}, inplace=True)
            if "name" in data.columns and "stock_name" not in data.columns:
                data.rename(columns={"name": "stock_name"}, inplace=True)
            if {"stock_code", "stock_name"}.issubset(data.columns):
                return data
        except Exception:
            # 缓存损坏时回退在线查询
            pass

    token = cfg.tushare.token
    try:
        import tushare as ts
    except Exception as e:
        raise RuntimeError(f"Tushare 未安装，无法获取股票列表: {e}") from e
    pro = ts.pro_api(token) if token else ts.pro_api()
    try:
        data = pro.stock_basic(exchange='', list_status='L', fields='ts_code,symbol,name,area,industry,list_date')
    except Exception as e:
        raise RuntimeError(f"Tushare stock_basic 获取失败: token={'set' if bool(token) else 'missing'} err={e}") from e

    if cfg.performance.debug_stock_list:
        print(data)

    data.rename(columns={'ts_code': 'stock_code', 'name': 'stock_name'}, inplace=True)
    try:
        cache_root.mkdir(parents=True, exist_ok=True)
        data.to_csv(cache_path, index=False, encoding="utf-8-sig")
    except Exception:
        pass

    return data


def select_time(df: pd.DataFrame, start_time: str = '20230101', end_time: str = '20240910') -> pd.DataFrame:
    """
    根据指定的时间范围筛选数据。
    """
    def _parse_boundary(value):
        if isinstance(value, (pd.Timestamp, dt.datetime, dt.date)):
            return pd.Timestamp(value)
        s = str(value).strip()
        if re.fullmatch(r"\d{8}", s):
            return pd.to_datetime(s, format="%Y%m%d")
        try:
            ts_val = pd.to_datetime(s, errors="raise")
        except Exception:
            raise ValueError(f"无法解析日期: {value!r}") from None
        if pd.isna(ts_val):
            raise ValueError(f"无法解析日期: {value!r}")
        return ts_val

    start = _parse_boundary(start_time)
    end = _parse_boundary(end_time)
    if start > end:
        raise ValueError(f"start_time 不能晚于 end_time: start_time={start_time!r} end_time={end_time!r}")

    if 'trade_date' in df.columns:
        df2 = df.copy()
        td = df2['trade_date']

        if pd.api.types.is_datetime64_any_dtype(td):
            td_dt = pd.to_datetime(td, errors="raise")
        else:
            td_str = td.astype(str).str.strip()
            if td_str.str.fullmatch(r"\d{8}").all():
                td_dt = pd.to_datetime(td_str, format="%Y%m%d", errors="raise")
            elif td_str.str.fullmatch(r"\d{2}/\d{2}/\d{2}").all():
                td_dt = pd.to_datetime(td_str, format="%y/%m/%d", errors="raise")
            else:
                td_dt = pd.to_datetime(td_str, errors="raise")

        if pd.isna(td_dt).any():
            bad = df2.loc[pd.isna(td_dt)].head(5)
            sample = bad.to_dict(orient="records")
            raise ValueError(f"trade_date 存在无法解析的日期: {sample}")

        df2['trade_date'] = td_dt
        mask = (df2['trade_date'] >= start) & (df2['trade_date'] <= end)
        return df2.loc[mask]

    idx = df.index
    if pd.api.types.is_datetime64_any_dtype(idx):
        if pd.isna(idx).any():
            raise ValueError("索引包含 NaT，无法按时间筛选。")
        return df.loc[(idx >= start) & (idx <= end)]
    else:
        raise KeyError("既不存在 'trade_date' 列，且索引不是 DatetimeIndex，无法按时间筛选。")


def get_trade_calendar(start_date: str, end_date: str, exchange: str = '') -> pd.DataFrame:
    """
    获取交易日历
    """
    local_dir = _get_local_data_dir()
    if local_dir is not None:
        path = local_dir / "trade_calendar.csv"
        if path.exists():
            df = pd.read_csv(path)
            df.columns = df.columns.astype(str)
            if "cal_date" not in df.columns:
                if "trade_date" in df.columns:
                    df.rename(columns={"trade_date": "cal_date"}, inplace=True)
                elif "date" in df.columns:
                    df.rename(columns={"date": "cal_date"}, inplace=True)
            if "cal_date" not in df.columns:
                raise KeyError(f"本地 trade_calendar.csv 缺少 cal_date 列: {path}")
            df["cal_date"] = pd.to_datetime(df["cal_date"], format="%Y%m%d", errors="raise")
            df = df.sort_values("cal_date", kind="mergesort").reset_index(drop=True)
            return df

    cfg = get_config()
    exchange_val = exchange or cfg.tushare.exchange
    cache_root = Path(cfg.paths.signal_data).parent / "cache"
    cache_key = f"trade_cal_{exchange_val}_{start_date}_{end_date}".replace("/", "_").replace("\\", "_")
    cache_path = cache_root / f"{cache_key}.csv"
    cache_ttl_sec = _read_cache_ttl_seconds("TRADE_CAL_CACHE_TTL_SEC", _DEFAULT_TRADE_CAL_CACHE_TTL_SEC)
    if _is_cache_fresh(cache_path, ttl_seconds=cache_ttl_sec):
        try:
            df = pd.read_csv(cache_path)
            df.columns = df.columns.astype(str)
            if "cal_date" in df.columns:
                df["cal_date"] = pd.to_datetime(df["cal_date"], format="%Y%m%d", errors="raise")
                return df.sort_values("cal_date", kind="mergesort").reset_index(drop=True)
        except Exception:
            # 缓存损坏时回退在线查询
            pass

    token = cfg.tushare.token
    try:
        import tushare as ts
    except Exception as e:
        raise RuntimeError(f"Tushare 未安装，无法获取交易日历: {e}") from e
    pro = ts.pro_api(token) if token else ts.pro_api()

    try:
        df = pro.trade_cal(
            exchange=exchange_val,
            start_date=start_date,
            end_date=end_date,
            is_open='1'
        )
    except Exception as e:
        raise RuntimeError(f"Tushare trade_cal 获取失败: err={e}") from e

    df['cal_date'] = pd.to_datetime(df['cal_date'], format='%Y%m%d')
    df = df.sort_values('cal_date', kind="mergesort").reset_index(drop=True)
    try:
        cache_root.mkdir(parents=True, exist_ok=True)
        out = df.copy()
        out["cal_date"] = out["cal_date"].dt.strftime("%Y%m%d")
        out.to_csv(cache_path, index=False, encoding="utf-8-sig")
    except Exception:
        pass
    return df


@lru_cache(maxsize=32)
def _cached_trade_days(cal_start: str, cal_end: str, exchange: str) -> tuple[pd.Timestamp, ...]:
    cal = get_trade_calendar(cal_start, cal_end, exchange=exchange or "")
    if cal is None or cal.empty:
        raise RuntimeError(
            f"trade_cal 为空: exchange={exchange!r} start_date={cal_start!r} end_date={cal_end!r}"
        )
    days = pd.to_datetime(cal["cal_date"], errors="raise").dt.normalize()
    if days.isna().any():
        bad = cal.loc[days.isna()].head(5).to_dict(orient="records")
        raise ValueError(f"trade_cal cal_date 存在无法解析的日期（示例：{bad}）")
    days = days.dropna().drop_duplicates().sort_values(kind="mergesort")
    if days.empty:
        raise RuntimeError(
            f"trade_cal 解析后为空: exchange={exchange!r} start_date={cal_start!r} end_date={cal_end!r}"
        )
    return tuple(days.tolist())


def compute_trade_date_offset(
    start_time: str,
    end_time: str,
    offset_days: int,
    *,
    exchange: str = "",
    cal_start: str | None = None,
    cal_end: str | None = None,
    allow_clamp: bool = False,
    stock_code: str | None = None,
) -> tuple[str, str]:
    """
    按交易日计算回测区间偏移（预热/缓冲）。
    返回 (start_offset, end_offset)，格式为 YYYYMMDD。
    """
    start_ts = _parse_date_yyyymmdd_or_iso(start_time)
    end_ts = _parse_date_yyyymmdd_or_iso(end_time)
    if start_ts is None or end_ts is None:
        raise ValueError("start_time/end_time 不能为空")
    if start_ts > end_ts:
        raise ValueError(f"start_time 不能晚于 end_time: {start_time!r} > {end_time!r}")

    offset_days = int(offset_days or 0)
    if offset_days <= 0:
        return start_ts.strftime("%Y%m%d"), end_ts.strftime("%Y%m%d")

    buffer_days = max(30, offset_days * 2 + 30)
    auto_start = start_ts - pd.Timedelta(days=buffer_days)
    auto_end = end_ts + pd.Timedelta(days=buffer_days)

    if cal_start:
        cal_start_ts = _parse_date_yyyymmdd_or_iso(cal_start)
        if cal_start_ts is None:
            cal_start_ts = auto_start
        else:
            cal_start_ts = min(cal_start_ts, auto_start)
    else:
        cal_start_ts = auto_start

    if cal_end:
        cal_end_ts = _parse_date_yyyymmdd_or_iso(cal_end)
        if cal_end_ts is None:
            cal_end_ts = auto_end
        else:
            cal_end_ts = max(cal_end_ts, auto_end)
    else:
        cal_end_ts = auto_end

    cal_start_str = cal_start_ts.strftime("%Y%m%d")
    cal_end_str = cal_end_ts.strftime("%Y%m%d")
    trade_days = _cached_trade_days(cal_start_str, cal_end_str, exchange or "")

    start_idx = bisect_left(trade_days, start_ts)
    if start_idx >= len(trade_days):
        raise ValueError(
            f"start_time 超出交易日历范围: start_time={start_time!r} cal_end={cal_end_str!r}"
        )
    end_idx = bisect_right(trade_days, end_ts) - 1
    if end_idx < 0:
        raise ValueError(
            f"end_time 早于交易日历范围: end_time={end_time!r} cal_start={cal_start_str!r}"
        )

    start_offset_idx = start_idx - offset_days
    end_offset_idx = end_idx + offset_days
    if start_offset_idx < 0 or end_offset_idx >= len(trade_days):
        if not allow_clamp:
            raise ValueError(
                "offset_days 超出交易日历范围，请扩大 tushare.trade_cal_start/end 或减少 offset_days。"
            )
        start_offset_idx = max(0, start_offset_idx)
        end_offset_idx = min(len(trade_days) - 1, end_offset_idx)
        if _offset_clamp_log_enabled():
            global _OFFSET_CLAMP_WARNED
            if not _OFFSET_CLAMP_WARNED:
                _OFFSET_CLAMP_WARNED = True
                code_label = f" stock_code={stock_code}" if stock_code else ""
                print(
                    "[WARN] offset_days 超出交易日历范围，已使用可用边界："
                    f"{code_label} "
                    f"start={trade_days[start_offset_idx].strftime('%Y%m%d')} "
                    f"end={trade_days[end_offset_idx].strftime('%Y%m%d')}"
                )

    return (
        trade_days[start_offset_idx].strftime("%Y%m%d"),
        trade_days[end_offset_idx].strftime("%Y%m%d"),
    )


def get_trade_days_cached(
    start_date: str,
    end_date: str,
    *,
    exchange: str = "",
) -> list[pd.Timestamp]:
    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    if start_ts is None or end_ts is None:
        raise ValueError("start_date/end_date 不能为空")
    if start_ts > end_ts:
        raise ValueError(f"start_date 不能晚于 end_date: {start_date!r} > {end_date!r}")

    cal_start_str = start_ts.strftime("%Y%m%d")
    cal_end_str = end_ts.strftime("%Y%m%d")
    trade_days = _cached_trade_days(cal_start_str, cal_end_str, exchange or "")
    return [d for d in trade_days if start_ts <= d <= end_ts]

