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

    last_key_error = None
    for vol_col in ('vol', 'volume'):
        try:
            return read_day_from_mysql(
                symbol_code,
                symbol_type=symbol_type,
                start_date=start_date,
                end_date=end_date,
                columns=base_cols + [vol_col],
            )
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
