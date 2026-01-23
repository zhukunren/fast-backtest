"""
数据加载模块 - MySQL/Tushare数据读取
"""
from __future__ import annotations

import os
import re
import datetime as dt
from pathlib import Path
from typing import Optional, List

import numpy as np
import pandas as pd
import tushare as ts
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import get_config


_MYSQL_ENGINE_CACHE = {}
_PYARROW_AVAILABLE = None
_OHLCV_CACHE_WARNED = False
_OHLCV_FORCE_REFRESH_RESET = False


def _get_mysql_engine(db_name: str):
    cfg = get_config()
    url = cfg.mysql.sqlalchemy_url(db_name)

    engine = _MYSQL_ENGINE_CACHE.get(url)
    if engine is not None:
        return engine
    try:
        engine = create_engine(
            url,
            pool_pre_ping=True,
            pool_size=1,
            max_overflow=0,
        )
    except SQLAlchemyError as e:
        raise ConnectionError(f"创建 SQLAlchemy engine 失败: db={db_name!r} url={url!r} err={e}") from e

    _MYSQL_ENGINE_CACHE[url] = engine
    return engine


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


def _normalize_cache_date(value: Optional[str]) -> str:
    ts_val = _parse_date_yyyymmdd_or_iso(value)
    if ts_val is None:
        return "all"
    return ts_val.strftime("%Y%m%d")


def _sanitize_cache_key(raw: str) -> str:
    raw = str(raw or "").strip()
    if not raw:
        return "unknown"
    out = []
    for ch in raw:
        if ch.isalnum():
            out.append(ch)
        else:
            out.append("_")
    return "".join(out)


def _resolve_cache_format(raw: str) -> str:
    global _PYARROW_AVAILABLE, _OHLCV_CACHE_WARNED
    fmt = str(raw or "").strip().lower()
    if fmt in {"feather", "ftr"}:
        fmt = "feather"
    elif fmt in {"parquet", "pq"}:
        fmt = "parquet"
    else:
        fmt = "csv"

    if fmt in {"parquet", "feather"}:
        if _PYARROW_AVAILABLE is None:
            try:
                import pyarrow  # noqa: F401
                _PYARROW_AVAILABLE = True
            except Exception:
                _PYARROW_AVAILABLE = False
        if not _PYARROW_AVAILABLE:
            if not _OHLCV_CACHE_WARNED:
                print("OHLCV cache: pyarrow not available, falling back to CSV cache.")
                _OHLCV_CACHE_WARNED = True
            fmt = "csv"
    return fmt


def _ohlcv_cache_path(cfg, symbol_code: str, symbol_type: str, start_date: Optional[str], end_date: Optional[str], fmt: str) -> Path:
    raw_dir = getattr(cfg.performance, "ohlcv_cache_dir", ".cache/ohlcv")
    base_dir = Path(str(raw_dir).strip() or ".cache/ohlcv")
    if not base_dir.is_absolute():
        base_dir = Path(cfg.paths.data_root) / base_dir
    base = base_dir
    safe_code = _sanitize_cache_key(symbol_code)
    safe_type = _sanitize_cache_key(symbol_type or "stock")
    start_key = _normalize_cache_date(start_date)
    end_key = _normalize_cache_date(end_date)
    filename = f"{safe_code}_{start_key}_{end_key}.{fmt}"
    return base / safe_type / filename


def _read_ohlcv_cache(path: Path, fmt: str) -> Optional[pd.DataFrame]:
    if not path.exists():
        return None
    try:
        if fmt == "parquet":
            df = pd.read_parquet(path)
        elif fmt == "feather":
            df = pd.read_feather(path)
        else:
            df = pd.read_csv(path, encoding="utf-8-sig")
    except Exception:
        return None
    if df is None or df.empty:
        return None
    return df


def _write_ohlcv_cache(path: Path, df: pd.DataFrame, fmt: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
        if fmt == "parquet":
            df.to_parquet(tmp, index=False)
        elif fmt == "feather":
            df.reset_index(drop=True).to_feather(tmp)
        else:
            df.to_csv(tmp, index=False, encoding="utf-8-sig")
        os.replace(tmp, path)
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass


def _reset_ohlcv_force_refresh(cfg) -> None:
    global _OHLCV_FORCE_REFRESH_RESET
    if _OHLCV_FORCE_REFRESH_RESET:
        return
    _OHLCV_FORCE_REFRESH_RESET = True

    if "OHLCV_CACHE_FORCE_REFRESH" in os.environ:
        os.environ["OHLCV_CACHE_FORCE_REFRESH"] = "0"
        print("OHLCV cache: force refresh reset to 0 for current process (env var set).")
        return

    repo_root = Path(cfg.paths.repo_root)
    config_dir = repo_root / "config"
    candidates = [
        config_dir / "config.ini",
        config_dir / "config.local.ini",
        repo_root / "config.ini",
        repo_root / "config.local.ini",
    ]
    # Prefer the highest-precedence file that exists.
    target = None
    for path in reversed(candidates):
        if path.exists():
            target = path
            break
    if target is None:
        return

    try:
        text = target.read_text(encoding="utf-8")
    except Exception:
        return

    lines = text.splitlines(keepends=True)
    out_lines = []
    in_perf = False
    found = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if in_perf and not found:
                out_lines.append("ohlcv_cache_force_refresh = 0\n")
                found = True
            in_perf = stripped.lower() == "[performance]"
            out_lines.append(line)
            continue

        if in_perf:
            if stripped and (not stripped.startswith(("#", ";"))) and ("=" in stripped):
                key = stripped.split("=", 1)[0].strip().lower()
                if key == "ohlcv_cache_force_refresh":
                    prefix = line.split("=", 1)[0].rstrip()
                    suffix = line[len(prefix):]
                    ending = "\n"
                    if line.endswith("\r\n"):
                        ending = "\r\n"
                    out_lines.append(f"{prefix} = 0{ending}")
                    found = True
                    continue
        out_lines.append(line)

    if in_perf and not found:
        out_lines.append("ohlcv_cache_force_refresh = 0\n")
        found = True
    if not found:
        out_lines.append("\n[performance]\n")
        out_lines.append("ohlcv_cache_force_refresh = 0\n")

    tmp_path = target.with_suffix(target.suffix + f".tmp.{os.getpid()}")
    try:
        with tmp_path.open("w", encoding="utf-8") as f:
            f.writelines(out_lines)
        os.replace(tmp_path, target)
        print(f"OHLCV cache: force refresh reset to 0 in {target}")
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass


def read_day_from_mysql(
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
    table_name = symbol_code.replace('.', '_')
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

        cols_sql = ", ".join([f"`{c}`" for c in wanted_cols])

    query = f"SELECT {cols_sql} FROM `{table_name}`"
    where = []
    if start_ts is not None:
        where.append(f"`trade_date` >= '{start_ts.strftime('%Y%m%d')}'")
    if end_ts is not None:
        end_excl = (end_ts + pd.Timedelta(days=1)).strftime('%Y%m%d')
        where.append(f"`trade_date` < '{end_excl}'")
    if where:
        query += " WHERE " + " AND ".join(where)

    try:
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

    df['trade_date'] = pd.to_datetime(df['trade_date'], errors="raise")
    if df['trade_date'].isna().any():
        bad = df.loc[df['trade_date'].isna()].head(5).to_dict(orient="records")
        raise ValueError(f"MySQL 返回的 trade_date 存在 NaT: 示例={bad}")

    df.sort_values(by='trade_date', inplace=True)
    df.reset_index(drop=True, inplace=True)
    df.rename(columns={'ts_code': 'stock_code'}, inplace=True)

    if 'vol' in df.columns and 'volume' not in df.columns:
        df['volume'] = df['vol']

    return df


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

    cfg = get_config()
    use_cache = bool(getattr(cfg.performance, "use_ohlcv_cache", False))
    force_refresh = bool(getattr(cfg.performance, "ohlcv_cache_force_refresh", False))
    cache_fmt = None
    cache_path = None
    if use_cache and (not force_refresh):
        cache_fmt = _resolve_cache_format(getattr(cfg.performance, "ohlcv_cache_format", "parquet"))
        cache_path = _ohlcv_cache_path(cfg, symbol_code, symbol_type, start_date, end_date, cache_fmt)
        cached = _read_ohlcv_cache(cache_path, cache_fmt)
        if cached is not None and (not cached.empty):
            cached["trade_date"] = pd.to_datetime(cached["trade_date"], errors="raise").dt.normalize()
            cached = cached.sort_values("trade_date").reset_index(drop=True)
            start_ts = _parse_date_yyyymmdd_or_iso(start_date)
            end_ts = _parse_date_yyyymmdd_or_iso(end_date)
            if start_ts is not None:
                cached = cached.loc[cached["trade_date"] >= start_ts]
            if end_ts is not None:
                cached = cached.loc[cached["trade_date"] <= end_ts]
            if not cached.empty:
                return cached
    elif use_cache:
        cache_fmt = _resolve_cache_format(getattr(cfg.performance, "ohlcv_cache_format", "parquet"))
        cache_path = _ohlcv_cache_path(cfg, symbol_code, symbol_type, start_date, end_date, cache_fmt)

    # Prefer "volume" to avoid a failed query when "vol" is absent.
    last_key_error = None
    for vol_col in ("volume", "vol"):
        try:
            df = read_day_from_mysql(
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
            df = df.loc[:, keep_cols].copy()
            if use_cache and cache_path is not None and cache_fmt is not None:
                _write_ohlcv_cache(cache_path, df, cache_fmt)
                if force_refresh:
                    _reset_ohlcv_force_refresh(cfg)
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
    cfg = get_config()
    cache_dir = cfg.paths.repo_root / ".cache"
    cache_path = cache_dir / "stock_basic.csv"

    use_cache = cfg.performance.use_stock_list_cache
    refresh = cfg.performance.refresh_stock_list_cache

    if use_cache and (not refresh) and cache_path.exists():
        data = pd.read_csv(cache_path)
        if not {'stock_code', 'stock_name'}.issubset(data.columns):
            raise KeyError(f"缓存 stock_basic.csv 缺少列 stock_code/stock_name: {cache_path}")
        return data

    token = cfg.tushare.token
    pro = ts.pro_api(token) if token else ts.pro_api()
    try:
        data = pro.stock_basic(exchange='', list_status='L', fields='ts_code,symbol,name,area,industry,list_date')
    except Exception as e:
        raise RuntimeError(f"Tushare stock_basic 获取失败: token={'set' if bool(token) else 'missing'} err={e}") from e

    if cfg.performance.debug_stock_list:
        print(data)

    data.rename(columns={'ts_code': 'stock_code', 'name': 'stock_name'}, inplace=True)

    if use_cache:
        cache_dir.mkdir(parents=True, exist_ok=True)
        data.to_csv(cache_path, index=False, encoding="utf-8-sig")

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
    cfg = get_config()
    token = cfg.tushare.token
    pro = ts.pro_api(token) if token else ts.pro_api()

    try:
        df = pro.trade_cal(
            exchange=exchange or cfg.tushare.exchange,
            start_date=start_date,
            end_date=end_date,
            is_open='1'
        )
    except Exception as e:
        raise RuntimeError(f"Tushare trade_cal 获取失败: err={e}") from e

    df['cal_date'] = pd.to_datetime(df['cal_date'], format='%Y%m%d')
    df = df.sort_values('cal_date').reset_index(drop=True)
    return df
