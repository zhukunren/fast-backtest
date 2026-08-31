# -*- coding: utf-8 -*-
"""
新版更新脚本（TuShare）

更新顺序（单标的）：
1) 先用 `ts.pro_bar` 更新主行情底表（df_daily：OHLCV/amount 等 TuShare 原始日线列）。
2) 主行情写库成功后，再依次调用其它日频接口补充扩展列（daily_basic/moneyflow/adj_factor/...）。

失败/重试策略：
- 每个 step 独立重试（`STEP_RETRY_TIMES/STEP_RETRY_DELAY`）。
- 主行情 step 为 required：失败会中断该标的更新，并触发外层标的级别重试。
- 扩展列 step：重试耗尽后跳过该 step，继续后续 step；已成功写入的数据保留。
- Upsert 默认不会用 NULL 覆盖旧值（`IFNULL(VALUES(col), col)`），避免“部分接口缺数据”造成回写清空。
"""

import os
import sys
import time
import warnings
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from config import get_config  # noqa: E402
from data.tushare_client import create_tushare_client, redact_tushare_error  # noqa: E402
from tools import update_data_client as _client  # noqa: E402
from tools import update_data_storage as _storage  # noqa: E402
from tools import update_data_runner as _update_runner  # noqa: E402

# 过滤 TuShare 内部的 pandas FutureWarning（fillna method 参数已弃用）
warnings.filterwarnings('ignore', message='Series.fillna with \'method\' is deprecated')
warnings.filterwarnings('ignore', category=FutureWarning, module='tushare')

import pandas as pd
import tushare as ts
try:
    from joblib import Parallel
except Exception as e:
    raise RuntimeError("需要安装 joblib 才能运行并发：pip install joblib") from e
from pymysql import connect
import datetime as dt
# ========= tqdm（进度条）检测与降级 =========
# 是否安装了 tqdm；用于决定日志输出方式（tqdm.write / print）以及是否显示进度条
_HAS_TQDM = True
try:
    from tqdm import tqdm
except Exception:
    _HAS_TQDM = False
    class _DummyTQDM:
        def __init__(self, *args, **kwargs): pass
        def update(self, n=1): pass
        def close(self): pass
        def set_postfix_str(self, s="", refresh=False): pass
        def __enter__(self): return self
        def __exit__(self, exc_type, exc, tb): pass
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
        n_jobs=max(1, int(n_jobs)),
        backend="threading",
        prefer="threads",
        batch_size=1,
        pre_dispatch="n_jobs",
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
MYSQL_HOST = _MYSQL_CONFIG.host       # MySQL 主机
MYSQL_PORT = int(_MYSQL_CONFIG.port)  # MySQL 端口
MYSQL_USER = _MYSQL_CONFIG.user       # MySQL 用户名
MYSQL_PWD = _MYSQL_CONFIG.password    # MySQL 密码
MYSQL_CHARSET = _MYSQL_CONFIG.charset or 'utf8mb4'
MYSQL_STOCK_DB = _MYSQL_CONFIG.stock_db
MYSQL_INDEX_DB = _MYSQL_CONFIG.index_db
MYSQL_ETF_DB = os.getenv("MYSQL_ETF_DB", getattr(_MYSQL_CONFIG, "etf_db", "etf_data"))

# TuShare 拉取与并发控制
TS_MAX_ROWS = int(os.getenv('TS_MAX_ROWS', '6000'))               # TuShare 单次返回行数上限（触顶则拆分区间）
# 扩展接口（非主行情）部分 endpoint 单次仅返回约 2000 行；该阈值用于触发拆分区间拉取
TS_MAX_ROWS_EXT = int(os.getenv("TS_MAX_ROWS_EXT", "2000"))
API_MAX_CONCURRENCY = int(os.getenv('API_MAX_CONCURRENCY', '24')) # 全局最大并发（所有 token 合计）
API_MAX_CONCURRENCY_PER_TOKEN = int(
    os.getenv("API_MAX_CONCURRENCY_PER_TOKEN", str(max(1, API_MAX_CONCURRENCY // max(1, len(TS_TOKENS)))))
)
# 被限流后 token 冷却时间（秒）
TS_RATE_LIMIT_COOLDOWN = int(os.getenv("TS_RATE_LIMIT_COOLDOWN", "60"))
# 打印每次 TuShare 调用的接口、字段、代码和日期区间
LOG_TUSHARE_CALLS = os.getenv('LOG_TUSHARE_CALLS', '0') in ('1', 'true', 'True', 'YES', 'yes')
# 默认将空 DataFrame 视为有效响应；否则 optional endpoint 空结果会被重复请求，显著拖慢全市场更新
TS_RETRY_EMPTY_RESPONSE = os.getenv('TS_RETRY_EMPTY_RESPONSE', '0') in ('1', 'true', 'True', 'YES', 'yes')
PRO_BAR_ADJ = os.getenv("PRO_BAR_ADJ", "").strip()

# 写库与连接池
BATCH_SIZE = int(os.getenv('BATCH_SIZE', '12000'))   # executemany 分批大小
DB_POOL_SIZE = int(os.getenv('DB_POOL_SIZE', '8'))   # 每个库的连接池大小
DB_POOL_GET_TIMEOUT = float(os.getenv('DB_POOL_GET_TIMEOUT', '30'))  # 获取连接最长等待秒数
DB_CONNECT_TIMEOUT = float(os.getenv('DB_CONNECT_TIMEOUT', '5'))      # 建立 MySQL 连接最长等待秒数
ONLY_UPDATE_MISSING = os.getenv('ONLY_UPDATE_MISSING', '0') in ('1', 'true', 'True', 'YES', 'yes')  # 仅补空值（不覆盖已有值）
CHECK_MISSING_GAPS = os.getenv('CHECK_MISSING_GAPS', '1') in ('1', 'true', 'True', 'YES', 'yes')    # 更新前检测库内缺失交易日
FILL_EMPTY_DAILY = os.getenv('FILL_EMPTY_DAILY', '1') in ('1', 'true', 'True', 'YES', 'yes')        # 将主行情关键列为空的已有日期纳入回补
DAILY_REQUIRED_COLS = tuple(_parse_tokens(os.getenv('DAILY_REQUIRED_COLS'))) or (
    'open', 'high', 'low', 'close', 'pre_close', 'volume', 'amount',
)
MISSING_SCAN_MAX_DAYS = int(os.getenv('MISSING_SCAN_MAX_DAYS', '0'))                                 # 0=按用户区间全扫描；>0=仅扫描最近N天
MISSING_LOG_LIMIT = int(os.getenv('MISSING_LOG_LIMIT', '12'))                                        # 日志中最多展示多少个缺失日期
TRADE_CAL_EXCHANGE = os.getenv('TRADE_CAL_EXCHANGE', 'SSE')                                          # 交易日历交易所

# TuShare 拉取区间拆分深度（防止触发 TS_MAX_ROWS）
TS_RANGE_MAX_DEPTH = int(os.getenv('TS_RANGE_MAX_DEPTH', '10'))
# 单标的内是否并发拉取（daily/daily_basic/moneyflow/...）
# 说明：当前已改为“先写主行情，再按接口顺序写扩展列”的串行流程；该开关保留但不再使用
FETCH_PARALLEL_PER_SYMBOL = os.getenv('FETCH_PARALLEL_PER_SYMBOL', '0') in ('1', 'true', 'True', 'YES', 'yes')
# 仅拉取，不写入 MySQL（用于调试/测试）
DRY_RUN = os.getenv('DRY_RUN', '0') in ('1', 'true', 'True', 'YES', 'yes')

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
    tokens: tuple[str, ...],
    per_token_concurrency: int,
    cooldown_seconds: int,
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
    if symbol_type == 'stock':
        return MYSQL_STOCK_DB
    if symbol_type == 'index':
        return MYSQL_INDEX_DB
    if symbol_type == 'etf':
        return MYSQL_ETF_DB
    raise ValueError("symbol_type 必须是 'stock'、'index' 或 'etf'")


# 缓存：ts_code -> name/industry（延迟加载，减少重复查询）
_NAME_MAPS = {'stock': {}, 'index': {}, 'etf': {}}
_INDUSTRY_MAPS = {'stock': {}, 'index': {}, 'etf': {}}
_SYMBOL_META_WARMED = {'stock': False, 'index': False, 'etf': False}
_SYMBOL_META_LOCKS = {k: Lock() for k in _NAME_MAPS}
_TRADE_CAL_CACHE: dict[tuple[str, str, str], tuple[dt.date, ...]] = {}
_TRADE_CAL_LOCK = Lock()
ETF_BASIC_FIELDS = 'ts_code,extname,index_code,index_name,exchange,mgr_name'


def _normalize_etf_basic_df(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return df
    df = df.copy()
    if 'name' not in df.columns and 'extname' in df.columns:
        df['name'] = df['extname']
    return df


def _apply_symbol_meta(symbol_type: str, df: pd.DataFrame, mark_warm: bool = False):
    symbol_type = symbol_type.lower()
    if df is None or df.empty or 'ts_code' not in df.columns:
        return
    meta_df = df.dropna(subset=['ts_code']).copy()
    if meta_df.empty:
        return
    meta_df['ts_code'] = meta_df['ts_code'].astype(str)
    if 'name' in meta_df.columns:
        name_series = meta_df.set_index('ts_code')['name']
        _NAME_MAPS[symbol_type].update(
            {str(k): str(v) for k, v in name_series.items() if pd.notna(v) and str(v).strip()}
        )
    if 'industry' in meta_df.columns:
        industry_series = meta_df.set_index('ts_code')['industry']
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
        if symbol_type == 'stock':
            df = ts_call(
                "stock_basic",
                exchange='',
                list_status='L',
                fields='ts_code,symbol,name,area,industry,list_date',
            )
        elif symbol_type == 'index':
            df = ts_call("index_basic", fields='ts_code,name')
        elif symbol_type == 'etf':
            df = _normalize_etf_basic_df(
                ts_call("etf_basic", list_status='L', fields=ETF_BASIC_FIELDS)
            )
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


def _ts_call_range_safe(
    fn,
    start_date: str,
    end_date: str,
    depth: int,
    max_rows: int,
    **kwargs,
) -> pd.DataFrame:
    return _client_runtime()._call_range_safe(
        fn,
        start_date,
        end_date,
        int(depth),
        int(max_rows),
        kwargs,
    )


def ts_call_range(fn, start_date: str, end_date: str, max_rows: int | None = None, **kwargs) -> pd.DataFrame:
    """Fetch a bounded TuShare interval, recursively splitting full responses."""
    return _client_runtime().call_range(
        fn,
        start_date,
        end_date,
        max_rows=max_rows,
        **kwargs,
    )


def get_effective_start_date(conn, db_name: str, table: str, ts_code: str, user_start: str, week_freq='W-FRI'):
    """
    从库里取 MAX(trade_date)，按“用户起点 vs 最新日期+1”确定本次拉取起点。
    返回 (eff_start_yyyymmdd, latest_trade_date_or_none)。
    """
    try:
        cur = conn.cursor()

        cur.execute("SELECT 1 FROM information_schema.tables WHERE table_schema=%s AND table_name=%s",
                    (db_name, table))
        if cur.fetchone() is None:
            cur.close()
            return user_start, None

        cur.execute(f"SELECT MAX(trade_date) FROM `{table}` WHERE ts_code=%s", (ts_code,))
        row = cur.fetchone()
        cur.close()

        if not row or not row[0]:
            return user_start, None

        latest_dt: dt.date = row[0]
        user_dt = datetime.strptime(user_start, '%Y%m%d').date()
        next_dt = latest_dt + timedelta(days=1)
        eff_dt = max(user_dt, next_dt)
        return eff_dt.strftime('%Y%m%d'), latest_dt
    except Exception:
        return user_start, None


def _format_date_list(dates: list[dt.date], limit: int = MISSING_LOG_LIMIT) -> str:
    if not dates:
        return "-"
    shown = ', '.join(d.strftime('%Y-%m-%d') for d in dates[:max(1, int(limit))])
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
        "trade_cal",
        start_date=start_date,
        end_date=end_date,
        exchange=exchange,
        fields='cal_date,is_open',
    )
    if df_cal is None or df_cal.empty or 'cal_date' not in df_cal.columns:
        with _TRADE_CAL_LOCK:
            _TRADE_CAL_CACHE[key] = tuple()
        return []

    df_cal = df_cal.copy()
    df_cal['cal_date'] = pd.to_datetime(df_cal['cal_date'], format='%Y%m%d', errors='coerce').dt.date
    df_cal = df_cal.dropna(subset=['cal_date'])
    if 'is_open' in df_cal.columns:
        df_cal['is_open'] = pd.to_numeric(df_cal['is_open'], errors='coerce').fillna(0).astype(int)
        df_cal = df_cal[df_cal['is_open'] == 1]

    dates = tuple(sorted({d for d in df_cal['cal_date'].tolist() if isinstance(d, dt.date)}))
    with _TRADE_CAL_LOCK:
        _TRADE_CAL_CACHE[key] = dates
    return list(dates)


def read_existing_trade_dates(conn, db_name: str, table: str, ts_code: str,
                              start_date: str, end_date: str) -> list[dt.date]:
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                "SELECT 1 FROM information_schema.tables WHERE table_schema=%s AND table_name=%s",
                (db_name, table),
            )
            if cur.fetchone() is None:
                return []

            start_dt = datetime.strptime(start_date, '%Y%m%d').date()
            end_dt = datetime.strptime(end_date, '%Y%m%d').date()
            cur.execute(
                f"SELECT trade_date FROM `{table}` "
                "WHERE ts_code=%s AND trade_date BETWEEN %s AND %s ORDER BY trade_date",
                (ts_code, start_dt, end_dt),
            )
            rows = cur.fetchall()
            return [r[0] for r in rows if r and isinstance(r[0], dt.date)]
        finally:
            cur.close()
    except Exception as e:
        _log(f"[{ts_code}] 读取库内 trade_date 失败：{e}")
        return []


def read_empty_daily_dates(conn, db_name: str, table: str, ts_code: str,
                           start_date: str, end_date: str) -> list[dt.date]:
    if not FILL_EMPTY_DAILY:
        return []
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                "SELECT 1 FROM information_schema.tables WHERE table_schema=%s AND table_name=%s",
                (db_name, table),
            )
            if cur.fetchone() is None:
                return []

            cur.execute(f"SHOW COLUMNS FROM `{table}`;")
            schema_cols = {str(row[0]).lower() for row in cur.fetchall()}
            required = [c for c in DAILY_REQUIRED_COLS if c.lower() in schema_cols]
            if not required:
                return []

            start_dt = datetime.strptime(start_date, '%Y%m%d').date()
            end_dt = datetime.strptime(end_date, '%Y%m%d').date()
            null_check = " OR ".join(f"`{c}` IS NULL" for c in required)
            cur.execute(
                f"SELECT trade_date FROM `{table}` "
                f"WHERE ts_code=%s AND trade_date BETWEEN %s AND %s AND ({null_check}) "
                "ORDER BY trade_date",
                (ts_code, start_dt, end_dt),
            )
            rows = cur.fetchall()
            return [r[0] for r in rows if r and isinstance(r[0], dt.date)]
        finally:
            cur.close()
    except Exception as e:
        _log(f"[{ts_code}] 读取主行情空值日期失败：{e}")
        return []


_DECIMAL_RE = _storage.DECIMAL_RE
_TABLE_SCHEMA_CACHE = _storage.TABLE_SCHEMA_CACHE
_base_sql_type = _storage.base_sql_type
_need_type_upgrade = _storage.need_type_upgrade
compose_upsert_sql = _storage.compose_upsert_sql
df_to_db_values = _storage.df_to_db_values
dtype_for = _storage.dtype_for


def ensure_table_and_columns(
    conn,
    db_name: str,
    table: str,
    save_cols: list[str],
    *,
    schema_cache=None,
):
    return _storage.ensure_table_and_columns(
        conn,
        db_name,
        table,
        save_cols,
        schema_cache=_TABLE_SCHEMA_CACHE if schema_cache is None else schema_cache,
    )

def run_step(symbol_code: str, step_name: str, fn, retries: int = STEP_RETRY_TIMES, delay: float = STEP_RETRY_DELAY, required: bool = False):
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
        only_update_missing=(
            bool(ONLY_UPDATE_MISSING)
            if only_update_missing is None
            else bool(only_update_missing)
        ),
        dry_run=bool(DRY_RUN),
    )


def _storage_connect(**kwargs):
    """Resolve the entrypoint's patchable connector at call time."""
    return connect(**kwargs)


class ConnPools(_storage.ConnectionPools):
    """Compatibility constructor backed by the focused storage owner."""

    def __init__(self, pool_size: int):
        super().__init__(
            pool_size,
            settings_provider=_storage_settings,
            connect_fn=_storage_connect,
        )


DB_POOLS = ConnPools(pool_size=DB_POOL_SIZE)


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
    return _storage.assert_mysql_available(
        db_names,
        settings=_storage_settings(),
        connect_fn=_storage_connect,
    )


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
    if 'trade_date' not in df.columns:
        return pd.DataFrame()

    df = df.copy()
    df['trade_date'] = pd.to_datetime(df['trade_date'], format='%Y%m%d', errors='coerce')
    df = df.dropna(subset=['trade_date'])
    df['trade_date'] = df['trade_date'].dt.normalize()
    df = df.sort_values('trade_date').drop_duplicates(subset=['trade_date'], keep='last')

    for c in ('open', 'high', 'low', 'close', 'pre_close', 'change', 'pct_chg', 'vol', 'amount'):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce')

    return df


_UPDATE_RUNTIME = _update_runner.UpdateRuntime.from_namespace(globals())
_update_runner.configure_runtime(_UPDATE_RUNTIME)
chunk_iter = _update_runner.chunk_iter
main = _update_runner.main
cli_main = _update_runner.cli_main


if __name__ == '__main__':
    if len(sys.argv) == 1:
        main(
            start_date='20000101',
            end_date='20261231',
            update_stock=True,
            update_index=True,
            update_etf=True,
            week_freq='W-FRI',
            max_workers=API_MAX_CONCURRENCY,
        )
    else:
        raise SystemExit(cli_main())
