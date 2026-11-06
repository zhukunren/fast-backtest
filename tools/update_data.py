# -*- coding: utf-8 -*-
"""
TuShare 数据更新入口与编排（配置由本模块持有）

更新顺序（单标的）：
1) 先用 `ts.pro_bar` 更新主行情底表（df_daily：OHLCV/amount 等 TuShare 原始日线列）。
2) 主行情写库成功后，再依次调用其它日频接口补充扩展列（daily_basic/moneyflow/adj_factor/...）。

失败/重试策略：
- 每个 step 独立重试（`STEP_RETRY_TIMES/STEP_RETRY_DELAY`）。
- 主行情 step 为 required：失败会中断该标的更新，并触发外层标的级别重试。
- 扩展列 step：重试耗尽后跳过该 step，继续后续 step；已成功写入的数据保留。
- Upsert 默认不会用 NULL 覆盖旧值（`IFNULL(VALUES(col), col)`），避免“部分接口缺数据”造成回写清空。
"""

import argparse
import getpass
import os
import re
import sys
import time
import warnings
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from threading import Lock
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from config import get_config  # noqa: E402
from data.tushare_client import create_tushare_client, redact_tushare_error  # noqa: E402
from tools._support import update_data_client as _client  # noqa: E402
from tools._support import update_data_gaps as _gaps  # noqa: E402
from tools._support import update_data_storage as _storage  # noqa: E402

# 过滤 TuShare 内部的 pandas FutureWarning（fillna method 参数已弃用）
warnings.filterwarnings("ignore", message="Series.fillna with 'method' is deprecated")
warnings.filterwarnings("ignore", category=FutureWarning, module="tushare")

import pandas as pd
import tushare as ts

try:
    from joblib import Parallel, delayed
except Exception as e:
    raise RuntimeError("需要安装 joblib 才能运行并发：pip install joblib") from e
import datetime as dt

from pymysql import connect

# ========= tqdm（进度条）检测与降级 =========
# 是否安装了 tqdm；用于决定日志输出方式（tqdm.write / print）以及是否显示进度条
_HAS_TQDM = True
try:
    from tqdm import tqdm
except Exception:
    _HAS_TQDM = False

    class _DummyTQDM:
        def __init__(self, *args, **kwargs):
            pass

        def update(self, n=1):
            pass

        def close(self):
            pass

        def set_postfix_str(self, s="", refresh=False):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            pass

    def tqdm(*args, **kwargs):  # noqa: F811
        return _DummyTQDM()


def _log(msg: str):
    text = str(msg)
    if _HAS_TQDM:
        try:
            from tqdm import tqdm as _tqdm

            _tqdm.write(text)
            return
        except Exception:
            pass
    try:
        print(text)
    except UnicodeEncodeError:
        # Windows 控制台编码可能为 gbk，遇到特殊字符时用 replace 降级，避免程序崩溃
        enc = getattr(sys.stdout, "encoding", None) or "utf-8"
        try:
            sys.stdout.buffer.write((text + "\n").encode(enc, errors="replace"))
        except Exception:
            # 最后兜底
            sys.stdout.write((text + "\n").encode(enc, errors="replace").decode(enc, errors="replace"))


# =========================
def _joblib_parallel(n_jobs: int, tasks):
    return Parallel(
        n_jobs=max(1, int(n_jobs)), backend="threading", prefer="threads", batch_size=1, pre_dispatch="n_jobs"
    )(tasks)


def _effective_max_workers(requested: int, total_tasks: int) -> int:
    requested_n = max(1, int(requested))
    total_n = max(1, int(total_tasks))
    api_cap = max(1, int(API_MAX_CONCURRENCY))
    return min(requested_n, total_n, api_cap)


_callable_name = _client.callable_name
_parse_tokens = _client.parse_tokens
_is_rate_limit_error = _client.is_rate_limit_error
_TsTokenCallError = _client.TokenCallError
_TsTokenPool = _client.TokenPool
_ProBarError = _client.ProBarError

# =========================
# 全局配置（可通过环境变量覆盖）
# -------------------------
_APP_CONFIG = get_config()
_MYSQL_CONFIG = _APP_CONFIG.mysql
_TUSHARE_CONFIG = _APP_CONFIG.tushare

# TuShare token 必须通过环境变量提供：
# - 默认跟随主项目 [tushare] token_env/token_env_alt（config/config.ini 中默认为 TUSHARE_TOKEN/TS_TOKEN）
# - 也兼容 [tushare] token 明文配置，但不建议提交真实 token
_CLI_TS_TOKENS: list[str] = []


def _resolve_ts_tokens() -> list[str]:
    tokens = list(_CLI_TS_TOKENS) or _parse_tokens(getattr(_TUSHARE_CONFIG, "token", ""))
    seen: set[str] = set()
    return [token for token in tokens if token and (token not in seen and not seen.add(token))]


TS_TOKENS = _resolve_ts_tokens()
# MySQL 连接参数
MYSQL_HOST = _MYSQL_CONFIG.host  # MySQL 主机
MYSQL_PORT = int(_MYSQL_CONFIG.port)  # MySQL 端口
MYSQL_USER = _MYSQL_CONFIG.user  # MySQL 用户名
MYSQL_PWD = _MYSQL_CONFIG.password  # MySQL 密码
MYSQL_CHARSET = _MYSQL_CONFIG.charset or "utf8mb4"
MYSQL_STOCK_DB = _MYSQL_CONFIG.stock_db
MYSQL_INDEX_DB = _MYSQL_CONFIG.index_db
MYSQL_ETF_DB = os.getenv("MYSQL_ETF_DB", getattr(_MYSQL_CONFIG, "etf_db", "etf_data"))

# TuShare 拉取与并发控制
TS_MAX_ROWS = int(os.getenv("TS_MAX_ROWS", "6000"))  # TuShare 单次返回行数上限（触顶则拆分区间）
# 扩展接口（非主行情）部分 endpoint 单次仅返回约 2000 行；该阈值用于触发拆分区间拉取
TS_MAX_ROWS_EXT = int(os.getenv("TS_MAX_ROWS_EXT", "2000"))
API_MAX_CONCURRENCY = int(os.getenv("API_MAX_CONCURRENCY", "24"))  # 全局最大并发（所有 token 合计）
API_MAX_CONCURRENCY_PER_TOKEN = int(
    os.getenv("API_MAX_CONCURRENCY_PER_TOKEN", str(max(1, API_MAX_CONCURRENCY // max(1, len(TS_TOKENS)))))
)
# 被限流后 token 冷却时间（秒）
TS_RATE_LIMIT_COOLDOWN = int(os.getenv("TS_RATE_LIMIT_COOLDOWN", "60"))
# 打印每次 TuShare 调用的接口、字段、代码和日期区间
LOG_TUSHARE_CALLS = os.getenv("LOG_TUSHARE_CALLS", "0") in ("1", "true", "True", "YES", "yes")
# 默认将空 DataFrame 视为有效响应；否则 optional endpoint 空结果会被重复请求，显著拖慢全市场更新
TS_RETRY_EMPTY_RESPONSE = os.getenv("TS_RETRY_EMPTY_RESPONSE", "0") in ("1", "true", "True", "YES", "yes")
PRO_BAR_ADJ = os.getenv("PRO_BAR_ADJ", "").strip()

# 写库与连接池
BATCH_SIZE = int(os.getenv("BATCH_SIZE", "12000"))  # executemany 分批大小
DB_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "8"))  # 每个库的连接池大小
DB_POOL_GET_TIMEOUT = float(os.getenv("DB_POOL_GET_TIMEOUT", "30"))  # 获取连接最长等待秒数
DB_CONNECT_TIMEOUT = float(os.getenv("DB_CONNECT_TIMEOUT", "5"))  # 建立 MySQL 连接最长等待秒数
ONLY_UPDATE_MISSING = os.getenv("ONLY_UPDATE_MISSING", "0") in (
    "1",
    "true",
    "True",
    "YES",
    "yes",
)  # 仅补空值（不覆盖已有值）
CHECK_MISSING_GAPS = os.getenv("CHECK_MISSING_GAPS", "1") in (
    "1",
    "true",
    "True",
    "YES",
    "yes",
)  # 更新前检测库内缺失交易日
FILL_EMPTY_DAILY = os.getenv("FILL_EMPTY_DAILY", "1") in (
    "1",
    "true",
    "True",
    "YES",
    "yes",
)  # 将主行情关键列为空的已有日期纳入回补
DAILY_REQUIRED_COLS = tuple(_parse_tokens(os.getenv("DAILY_REQUIRED_COLS"))) or (
    "open",
    "high",
    "low",
    "close",
    "pre_close",
    "volume",
    "amount",
)
MISSING_SCAN_MAX_DAYS = int(os.getenv("MISSING_SCAN_MAX_DAYS", "0"))  # 0=按用户区间全扫描；>0=仅扫描最近N天
MISSING_LOG_LIMIT = int(os.getenv("MISSING_LOG_LIMIT", "12"))  # 日志中最多展示多少个缺失日期
TRADE_CAL_EXCHANGE = os.getenv("TRADE_CAL_EXCHANGE", "SSE")  # 交易日历交易所

# TuShare 拉取区间拆分深度（防止触发 TS_MAX_ROWS）
TS_RANGE_MAX_DEPTH = int(os.getenv("TS_RANGE_MAX_DEPTH", "10"))
# 仅拉取，不写入 MySQL（用于调试/测试）
DRY_RUN = os.getenv("DRY_RUN", "0") in ("1", "true", "True", "YES", "yes")

# 分步骤写库的重试次数/退避基准（秒）
STEP_RETRY_TIMES = int(os.getenv("STEP_RETRY_TIMES", "3"))
STEP_RETRY_DELAY = float(os.getenv("STEP_RETRY_DELAY", "2.0"))

_TS_POOL: _TsTokenPool | None = None


_CLIENT_RUNTIME: _client.ClientRuntime | None = None


def _client_settings() -> _client.ClientSettings:
    return _client.ClientSettings(
        tokens=tuple(_resolve_ts_tokens()),
        per_token_concurrency=int(API_MAX_CONCURRENCY_PER_TOKEN),
        cooldown_seconds=int(TS_RATE_LIMIT_COOLDOWN),
        retry_empty_response=bool(TS_RETRY_EMPTY_RESPONSE),
        max_rows=int(TS_MAX_ROWS),
        range_max_depth=int(TS_RANGE_MAX_DEPTH),
        log_calls=bool(LOG_TUSHARE_CALLS),
    )


def _client_pool_factory(
    tokens: tuple[str, ...], per_token_concurrency: int, cooldown_seconds: int
) -> _client.TokenPool:
    return _client.TokenPool(
        tokens,
        per_token_concurrency,
        cooldown_seconds,
        client_factory=lambda token: create_tushare_client(token),
        redact_error=lambda error, *, token="": redact_tushare_error(error, token=token),
        ts_module=ts,
    )


def _client_runtime() -> _client.ClientRuntime:
    global _CLIENT_RUNTIME
    if _CLIENT_RUNTIME is None:
        _CLIENT_RUNTIME = _client.ClientRuntime(
            settings_provider=_client_settings,
            logger=lambda message: _log(message),
            client_factory=lambda token: create_tushare_client(token),
            redact_error=lambda error, *, token="": redact_tushare_error(error, token=token),
            ts_module=ts,
            pool_factory=_client_pool_factory,
        )
    return _CLIENT_RUNTIME


def _sync_client_state(pool: _client.TokenPool | None) -> None:
    global TS_TOKENS, _TS_POOL
    if pool is None:
        return
    TS_TOKENS = list(pool.tokens)
    _TS_POOL = pool


def _ensure_tushare_runtime() -> _client.TokenPool:
    """Initialize or refresh the explicit client runtime on demand."""
    runtime = _client_runtime()
    if _TS_POOL is None:
        runtime.reset()
    pool = runtime.ensure_pool()
    _sync_client_state(pool)
    return pool


# =========================
# -------------------------
# 工具函数
# -------------------------
safe_table_name = _storage.safe_table_name


def get_db_name(symbol_type: str) -> str:
    symbol_type = symbol_type.lower()
    if symbol_type == "stock":
        return MYSQL_STOCK_DB
    if symbol_type == "index":
        return MYSQL_INDEX_DB
    if symbol_type == "etf":
        return MYSQL_ETF_DB
    raise ValueError("symbol_type 必须是 'stock'、'index' 或 'etf'")


# 缓存：ts_code -> name/industry（延迟加载，减少重复查询）
_NAME_MAPS = {"stock": {}, "index": {}, "etf": {}}
_INDUSTRY_MAPS = {"stock": {}, "index": {}, "etf": {}}
_SYMBOL_META_WARMED = {"stock": False, "index": False, "etf": False}
_SYMBOL_META_LOCKS = {k: Lock() for k in _NAME_MAPS}
_TRADE_CAL_CACHE: dict[tuple[str, str, str], tuple[dt.date, ...]] = {}
_TRADE_CAL_LOCK = Lock()
ETF_BASIC_FIELDS = "ts_code,extname,index_code,index_name,exchange,mgr_name"


def _normalize_etf_basic_df(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return df
    df = df.copy()
    if "name" not in df.columns and "extname" in df.columns:
        df["name"] = df["extname"]
    return df


def _apply_symbol_meta(symbol_type: str, df: pd.DataFrame, mark_warm: bool = False):
    symbol_type = symbol_type.lower()
    if df is None or df.empty or "ts_code" not in df.columns:
        return
    meta_df = df.dropna(subset=["ts_code"]).copy()
    if meta_df.empty:
        return
    meta_df["ts_code"] = meta_df["ts_code"].astype(str)
    if "name" in meta_df.columns:
        name_series = meta_df.set_index("ts_code")["name"]
        _NAME_MAPS[symbol_type].update(
            {str(k): str(v) for k, v in name_series.items() if pd.notna(v) and str(v).strip()}
        )
    if "industry" in meta_df.columns:
        industry_series = meta_df.set_index("ts_code")["industry"]
        _INDUSTRY_MAPS[symbol_type].update(
            {str(k): str(v).strip() for k, v in industry_series.items() if pd.notna(v) and str(v).strip()}
        )
    if mark_warm:
        _SYMBOL_META_WARMED[symbol_type] = True


def _warm_symbol_meta(symbol_type: str):
    symbol_type = symbol_type.lower()
    if _SYMBOL_META_WARMED.get(symbol_type):
        return
    lock = _SYMBOL_META_LOCKS.get(symbol_type)
    if lock is None:
        return
    with lock:
        if _SYMBOL_META_WARMED.get(symbol_type):
            return
        if symbol_type == "stock":
            df = ts_call(
                "stock_basic", exchange="", list_status="L", fields="ts_code,symbol,name,area,industry,list_date"
            )
        elif symbol_type == "index":
            df = ts_call("index_basic", fields="ts_code,name")
        elif symbol_type == "etf":
            df = _normalize_etf_basic_df(ts_call("etf_basic", list_status="L", fields=ETF_BASIC_FIELDS))
        else:
            return
        _apply_symbol_meta(symbol_type, df, mark_warm=True)


_is_pro_bar_fn = _client.is_pro_bar_fn
_ts_api_name = _client.ts_api_name
_format_ts_fields = _client.format_ts_fields
_format_ts_call_context = _client.format_ts_call_context
_split_date_range_by_year = _client.split_date_range_by_year
_merge_ts_frames = _client.merge_frames


def _log_ts_call(api_name: str, kwargs: dict, attempt: int) -> None:
    _client_runtime()._log_call(_client_settings(), api_name, kwargs, attempt)


def ts_call(fn, **kwargs) -> pd.DataFrame:
    _ensure_tushare_runtime()
    runtime = _client_runtime()
    result = runtime.call(fn, **kwargs)
    _sync_client_state(runtime.pool)
    return result


def _ts_call_range_safe(fn, start_date: str, end_date: str, depth: int, max_rows: int, **kwargs) -> pd.DataFrame:
    return _client_runtime()._call_range_safe(fn, start_date, end_date, int(depth), int(max_rows), kwargs)


def ts_call_range(fn, start_date: str, end_date: str, max_rows: int | None = None, **kwargs) -> pd.DataFrame:
    """Fetch a bounded TuShare interval, recursively splitting full responses."""
    return _client_runtime().call_range(fn, start_date, end_date, max_rows=max_rows, **kwargs)


def _format_date_list(dates: list[dt.date], limit: int = MISSING_LOG_LIMIT) -> str:
    if not dates:
        return "-"
    shown = ", ".join(d.strftime("%Y-%m-%d") for d in dates[: max(1, int(limit))])
    rest = len(dates) - max(1, int(limit))
    if rest > 0:
        shown += f" ... (+{rest})"
    return shown


def get_open_trade_dates(start_date: str, end_date: str, exchange: str = TRADE_CAL_EXCHANGE) -> list[dt.date]:
    key = (exchange, start_date, end_date)
    with _TRADE_CAL_LOCK:
        cached = _TRADE_CAL_CACHE.get(key)
    if cached is not None:
        return list(cached)

    df_cal = ts_call_range(
        "trade_cal", start_date=start_date, end_date=end_date, exchange=exchange, fields="cal_date,is_open"
    )
    if df_cal is None or df_cal.empty or "cal_date" not in df_cal.columns:
        with _TRADE_CAL_LOCK:
            _TRADE_CAL_CACHE[key] = tuple()
        return []

    df_cal = df_cal.copy()
    df_cal["cal_date"] = pd.to_datetime(df_cal["cal_date"], format="%Y%m%d", errors="coerce").dt.date
    df_cal = df_cal.dropna(subset=["cal_date"])
    if "is_open" in df_cal.columns:
        df_cal["is_open"] = pd.to_numeric(df_cal["is_open"], errors="coerce").fillna(0).astype(int)
        df_cal = df_cal[df_cal["is_open"] == 1]

    dates = tuple(sorted({d for d in df_cal["cal_date"].tolist() if isinstance(d, dt.date)}))
    with _TRADE_CAL_LOCK:
        _TRADE_CAL_CACHE[key] = dates
    return list(dates)


_DECIMAL_RE = _storage.DECIMAL_RE
_TABLE_SCHEMA_CACHE = _storage.TABLE_SCHEMA_CACHE
_base_sql_type = _storage.base_sql_type
_need_type_upgrade = _storage.need_type_upgrade
compose_upsert_sql = _storage.compose_upsert_sql
df_to_db_values = _storage.df_to_db_values
dtype_for = _storage.dtype_for


def ensure_table_and_columns(conn, db_name: str, table: str, save_cols: list[str], *, schema_cache=None):
    return _storage.ensure_table_and_columns(
        conn, db_name, table, save_cols, schema_cache=_TABLE_SCHEMA_CACHE if schema_cache is None else schema_cache
    )


def run_step(
    symbol_code: str,
    step_name: str,
    fn,
    retries: int = STEP_RETRY_TIMES,
    delay: float = STEP_RETRY_DELAY,
    required: bool = False,
):
    last_err: Exception | None = None
    for i in range(1, max(1, int(retries)) + 1):
        try:
            return fn()
        except Exception as e:
            last_err = e
            wait = float(delay) * i
            _log(f"[{symbol_code}] {step_name} 第{i}次失败：{e}，{wait:.1f}s后重试")
            time.sleep(wait)
    msg = f"[{symbol_code}] {step_name} 重试{retries}次仍失败"
    if required:
        raise RuntimeError(msg) from last_err
    _log(msg + "，跳过")
    return None


def _storage_settings(*, only_update_missing: bool | None = None) -> _storage.StorageSettings:
    return _storage.StorageSettings(
        mysql_host=str(MYSQL_HOST),
        mysql_port=int(MYSQL_PORT),
        mysql_user=str(MYSQL_USER),
        mysql_password=str(MYSQL_PWD or ""),
        mysql_charset=str(MYSQL_CHARSET),
        db_pool_get_timeout=float(DB_POOL_GET_TIMEOUT),
        db_connect_timeout=float(DB_CONNECT_TIMEOUT),
        batch_size=int(BATCH_SIZE),
        only_update_missing=(bool(ONLY_UPDATE_MISSING) if only_update_missing is None else bool(only_update_missing)),
        dry_run=bool(DRY_RUN),
    )


def _storage_connect(**kwargs):
    """Resolve the entrypoint's patchable connector at call time."""
    return connect(**kwargs)


DB_POOLS = _storage.ConnectionPools(
    pool_size=DB_POOL_SIZE, settings_provider=_storage_settings, connect_fn=_storage_connect
)


def write_df_to_mysql(
    symbol_code: str,
    db_name: str,
    table: str,
    df: pd.DataFrame,
    cols: list[str],
    only_update_missing: bool | None = None,
) -> int:
    return _storage.write_df_to_mysql(
        symbol_code,
        db_name,
        table,
        df,
        cols,
        settings=_storage_settings(only_update_missing=only_update_missing),
        db_pools=DB_POOLS,
        schema_cache=_TABLE_SCHEMA_CACHE,
        logger=_log,
        ensure_schema=ensure_table_and_columns,
        sql_builder=compose_upsert_sql,
        values_builder=df_to_db_values,
        chunker=chunk_iter,
    )


def assert_mysql_available(db_names):
    return _storage.assert_mysql_available(db_names, settings=_storage_settings(), connect_fn=_storage_connect)


def preflight_mysql_for_symbol_types(symbol_types):
    if DRY_RUN:
        return
    db_names = []
    for symbol_type in symbol_types:
        try:
            db_names.append(get_db_name(str(symbol_type).lower()))
        except Exception:
            pass
    assert_mysql_available(db_names)


def prepare_bar_df(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    if "trade_date" not in df.columns:
        return pd.DataFrame()

    df = df.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"], format="%Y%m%d", errors="coerce")
    df = df.dropna(subset=["trade_date"])
    df["trade_date"] = df["trade_date"].dt.normalize()
    df = df.sort_values("trade_date").drop_duplicates(subset=["trade_date"], keep="last")

    for c in ("open", "high", "low", "close", "pre_close", "change", "pct_chg", "vol", "amount"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    return df


@dataclass
class UpdateContext:
    symbol_code: str
    start_date: str
    end_date: str
    symbol_type: str
    db_name: str
    table: str
    end_ts: pd.Timestamp
    week_freq: str = "W-FRI"
    gap_info: dict | None = None


def _gap_runtime() -> _gaps.GapRuntime:
    return _gaps.GapRuntime(
        check_missing_gaps=CHECK_MISSING_GAPS,
        missing_scan_max_days=MISSING_SCAN_MAX_DAYS,
        trade_cal_exchange=TRADE_CAL_EXCHANGE,
        read_existing_trade_dates=partial(_storage.read_existing_trade_dates, logger=_log),
        get_open_trade_dates=get_open_trade_dates,
        read_empty_daily_dates=partial(
            _storage.read_empty_daily_dates,
            fill_empty_daily=FILL_EMPTY_DAILY,
            required_columns=DAILY_REQUIRED_COLS,
            logger=_log,
        ),
        get_suspended_trade_dates=get_suspended_trade_dates,
        db_pools=DB_POOLS,
        get_effective_start_date=_storage.get_effective_start_date,
        log_gap_info=_log_gap_info,
        format_date_list=_format_date_list,
        log=_log,
        dry_run=DRY_RUN,
    )


def inspect_missing_trade_dates(
    conn,
    db_name: str,
    table: str,
    ts_code: str,
    symbol_type: str,
    user_start: str,
    end_date: str,
    latest_dt: dt.date | None,
) -> dict[str, Any]:
    return _gaps.inspect_missing_trade_dates(
        conn, db_name, table, ts_code, symbol_type, user_start, end_date, latest_dt, runtime=_gap_runtime()
    )


def merge_on_trade_date(left: pd.DataFrame, right: pd.DataFrame) -> pd.DataFrame:
    if right is None or right.empty:
        return left
    if left is None or left.empty:
        return right
    if "trade_date" not in left.columns or "trade_date" not in right.columns:
        return left

    right = right.copy()
    dup_cols = [c for c in right.columns if c != "trade_date" and c in left.columns]
    if dup_cols:
        right = right.drop(columns=dup_cols)
    return pd.merge(left, right, on="trade_date", how="left")


def chunk_iter(seq, size: int):
    for i in range(0, len(seq), size):
        yield seq[i : i + size]


def get_stock_list():
    df = ts_call("stock_basic", exchange="", list_status="L", fields="ts_code,symbol,name,area,industry,list_date")
    if df is None or df.empty:
        return []
    _apply_symbol_meta("stock", df, mark_warm=True)
    df = df.dropna(subset=["ts_code"]).copy()
    df["ts_code"] = df["ts_code"].astype(str)
    return df["ts_code"].tolist()


def get_etf_list():
    df = _normalize_etf_basic_df(ts_call("etf_basic", list_status="L", fields=ETF_BASIC_FIELDS))
    if df is None or df.empty:
        return []
    _apply_symbol_meta("etf", df, mark_warm=True)
    df = df.dropna(subset=["ts_code"]).copy()
    df["ts_code"] = df["ts_code"].astype(str)
    return df["ts_code"].tolist()


def get_index_list():
    df = ts_call("index_basic", fields="ts_code,name")
    if df is None or df.empty:
        return []
    _apply_symbol_meta("index", df, mark_warm=True)
    df = df.dropna(subset=["ts_code"]).copy()
    df["ts_code"] = df["ts_code"].astype(str)
    return df["ts_code"].tolist()


def _empty_gap_info() -> dict:
    return {
        "scan_start": None,
        "scan_end": None,
        "expected_count": 0,
        "existing_count": 0,
        "missing_dates": [],
        "empty_daily_dates": [],
        "suspended_dates": [],
    }


def _asset_for_symbol_type(symbol_type: str) -> str:
    return "E" if symbol_type == "stock" else ("I" if symbol_type == "index" else "FD")


def _create_update_context(
    symbol_code: str, start_date: str, end_date: str, symbol_type: str, week_freq: str
) -> UpdateContext:
    symbol_type = str(symbol_type).lower()
    if symbol_type not in ("stock", "index", "etf"):
        raise ValueError("symbol_type 必须是 'stock'、'index' 或 'etf'")

    end_ts = pd.to_datetime(end_date, format="%Y%m%d", errors="coerce")
    if pd.isna(end_ts):
        raise ValueError(f"end_date 无法解析：{end_date}")

    return UpdateContext(
        symbol_code=str(symbol_code).strip(),
        start_date=str(start_date).strip(),
        end_date=str(end_date).strip(),
        symbol_type=symbol_type,
        db_name=get_db_name(symbol_type),
        table=safe_table_name(str(symbol_code).strip()),
        end_ts=end_ts.normalize(),
        week_freq=week_freq,
        gap_info=_empty_gap_info(),
    )


def _log_gap_info(symbol_code: str, gap_info: dict):
    gap_dates = gap_info.get("missing_dates") or []
    if gap_dates:
        _log(
            f"[{symbol_code}] 缺口扫描 {gap_info['scan_start']:%Y-%m-%d}~{gap_info['scan_end']:%Y-%m-%d}："
            f"交易日 {gap_info['expected_count']}，库内 {gap_info['existing_count']}，"
            f"需回补 {len(gap_dates)} 个 -> {_format_date_list(gap_dates)}"
        )
    empty_daily_dates = gap_info.get("empty_daily_dates") or []
    if empty_daily_dates:
        _log(
            f"[{symbol_code}] 发现主行情空值 {len(empty_daily_dates)} 个交易日 -> "
            f"{_format_date_list(empty_daily_dates)}"
        )
    suspended_dates = gap_info.get("suspended_dates") or []
    if suspended_dates:
        _log(f"[{symbol_code}] 缺口中有 {len(suspended_dates)} 个停牌日已排除：{_format_date_list(suspended_dates)}")


def _prepare_update_context(ctx: UpdateContext) -> UpdateContext | None:
    return _gaps.prepare_update_context(ctx, runtime=_gap_runtime())


def _fetch_main_daily(ctx: UpdateContext) -> pd.DataFrame:
    kwargs = {
        "ts_code": ctx.symbol_code,
        "start_date": ctx.start_date,
        "end_date": ctx.end_date,
        "freq": "D",
        "asset": _asset_for_symbol_type(ctx.symbol_type),
    }
    if PRO_BAR_ADJ:
        kwargs["adj"] = PRO_BAR_ADJ

    df_daily = prepare_bar_df(ts_call_range(ts.pro_bar, **kwargs))
    if df_daily.empty:
        return df_daily

    start_ts = pd.to_datetime(ctx.start_date, format="%Y%m%d", errors="coerce")
    if pd.notna(start_ts):
        df_daily = df_daily[df_daily["trade_date"] >= start_ts.normalize()]
    return df_daily[df_daily["trade_date"] <= ctx.end_ts]


def _attach_symbol_meta(ctx: UpdateContext, df_daily: pd.DataFrame) -> pd.DataFrame:
    _warm_symbol_meta(ctx.symbol_type)
    df_daily = df_daily.rename(columns={"vol": "volume"}).copy()
    df_daily["name"] = _NAME_MAPS.get(ctx.symbol_type, {}).get(ctx.symbol_code, "未知")
    df_daily["industry"] = _INDUSTRY_MAPS.get(ctx.symbol_type, {}).get(ctx.symbol_code)
    df_daily["ts_code"] = ctx.symbol_code
    return df_daily


def _write_main_daily(ctx: UpdateContext, df_daily: pd.DataFrame) -> int:
    base_cols = [
        "ts_code",
        "name",
        "trade_date",
        "industry",
        "open",
        "high",
        "low",
        "close",
        "pre_close",
        "change",
        "pct_chg",
        "volume",
        "amount",
    ]
    rows = run_step(
        ctx.symbol_code,
        "主行情写库",
        lambda: write_df_to_mysql(ctx.symbol_code, ctx.db_name, ctx.table, df_daily, base_cols),
        required=True,
    )
    _log(f"[{ctx.symbol_code}] 主行情更新完成，共 {rows} 条")
    return int(rows or 0)


def _verify_gap_backfill(ctx: UpdateContext) -> None:
    _gaps.verify_gap_backfill(ctx, runtime=_gap_runtime())


def fetch_and_write_extended_data(ctx: UpdateContext, base_dates: pd.DataFrame, spec: _client.ExtendedDataSpec) -> int:
    df_api = normalize_trade_date_df(
        ts_call_range(
            spec.api_name,
            ts_code=ctx.symbol_code,
            start_date=ctx.start_date,
            end_date=ctx.end_date,
            max_rows=TS_MAX_ROWS_EXT,
            fields=spec.fields,
        )
    )
    if df_api.empty:
        if spec.fail_on_empty:
            raise RuntimeError(f"{spec.name} 返回空")
        return 0

    df_out = merge_on_trade_date(base_dates, df_api)
    df_out["ts_code"] = ctx.symbol_code
    return write_df_to_mysql(ctx.symbol_code, ctx.db_name, ctx.table, df_out, list(spec.columns))


def _update_stock_extended_columns(ctx: UpdateContext, df_daily: pd.DataFrame):
    base_dates = df_daily[["trade_date"]].copy()
    for spec in _client.stock_extended_specs():
        run_step(
            ctx.symbol_code,
            f"{spec.name} 写库",
            lambda spec=spec: fetch_and_write_extended_data(ctx, base_dates, spec),
            required=spec.required,
        )


def update_database(symbol_code, start_date, end_date, symbol_type="stock", week_freq="W-FRI", align_periods=True):
    """
    更新单只标的的数据到 MySQL：
    1) 先更新 df_daily（主行情底表，仅写 TuShare 原始日线列）
    2) 底表写入成功后，再按接口顺序补充其它日频列（每步带重试）
    """
    ctx = _create_update_context(symbol_code, start_date, end_date, symbol_type, week_freq)
    prepared = _prepare_update_context(ctx)
    if prepared is None:
        return
    ctx = prepared

    df_daily = _fetch_main_daily(ctx)
    if df_daily is None or df_daily.empty:
        _log(f"[{symbol_code}] 主行情为空")
        return

    df_daily = _attach_symbol_meta(ctx, df_daily)
    _write_main_daily(ctx, df_daily)
    _verify_gap_backfill(ctx)

    if ctx.symbol_type == "stock":
        _update_stock_extended_columns(ctx, df_daily)


def update_with_retry(code, retries, start_date, end_date, symbol_type, week_freq="W-FRI"):
    """带重试机制的更新封装"""
    for i in range(1, retries + 1):
        try:
            update_database(code, start_date, end_date, symbol_type, week_freq=week_freq, align_periods=True)
            return None
        except Exception as e:
            _log(f"[{code}] 第{i}次失败：{e}，{5 * i}s后重试")
            time.sleep(5 * i)
    return code


def main(
    start_date,
    end_date,
    update_stock=True,
    update_index=False,
    update_etf=False,
    week_freq="W-FRI",
    max_workers: int | None = None,
    code_lists: dict[str, list[str]] | None = None,
):
    """
    主入口：并行更新所选标的类型，并显示进度条。
    """
    worker_limit = API_MAX_CONCURRENCY if max_workers is None else int(max_workers)
    requested_types = list(code_lists.keys()) if code_lists is not None else []
    if code_lists is None:
        if update_stock:
            requested_types.append("stock")
        if update_index:
            requested_types.append("index")
        if update_etf:
            requested_types.append("etf")
    preflight_mysql_for_symbol_types(requested_types)

    if CHECK_MISSING_GAPS:
        cal_dates = get_open_trade_dates(start_date, end_date, exchange=TRADE_CAL_EXCHANGE)
        if cal_dates:
            _log(
                f"[trade_cal] 已缓存 {start_date}~{end_date} 交易日历，"
                f"共 {len(cal_dates)} 个交易日（exchange={TRADE_CAL_EXCHANGE}）"
            )
        else:
            _log(f"[trade_cal] {start_date}~{end_date} 交易日历为空，本轮将退化为仅按最新日期做增量更新")
    lists = {} if code_lists is None else {k: list(v) for k, v in code_lists.items()}
    if code_lists is None:
        if update_stock:
            lists["stock"] = get_stock_list()
        if update_index:
            # lists['index'] = get_index_list()
            lists["index"] = ["000001.SH", "000300.SH", "000905.SH", "399001.SZ", "399006.SZ"]
        if update_etf:
            lists["etf"] = get_etf_list()
    for symbol_type, codes in lists.items():
        total = len(codes)
        if not total:
            _log(f"\n{symbol_type}: 无代码，跳过")
            continue

        _warm_symbol_meta(symbol_type)
        effective_workers = _effective_max_workers(worker_limit, total)
        if effective_workers != max(1, worker_limit):
            _log(
                f"{symbol_type}: max_workers={worker_limit} 已收敛到 {effective_workers} "
                f"（任务数={total}，API_MAX_CONCURRENCY={API_MAX_CONCURRENCY}）"
            )

        _log(f"\n开始更新 {symbol_type} 数据，总数：{total}")

        with tqdm(total=total, desc=f"{symbol_type} 更新中", unit="stk", dynamic_ncols=True, leave=True) as pbar:
            pbar_lock = Lock()

            def _one(code):
                res = update_with_retry(code, 3, start_date, end_date, symbol_type, week_freq)
                with pbar_lock:
                    pbar.update(1)
                return res

            results = _joblib_parallel(n_jobs=effective_workers, tasks=[delayed(_one)(code) for code in codes])
            failed = [c for c in results if c]

        # 对失败的再重试一次（也显示进度）
        if failed:
            _log(f"{symbol_type}: 以下标的更新失败，正在重试（{len(failed)}）")
            with tqdm(
                total=len(failed), desc=f"{symbol_type} 失败重试", unit="stk", dynamic_ncols=True, leave=True
            ) as pbar2:
                pbar2_lock = Lock()

                def _one_retry(code):
                    res = update_with_retry(code, 2, start_date, end_date, symbol_type, week_freq)
                    with pbar2_lock:
                        pbar2.update(1)
                    return res

                retry_results = _joblib_parallel(
                    n_jobs=effective_workers, tasks=[delayed(_one_retry)(code) for code in failed]
                )
                still_failed = [c for c in retry_results if c]

            if still_failed:
                _log(f"{symbol_type}: 仍失败（{len(still_failed)}）-> 请手动排查：{still_failed}")
                _log(still_failed)
            else:
                _log(f"{symbol_type}: 重试后全部成功 OK")
        else:
            _log(f"{symbol_type}: OK 全部成功")


def _parse_yyyymmdd(s: str) -> str:
    s = str(s).strip()
    if not re.fullmatch(r"\d{8}", s):
        raise argparse.ArgumentTypeError("日期格式必须为 YYYYMMDD")
    return s


def _dedupe_cli_tokens(values: list[str]) -> list[str]:
    tokens: list[str] = []
    for value in values:
        tokens.extend(_parse_tokens(value))
    seen: set[str] = set()
    deduped: list[str] = []
    for token in tokens:
        if token and token not in seen:
            seen.add(token)
            deduped.append(token)
    return deduped


def _read_required_env_secret(env_name: str | None, option_name: str) -> str:
    name = str(env_name or "").strip()
    if not name:
        raise ValueError(f"{option_name} 需要指定环境变量名")
    value = os.environ.get(name)
    if value is None or value == "":
        raise ValueError(f"{option_name} 指定的环境变量 {name} 未设置或为空")
    return value


def _apply_cli_runtime_overrides(args: argparse.Namespace) -> None:
    global MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PWD, MYSQL_CHARSET
    global MYSQL_STOCK_DB, MYSQL_INDEX_DB, MYSQL_ETF_DB, _CLI_TS_TOKENS, TS_TOKENS, _TS_POOL

    mysql_host = str(args.mysql_host).strip() if args.mysql_host else MYSQL_HOST
    mysql_port = int(args.mysql_port) if args.mysql_port is not None else MYSQL_PORT
    mysql_user = str(args.mysql_user).strip() if args.mysql_user else MYSQL_USER
    mysql_charset = str(args.mysql_charset).strip() if args.mysql_charset else MYSQL_CHARSET
    stock_db = str(args.mysql_stock_db).strip() if args.mysql_stock_db else MYSQL_STOCK_DB
    index_db = str(args.mysql_index_db).strip() if args.mysql_index_db else MYSQL_INDEX_DB
    etf_db = str(args.mysql_etf_db).strip() if args.mysql_etf_db else MYSQL_ETF_DB
    mysql_password = MYSQL_PWD
    if args.mysql_password is not None:
        mysql_password = str(args.mysql_password)
    elif args.mysql_password_env:
        mysql_password = _read_required_env_secret(args.mysql_password_env, "--mysql-password-env")
    elif args.mysql_password_prompt:
        mysql_password = getpass.getpass("MySQL password: ")

    token_values: list[str] | None = None
    if args.tushare_tokens is not None:
        token_values = [str(value) for value in args.tushare_tokens]
    elif args.tushare_token_env:
        token_values = [_read_required_env_secret(args.tushare_token_env, "--tushare-token-env")]
    elif args.tushare_token_prompt:
        token_values = [getpass.getpass("TuShare token: ")]
    tokens = None if token_values is None else _dedupe_cli_tokens(token_values)
    if tokens is not None and not tokens:
        raise ValueError("TuShare token 为空")

    MYSQL_HOST, MYSQL_PORT, MYSQL_USER = mysql_host, mysql_port, mysql_user
    MYSQL_PWD, MYSQL_CHARSET = mysql_password, mysql_charset
    MYSQL_STOCK_DB, MYSQL_INDEX_DB, MYSQL_ETF_DB = stock_db, index_db, etf_db
    if tokens is not None:
        _CLI_TS_TOKENS, TS_TOKENS, _TS_POOL = tokens, tokens, None


def cli_main(argv: list[str] | None = None) -> int:
    """
    命令行入口：优先用于测试/小批量更新。
    - 不传 `--codes` 时：按 stock/index/etf 列表更新（同 main）。
    - 传 `--codes` 时：只更新指定代码（需配合 `--symbol-type`）。
    """
    global DRY_RUN

    p = argparse.ArgumentParser(prog="新版更新数据库.py")
    p.add_argument("--start-date", type=_parse_yyyymmdd, required=True, help="起始日期 YYYYMMDD")
    p.add_argument("--end-date", type=_parse_yyyymmdd, required=True, help="结束日期 YYYYMMDD")
    p.add_argument("--week-freq", default="W-FRI", help="周频对齐方式（默认 W-FRI）")
    p.add_argument(
        "--max-workers",
        type=int,
        default=API_MAX_CONCURRENCY,
        help=(f"并发线程数（默认 {API_MAX_CONCURRENCY}，实际不会超过 API_MAX_CONCURRENCY）"),
    )
    p.add_argument("--dry-run", action="store_true", help="只拉取，不写 MySQL（也跳过读库判断）")

    g = p.add_mutually_exclusive_group()
    g.add_argument("--stock", action="store_true", help="更新股票（全量）")
    g.add_argument("--index", action="store_true", help="更新指数（全量/示例列表）")
    g.add_argument("--etf", action="store_true", help="更新ETF（全量）")

    p.add_argument("--codes", nargs="*", default=None, help="仅更新指定 ts_code 列表（覆盖全量列表）")
    p.add_argument(
        "--symbol-type", choices=["stock", "index", "etf"], default="stock", help="--codes 的标的类型（默认 stock）"
    )

    mysql_group = p.add_argument_group("MySQL 运行时覆盖")
    mysql_group.add_argument("--mysql-host", help="MySQL 主机（覆盖配置文件）")
    mysql_group.add_argument("--mysql-port", type=int, help="MySQL 端口（覆盖配置文件）")
    mysql_group.add_argument("--mysql-user", help="MySQL 用户名（覆盖配置文件）")
    mysql_group.add_argument("--mysql-password", help="MySQL 密码（仅本次运行使用）")
    mysql_group.add_argument("--mysql-password-env", help="从指定环境变量读取 MySQL 密码")
    mysql_group.add_argument("--mysql-password-prompt", action="store_true", help="启动后交互式输入 MySQL 密码")
    mysql_group.add_argument("--mysql-charset", help="MySQL 字符集（覆盖配置文件）")
    mysql_group.add_argument("--mysql-stock-db", help="股票库名（覆盖配置文件）")
    mysql_group.add_argument("--mysql-index-db", help="指数库名（覆盖配置文件）")
    mysql_group.add_argument("--mysql-etf-db", help="ETF 库名（覆盖 MYSQL_ETF_DB/默认 etf_data）")

    tushare_group = p.add_argument_group("TuShare 运行时覆盖")
    tushare_group.add_argument(
        "--tushare-token",
        "--ts-token",
        dest="tushare_tokens",
        action="append",
        default=None,
        metavar="TOKEN",
        help="TuShare token；多个 token 可重复传参，或用逗号/空格/分号分隔",
    )
    tushare_group.add_argument("--tushare-token-env", help="从指定环境变量读取 TuShare token")
    tushare_group.add_argument("--tushare-token-prompt", action="store_true", help="启动后交互式输入 TuShare token")

    args = p.parse_args(argv)

    try:
        _apply_cli_runtime_overrides(args)
    except ValueError as exc:
        p.error(str(exc))

    if args.dry_run:
        DRY_RUN = True

    if args.codes:
        code_lists = {args.symbol_type: [str(c).strip() for c in args.codes if c and str(c).strip()]}
        main(
            start_date=args.start_date,
            end_date=args.end_date,
            update_stock=False,
            update_index=False,
            update_etf=False,
            week_freq=args.week_freq,
            max_workers=args.max_workers,
            code_lists=code_lists,
        )
        return 0

    update_stock = True
    update_index = False
    update_etf = False
    if args.stock or args.index or args.etf:
        update_stock = bool(args.stock)
        update_index = bool(args.index)
        update_etf = bool(args.etf)

    main(
        start_date=args.start_date,
        end_date=args.end_date,
        update_stock=update_stock,
        update_index=update_index,
        update_etf=update_etf,
        week_freq=args.week_freq,
        max_workers=args.max_workers,
    )
    return 0


def normalize_trade_date_df(dfx: pd.DataFrame) -> pd.DataFrame:
    """
    将 TuShare “日频风格” DataFrame 规范化：
    - trade_date: YYYYMMDD -> datetime64（归一到 00:00:00）
    - 去重/排序：按 trade_date 取 last
    """
    if dfx is None or dfx.empty or "trade_date" not in dfx.columns:
        return pd.DataFrame()
    dfx = dfx.copy()
    dfx["trade_date"] = pd.to_datetime(dfx["trade_date"], format="%Y%m%d", errors="coerce").dt.normalize()
    dfx = dfx.dropna(subset=["trade_date"])
    dfx = dfx.sort_values("trade_date").drop_duplicates(subset=["trade_date"], keep="last")
    return dfx


def get_suspended_trade_dates(symbol_code: str, start_date: str, end_date: str) -> set[dt.date]:
    df_suspend = normalize_trade_date_df(
        ts_call_range(
            "suspend_d",
            ts_code=symbol_code,
            start_date=start_date,
            end_date=end_date,
            max_rows=TS_MAX_ROWS_EXT,
            fields="trade_date",
        )
    )
    if df_suspend.empty:
        return set()
    return {d.date() for d in df_suspend["trade_date"].tolist() if pd.notna(d)}


if __name__ == "__main__":
    if len(sys.argv) == 1:
        main(
            start_date="19920101",
            end_date="20261231",
            update_stock=True,
            update_index=True,
            update_etf=True,
            week_freq="W-FRI",
            max_workers=API_MAX_CONCURRENCY,
        )
    else:
        raise SystemExit(cli_main())
