"""
数据加载模块 - MySQL/Tushare数据读取
"""
from __future__ import annotations

import os
import re
import datetime as dt
from pathlib import Path
from typing import Optional, List
from bisect import bisect_left, bisect_right
from functools import lru_cache

import pandas as pd
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import get_config


_MYSQL_ENGINE_CACHE = {}
_OFFSET_CLAMP_WARNED = False


def _get_local_data_dir() -> Path | None:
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


def _read_local_day(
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
    df.reset_index(drop=True, inplace=True)

    if "vol" in df.columns and "volume" not in df.columns:
        df["volume"] = df["vol"]

    return df


def _offset_clamp_log_enabled() -> bool:
    val = os.environ.get("OFFSET_CLAMP_LOG", "")
    if val is None or str(val).strip() == "":
        return True
    return str(val).strip().lower() not in {"0", "false", "no", "off"}


def _get_mysql_engine(db_name: str):
    cfg = get_config()
    url = cfg.mysql.sqlalchemy_url(db_name)

    engine = _MYSQL_ENGINE_CACHE.get(url)
    if engine is not None:
        return engine
    try:
        from sqlalchemy import create_engine
        from sqlalchemy.exc import SQLAlchemyError
    except Exception as e:
        raise RuntimeError(f"SQLAlchemy 未安装，无法连接 MySQL: {e}") from e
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
    local_dir = _get_local_data_dir()
    if local_dir is not None:
        return _read_local_day(
            local_dir,
            symbol_code,
            start_date=start_date,
            end_date=end_date,
            columns=columns,
        )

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

    df['trade_date'] = pd.to_datetime(df['trade_date'], errors="raise")
    if df['trade_date'].isna().any():
        bad = df.loc[df['trade_date'].isna()].head(5).to_dict(orient="records")
        raise ValueError(f"MySQL 返回的 trade_date 存在 NaT: 示例={bad}")

    df.sort_values(by='trade_date', kind="mergesort", inplace=True)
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
    token = cfg.tushare.token
    try:
        import tushare as ts
    except Exception as e:
        raise RuntimeError(f"Tushare 未安装，无法获取交易日历: {e}") from e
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
    df = df.sort_values('cal_date', kind="mergesort").reset_index(drop=True)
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
