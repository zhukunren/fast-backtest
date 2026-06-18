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

import argparse
import os
import re
import sys
import time
import functools
import io
from dataclasses import dataclass
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from queue import Queue
from threading import Semaphore, Lock

import pandas as pd
import tushare as ts
try:
    from joblib import Parallel, delayed
except Exception as e:
    raise RuntimeError("需要安装 joblib 才能运行并发：pip install joblib") from e
from pymysql import connect
from pymysql.err import OperationalError, ProgrammingError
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
def _callable_name(fn) -> str:
    name = getattr(fn, "__name__", None)
    if name:
        return str(name)
    inner = getattr(fn, "func", None)  # functools.partial
    inner_name = getattr(inner, "__name__", None)
    if inner_name:
        return str(inner_name)
    return type(fn).__name__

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

def _parse_tokens(raw: str | None) -> list[str]:
    if not raw:
        return []
    parts = re.split(r"[,\s;]+", str(raw).strip())
    return [p.strip() for p in parts if p and p.strip()]

def _parse_int_tokens(raw: str | None) -> list[int]:
    vals: list[int] = []
    for p in _parse_tokens(raw):
        try:
            n = int(p)
        except Exception:
            continue
        if n > 0:
            vals.append(n)
    return sorted({*vals})

def _is_rate_limit_error(err: Exception) -> bool:
    msg = str(err)
    keyw = (
        "频率", "限流", "访问过于频繁", "每分钟", "每秒", "次数限制", "超过限制",
        "Too Many Requests", "429", "rate limit", "limit",
    )
    return any(k.lower() in msg.lower() for k in keyw)

class _TsTokenCallError(Exception):
    def __init__(self, token_index: int, original: Exception):
        super().__init__(str(original))
        self.token_index = token_index
        self.original = original

class _TsTokenPool:
    def __init__(self, tokens: list[str], per_token_concurrency: int, cooldown_seconds: int = 60):
        self.tokens = tokens
        self.pros = [ts.pro_api(t) for t in tokens]
        self.sems = [Semaphore(max(1, int(per_token_concurrency))) for _ in tokens]
        self.cooldown_until = [0.0 for _ in tokens]
        self.cooldown_seconds = int(cooldown_seconds)
        self._lock = Lock()
        self._rr = 0

    def _pick_index(self) -> int:
        now = time.time()
        with self._lock:
            n = len(self.tokens)
            for _ in range(n):
                i = self._rr
                self._rr = (self._rr + 1) % n
                if self.cooldown_until[i] <= now:
                    return i
            return min(range(n), key=lambda j: self.cooldown_until[j])

    def mark_rate_limited(self, token_index: int, cooldown_seconds: int | None = None):
        cd = int(self.cooldown_seconds if cooldown_seconds is None else cooldown_seconds)
        until = time.time() + max(1, cd)
        with self._lock:
            self.cooldown_until[token_index] = max(self.cooldown_until[token_index], until)

    def call(self, method_name: str, **kwargs):
        if not self.tokens:
            raise RuntimeError("TS_TOKEN_POOL 未初始化")
        idx = self._pick_index()
        wait = self.cooldown_until[idx] - time.time()
        if wait > 0:
            time.sleep(min(wait, self.cooldown_seconds))
        sem = self.sems[idx]
        sem.acquire()
        try:
            try:
                fn = getattr(self.pros[idx], method_name)
                return idx, fn(**kwargs)
            except Exception as e:
                raise _TsTokenCallError(idx, e) from e
        finally:
            sem.release()

    def call_query(self, api_name: str, **kwargs):
        if not self.tokens:
            raise RuntimeError("TS_TOKEN_POOL 未初始化")
        idx = self._pick_index()
        wait = self.cooldown_until[idx] - time.time()
        if wait > 0:
            time.sleep(min(wait, self.cooldown_seconds))
        sem = self.sems[idx]
        sem.acquire()
        try:
            try:
                return idx, self.pros[idx].query(api_name, **kwargs)
            except Exception as e:
                raise _TsTokenCallError(idx, e) from e
        finally:
            sem.release()

    def call_pro_bar(self, **kwargs):
        if not self.tokens:
            raise RuntimeError("TS_TOKEN_POOL 未初始化")
        idx = self._pick_index()
        wait = self.cooldown_until[idx] - time.time()
        if wait > 0:
            time.sleep(min(wait, self.cooldown_seconds))
        sem = self.sems[idx]
        sem.acquire()
        buf = io.StringIO()
        try:
            try:
                with redirect_stdout(buf):
                    df = ts.pro_bar(api=self.pros[idx], **kwargs)
                return idx, df
            except Exception as e:
                raise _TsTokenCallError(idx, _ProBarError(e, buf.getvalue())) from e
        finally:
            sem.release()

# =========================
class _ProBarError(Exception):
    def __init__(self, original: Exception, output: str):
        super().__init__(str(original))
        self.original = original
        self.output = output or ""

    def __str__(self) -> str:
        out = self.output.strip()
        if out:
            return f"{self.original} | pro_bar: {out}"
        return str(self.original)

# =========================
# 更新步骤描述（用于表驱动的串行步骤）
@dataclass(frozen=True)
class StepSpec:
    name: str
    fn: object  # Callable[[], int | None]（避免引入 typing，保持脚本轻量）
    required: bool = False

# =========================
# 全局配置（可通过环境变量覆盖）
# -------------------------
# TuShare token 必须通过环境变量提供：
# - TS_TOKENS: 多 token，逗号/空格/分号分隔
# - TS_TOKEN: 单 token（兼容旧写法）
def _resolve_ts_tokens() -> list[str]:
    tokens = _parse_tokens(os.getenv("TS_TOKENS")) or _parse_tokens(os.getenv("TS_TOKEN"))
    seen: set[str] = set()
    return [token for token in tokens if token and (token not in seen and not seen.add(token))]


TS_TOKENS = _resolve_ts_tokens()
# MySQL 连接参数
MYSQL_HOST = os.getenv('MYSQL_HOST', 'localhost')  # MySQL 主机
MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))  # MySQL 端口
MYSQL_USER = os.getenv('MYSQL_USER', 'root')       # MySQL 用户名
MYSQL_PWD = os.getenv('MYSQL_PASSWORD', os.getenv('MYSQL_PASS', os.getenv('MYSQL_PWD', '')))  # MySQL 密码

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

# 写库与连接池
BATCH_SIZE = int(os.getenv('BATCH_SIZE', '12000'))   # executemany 分批大小
DB_POOL_SIZE = int(os.getenv('DB_POOL_SIZE', '8'))   # 每个库的连接池大小
ONLY_UPDATE_MISSING = os.getenv('ONLY_UPDATE_MISSING', '0') in ('1', 'true', 'True', 'YES', 'yes')  # 仅补空值（不覆盖已有值）
CHECK_MISSING_GAPS = os.getenv('CHECK_MISSING_GAPS', '1') in ('1', 'true', 'True', 'YES', 'yes')    # 更新前检测库内缺失交易日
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


def _ensure_tushare_runtime() -> _TsTokenPool:
    """Initialize TuShare clients only when the tool actually needs them."""
    global TS_TOKENS, _TS_POOL
    tokens = _resolve_ts_tokens()
    if not tokens:
        raise RuntimeError(
            "缺少 TuShare token：请通过 TS_TOKENS 或 TS_TOKEN 环境变量提供；"
            "不要把 token 写入源码。"
        )
    if _TS_POOL is not None and TS_TOKENS == tokens:
        return _TS_POOL
    TS_TOKENS = tokens
    ts.set_token(tokens[0])
    _TS_POOL = _TsTokenPool(
        tokens,
        per_token_concurrency=API_MAX_CONCURRENCY_PER_TOKEN,
        cooldown_seconds=TS_RATE_LIMIT_COOLDOWN,
    )
    return _TS_POOL


class _LazyPro:
    def __getattr__(self, name: str):
        return getattr(_ensure_tushare_runtime().pros[0], name)


# pro 兼容旧写法；首次访问时才初始化 TuShare。
pro = _LazyPro()

# =========================
# -------------------------
# 工具函数
# -------------------------
def safe_table_name(symbol_code: str) -> str:
    name = symbol_code.replace('.', '_').lower()
    if not re.fullmatch(r'[a-z0-9_]+', name):
        raise ValueError(f'非法表名: {name}')
    return name

def get_db_name(symbol_type: str) -> str:
    symbol_type = symbol_type.lower()
    if symbol_type == 'stock':
        return 'stock_data'
    if symbol_type == 'index':
        return 'index_data'
    if symbol_type == 'etf':
        return 'etf_data'
    raise ValueError("symbol_type 必须是 'stock'、'index' 或 'etf'")


# 缓存：ts_code -> name/industry（延迟加载，减少重复查询）
_NAME_MAPS = {'stock': {}, 'index': {}, 'etf': {}}
_INDUSTRY_MAPS = {'stock': {}, 'index': {}, 'etf': {}}
_SYMBOL_META_WARMED = {'stock': False, 'index': False, 'etf': False}
_SYMBOL_META_LOCKS = {k: Lock() for k in _NAME_MAPS}
_TRADE_CAL_CACHE: dict[tuple[str, str, str], tuple[dt.date, ...]] = {}
_TRADE_CAL_LOCK = Lock()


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
            df = ts_call(pro.stock_basic, exchange='', list_status='L', fields='ts_code,name,industry')
        elif symbol_type == 'index':
            df = ts_call(pro.index_basic, fields='ts_code,name')
        elif symbol_type == 'etf':
            df = ts_call(pro.fund_basic, market='E', fields='ts_code,name')
        else:
            return
        _apply_symbol_meta(symbol_type, df, mark_warm=True)

def _is_pro_bar_fn(fn) -> bool:
    if fn is ts.pro_bar:
        return True
    if isinstance(fn, functools.partial) and fn.func is ts.pro_bar:
        return True
    return False


def ts_call(fn, **kwargs) -> pd.DataFrame:
    last = pd.DataFrame()
    fnn = _callable_name(fn)
    pool = _ensure_tushare_runtime()
    primary_pro = pool.pros[0]
    for i in range(4):
        try:
            api_name = None
            if isinstance(fn, functools.partial):
                if fn.keywords and "api_name" in fn.keywords:
                    api_name = fn.keywords["api_name"]
                elif fn.args:
                    api_name = fn.args[0]

            if _is_pro_bar_fn(fn):
                if "retry_count" not in kwargs or kwargs.get("retry_count") is None:
                    kwargs["retry_count"] = 1
                token_idx, df = pool.call_pro_bar(**kwargs)
            elif api_name:
                token_idx, df = pool.call_query(str(api_name), **kwargs)
            else:
                method_name = getattr(fn, "__name__", None) or getattr(getattr(fn, "func", None), "__name__", None)
                if method_name and method_name != "query" and hasattr(primary_pro, method_name):
                    token_idx, df = pool.call(method_name, **kwargs)
                else:
                    df = fn(**kwargs)
            if df is None:
                df = pd.DataFrame()
            if not df.empty:
                return df
            last = df
        except _TsTokenCallError as e:
            pool = _ensure_tushare_runtime()
            if _is_rate_limit_error(e.original) and len(pool.tokens) > 1:
                pool.mark_rate_limited(e.token_index)
            last = pd.DataFrame()
            _log(f"[ts_call] {fnn} 调用异常：{e.original}，退避 {0.5*(2**i):.1f}s 后重试")
        except Exception as e:
            last = pd.DataFrame()
            _log(f"[ts_call] {fnn} 调用异常：{e}，退避 {0.5*(2**i):.1f}s 后重试")
        time.sleep(0.5 * (2 ** i))
    return last


def _split_date_range_by_year(start_date: str, end_date: str) -> list[tuple[str, str]]:
    start_dt = datetime.strptime(start_date, '%Y%m%d').date()
    end_dt = datetime.strptime(end_date, '%Y%m%d').date()
    parts: list[tuple[str, str]] = []
    for year in range(start_dt.year, end_dt.year + 1):
        seg_start = max(start_dt, datetime(year, 1, 1).date())
        seg_end = min(end_dt, datetime(year, 12, 31).date())
        if seg_start <= seg_end:
            parts.append((seg_start.strftime('%Y%m%d'), seg_end.strftime('%Y%m%d')))
    return parts


def _merge_ts_frames(frames: list[pd.DataFrame]) -> pd.DataFrame:
    frames = [f for f in frames if f is not None and not f.empty]
    if not frames:
        return pd.DataFrame()
    merged = pd.concat(frames, ignore_index=True)
    for dedup_col in ('trade_date', 'cal_date'):
        if dedup_col in merged.columns:
            merged = merged.drop_duplicates(subset=[dedup_col], keep='last')
            merged = merged.sort_values(dedup_col)
            break
    return merged


def _ts_call_range_safe(fn, start_date: str, end_date: str, depth: int, max_rows: int, **kwargs) -> pd.DataFrame:

    df = ts_call(fn, start_date=start_date, end_date=end_date, **kwargs)
    if df is None or df.empty:
        return pd.DataFrame()
    if len(df) < max_rows:
        return df

    if depth <= 0:
        _log(f"[ts_call_range] {_callable_name(fn)} 返回 {len(df)} 行 >= {max_rows}，已达最大拆分深度：{start_date}~{end_date}")
        return df

    start_dt = datetime.strptime(start_date, '%Y%m%d').date()
    end_dt = datetime.strptime(end_date, '%Y%m%d').date()
    if start_dt >= end_dt:
        _log(f"[ts_call_range] {_callable_name(fn)} 返回 {len(df)} 行 >= {max_rows}，且区间无法再拆分：{start_date}~{end_date}")
        return df

    if start_dt.year != end_dt.year:
        frames: list[pd.DataFrame] = []
        for seg_start, seg_end in _split_date_range_by_year(start_date, end_date):
            frames.append(_ts_call_range_safe(fn, seg_start, seg_end, depth - 1, max_rows=max_rows, **kwargs))
        return _merge_ts_frames(frames)

    mid_dt = start_dt + (end_dt - start_dt) // 2
    left_end = mid_dt.strftime('%Y%m%d')
    right_start_dt = mid_dt + timedelta(days=1)
    right_start = right_start_dt.strftime('%Y%m%d')
    left = _ts_call_range_safe(fn, start_date, left_end, depth - 1, max_rows=max_rows, **kwargs)
    right = _ts_call_range_safe(fn, right_start, end_date, depth - 1, max_rows=max_rows, **kwargs)
    return _merge_ts_frames([left, right])


def ts_call_range(fn, start_date: str, end_date: str, max_rows: int | None = None, **kwargs) -> pd.DataFrame:
    """
    TuShare 单次最多返回一定行数；若疑似触发行数上限则按日期区间拆分拉取并合并。
    """
    cap = TS_MAX_ROWS if max_rows is None else int(max_rows)
    cap = max(1, cap)
    return _ts_call_range_safe(fn, start_date, end_date, TS_RANGE_MAX_DEPTH, max_rows=cap, **kwargs)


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
        pro.trade_cal,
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


def dtype_for(col: str) -> str | None:
    c = col.lower()
    if c in ('ts_code',):    return 'VARCHAR(20)'
    if c in ('name',):       return 'VARCHAR(100)'
    if c in ('trade_date',): return None  # DATE

    if c in ('industry', 'area', 'suspend_type', 'suspend_timing'):
        return 'VARCHAR(100)'

    if c in ('adj_factor',):
        return 'DECIMAL(20,6)'

    if c in (
        'volume', 'week_volume', 'month_volume',
        'total_share', 'float_share', 'free_share',
        'buy_sm_vol', 'sell_sm_vol',
        'buy_md_vol', 'sell_md_vol',
        'buy_lg_vol', 'sell_lg_vol',
        'buy_elg_vol', 'sell_elg_vol',
        'net_mf_vol',
        'selling', 'buying',
        'rqyl', 'rqchl', 'rqmcl',
    ):
        return 'BIGINT'
    if c in (
        'amount', 'total_mv', 'circ_mv',
        'float_mv',
        'net_mf_amount', 'net_amount',
        'buy_sm_amount', 'sell_sm_amount',
        'buy_md_amount', 'sell_md_amount',
        'buy_lg_amount', 'sell_lg_amount',
        'buy_elg_amount', 'sell_elg_amount',
        'rzye', 'rqye', 'rzmre', 'rzche', 'rzrqye',
    ):
        return 'DECIMAL(20,2)'
    return 'DECIMAL(20,4)'


# 表结构缓存：db.table -> {col: mysql_type}，避免频繁 SHOW COLUMNS
_TABLE_SCHEMA_CACHE: dict[str, dict[str, str]] = {}


# 用于解析 decimal(p,s) 的正则
_DECIMAL_RE = re.compile(r"decimal\((\d+),(\d+)\)")


def _base_sql_type(mysql_type: str) -> str:
    return str(mysql_type).strip().lower().split('(')[0].split()[0]


def _need_type_upgrade(current_type: str, desired_type: str) -> bool:
    cur = str(current_type).strip().lower()
    des = str(desired_type).strip().lower()
    cur_base = _base_sql_type(cur)
    des_base = _base_sql_type(des)

    if des_base == 'bigint':
        return cur_base != 'bigint'

    if des_base == 'decimal':
        if cur_base != 'decimal':
            return True
        m_cur = _DECIMAL_RE.search(cur)
        m_des = _DECIMAL_RE.search(des)
        if not m_cur or not m_des:
            return True
        p_cur, s_cur = int(m_cur.group(1)), int(m_cur.group(2))
        p_des, s_des = int(m_des.group(1)), int(m_des.group(2))
        return (p_cur < p_des) or (s_cur < s_des)

    return False


def ensure_table_and_columns(conn, db_name: str, table: str, save_cols: list[str]):
    cache_key = f"{db_name}.{table}"
    schema = _TABLE_SCHEMA_CACHE.get(cache_key)
    if schema is None:
        cur = conn.cursor()
        try:
            cur.execute(f"""
                CREATE TABLE IF NOT EXISTS `{table}` (
                    `ts_code` VARCHAR(20) NOT NULL,
                    `name`    VARCHAR(100),
                    `industry` VARCHAR(100),
                    `trade_date` DATE NOT NULL,
                    PRIMARY KEY (`ts_code`, `trade_date`)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """)
            cur.execute(f"SHOW COLUMNS FROM `{table}`;")
            schema = {str(row[0]).lower(): str(row[1]).lower() for row in cur.fetchall()}
            _TABLE_SCHEMA_CACHE[cache_key] = schema.copy()
        finally:
            cur.close()

    to_add: list[tuple[str, str]] = []
    to_modify: list[tuple[str, str]] = []
    for col in save_cols:
        col_l = col.lower()
        dtp = dtype_for(col_l)
        if col_l not in schema:
            if dtp:
                to_add.append((col_l, dtp))
            continue
        if not dtp:
            continue
        des_base = _base_sql_type(dtp)
        if des_base not in ('bigint', 'decimal'):
            continue
        cur_t = schema.get(col_l, '')
        if _need_type_upgrade(cur_t, dtp):
            to_modify.append((col_l, dtp))

    if not to_add and not to_modify:
        return

    cur = conn.cursor()
    try:
        for col, dtp in to_add:
            cur.execute(f"ALTER TABLE `{table}` ADD COLUMN `{col}` {dtp};")
            schema[col] = dtp.lower()
        for col, dtp in to_modify:
            cur.execute(f"ALTER TABLE `{table}` MODIFY COLUMN `{col}` {dtp};")
            schema[col] = dtp.lower()
        conn.commit()
        _TABLE_SCHEMA_CACHE[cache_key] = schema.copy()
    finally:
        cur.close()


def compose_upsert_sql(table: str, cols: list[str], only_update_missing: bool) -> str:
    cols_fmt = ', '.join(f'`{c}`' for c in cols)
    vals_fmt = ', '.join(['%s'] * len(cols))
    if only_update_missing:
        update_fmt = ', '.join(
            f'`{c}`=IFNULL(`{c}`, VALUES(`{c}`))'
            for c in cols if c not in ('trade_date', 'ts_code')
        )
    else:
        update_fmt = ', '.join(
            f'`{c}`=IFNULL(VALUES(`{c}`), `{c}`)'
            for c in cols if c not in ('trade_date', 'ts_code')
        )
    return f"INSERT INTO `{table}` ({cols_fmt}) VALUES ({vals_fmt}) ON DUPLICATE KEY UPDATE {update_fmt};"


def df_to_db_values(df: pd.DataFrame, cols: list[str]) -> list[list]:
    sub = df[cols].replace([float('inf'), float('-inf')], pd.NA)
    sub = sub.astype(object).where(pd.notna(sub), None)
    return sub.values.tolist()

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


def write_df_to_mysql(symbol_code: str, db_name: str, table: str, df: pd.DataFrame, cols: list[str],
                      only_update_missing: bool | None = None) -> int:
    """
    将 df 中指定 cols 以 upsert 方式写入 MySQL。
    - 自动补列/升精度（ensure_table_and_columns）
    - 自动忽略“全为空”的非主键列，避免无意义更新
    """
    if df is None or df.empty:
        return 0

    df_reset = df.reset_index(drop=True)
    available = [c for c in cols if c in df_reset.columns]
    if not available:
        return 0

    key_cols = {'ts_code', 'trade_date'}
    keep_cols: list[str] = []
    for c in available:
        if c in key_cols:
            keep_cols.append(c)
            continue
        try:
            if df_reset[c].isna().all():
                continue
        except Exception:
            pass
        keep_cols.append(c)

    if set(keep_cols).issubset(key_cols):
        return 0

    df_reset = df_reset[keep_cols]
    df_reset['trade_date'] = pd.to_datetime(df_reset['trade_date'], errors='coerce').dt.date
    df_reset = df_reset.dropna(subset=['trade_date'])
    if df_reset.empty:
        return 0

    if DRY_RUN:
        _log(f"[{symbol_code}] DRY_RUN=1，跳过写库；列数={len(keep_cols)}")
        try:
            _log(f"[{symbol_code}] 列：{keep_cols}")
            _log(df_reset.tail(3))
        except Exception:
            pass
        return int(len(df_reset))

    if db_name not in DB_POOLS.pools:
        DB_POOLS.init_pool(db_name)
    conn = DB_POOLS.get(db_name)
    cursor = None
    had_error = False
    try:
        cursor = conn.cursor()
        ensure_table_and_columns(conn, db_name, table, keep_cols)
        sql = compose_upsert_sql(table, keep_cols, only_update_missing=ONLY_UPDATE_MISSING if only_update_missing is None else bool(only_update_missing))
        data = df_to_db_values(df_reset, keep_cols)
        for batch in chunk_iter(data, BATCH_SIZE):
            cursor.executemany(sql, batch)
        conn.commit()
        return int(len(data))
    except Exception:
        had_error = True
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        try:
            if cursor:
                cursor.close()
        except Exception:
            pass
        if had_error:
            try:
                conn.close()
            except Exception:
                pass
            try:
                conn = DB_POOLS._create_conn(db_name)
            except Exception:
                pass
        DB_POOLS.put(db_name, conn)


class ConnPools:
    def __init__(self, pool_size: int):
        self.pool_size = pool_size
        self._lock = Lock()
        self.pools: dict[str, Queue] = {}  # db_name -> Queue[conn]

    def _create_conn(self, db: str):
        return connect(
            host=MYSQL_HOST,
            port=MYSQL_PORT,
            user=MYSQL_USER,
            password=MYSQL_PWD,
            database=db,
            charset='utf8mb4',
            autocommit=False,
            read_timeout=30,
            write_timeout=30,
        )

    def init_pool(self, db: str):
        with self._lock:
            if db in self.pools:
                return
            q: Queue = Queue(maxsize=self.pool_size)
            for _ in range(self.pool_size):
                q.put(self._create_conn(db))
            self.pools[db] = q

    def get(self, db: str):
        return self.pools[db].get()

    def put(self, db: str, conn):
        self.pools[db].put(conn)


# 数据库连接池（每个 db_name 一个 Queue）
DB_POOLS = ConnPools(pool_size=DB_POOL_SIZE)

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


def normalize_trade_date_df(dfx: pd.DataFrame) -> pd.DataFrame:
    """
    将 TuShare “日频风格” DataFrame 规范化：
    - trade_date: YYYYMMDD -> datetime64（归一到 00:00:00）
    - 去重/排序：按 trade_date 取 last
    """
    if dfx is None or dfx.empty or 'trade_date' not in dfx.columns:
        return pd.DataFrame()
    dfx = dfx.copy()
    dfx['trade_date'] = pd.to_datetime(dfx['trade_date'], format='%Y%m%d', errors='coerce').dt.normalize()
    dfx = dfx.dropna(subset=['trade_date'])
    dfx = dfx.sort_values('trade_date').drop_duplicates(subset=['trade_date'], keep='last')
    return dfx


def get_suspended_trade_dates(symbol_code: str, start_date: str, end_date: str) -> set[dt.date]:
    df_suspend = normalize_trade_date_df(
        ts_call_range(
            pro.suspend_d,
            ts_code=symbol_code,
            start_date=start_date,
            end_date=end_date,
            max_rows=TS_MAX_ROWS_EXT,
            fields='trade_date',
        )
    )
    if df_suspend.empty:
        return set()
    return {d.date() for d in df_suspend['trade_date'].tolist() if pd.notna(d)}


def inspect_missing_trade_dates(conn, db_name: str, table: str, ts_code: str,
                                symbol_type: str, user_start: str,
                                end_date: str, latest_dt: dt.date | None) -> dict:
    result = {
        'scan_start': None,
        'scan_end': None,
        'expected_count': 0,
        'existing_count': 0,
        'missing_dates': [],
        'suspended_dates': [],
    }
    if latest_dt is None or not CHECK_MISSING_GAPS:
        return result

    user_start_dt = datetime.strptime(user_start, '%Y%m%d').date()
    scan_end_dt = min(datetime.strptime(end_date, '%Y%m%d').date(), latest_dt)
    if user_start_dt > scan_end_dt:
        return result

    if MISSING_SCAN_MAX_DAYS > 0:
        lookback_start = scan_end_dt - timedelta(days=max(0, MISSING_SCAN_MAX_DAYS - 1))
        user_start_dt = max(user_start_dt, lookback_start)

    existing_dates = read_existing_trade_dates(
        conn,
        db_name,
        table,
        ts_code,
        user_start_dt.strftime('%Y%m%d'),
        scan_end_dt.strftime('%Y%m%d'),
    )
    if not existing_dates:
        return result

    scan_start_dt = max(user_start_dt, existing_dates[0])
    existing_dates = [d for d in existing_dates if d >= scan_start_dt]
    existing_set = set(existing_dates)

    open_dates_all = get_open_trade_dates(user_start, end_date, exchange=TRADE_CAL_EXCHANGE)
    open_dates = [d for d in open_dates_all if scan_start_dt <= d <= scan_end_dt]
    if not open_dates:
        return result

    missing_dates = [d for d in open_dates if d not in existing_set]
    suspended_dates: list[dt.date] = []
    if missing_dates and symbol_type == 'stock':
        suspended_set = get_suspended_trade_dates(
            ts_code,
            missing_dates[0].strftime('%Y%m%d'),
            missing_dates[-1].strftime('%Y%m%d'),
        )
        if suspended_set:
            suspended_dates = [d for d in missing_dates if d in suspended_set]
            if suspended_dates:
                suspended_lookup = set(suspended_dates)
                missing_dates = [d for d in missing_dates if d not in suspended_lookup]

    result.update({
        'scan_start': scan_start_dt,
        'scan_end': scan_end_dt,
        'expected_count': len(open_dates),
        'existing_count': len(existing_dates),
        'missing_dates': missing_dates,
        'suspended_dates': suspended_dates,
    })
    return result


def merge_on_trade_date(left: pd.DataFrame, right: pd.DataFrame) -> pd.DataFrame:
    if right is None or right.empty:
        return left
    if left is None or left.empty:
        return right
    if 'trade_date' not in left.columns or 'trade_date' not in right.columns:
        return left

    right = right.copy()
    dup_cols = [c for c in right.columns if c != 'trade_date' and c in left.columns]
    if dup_cols:
        right = right.drop(columns=dup_cols)
    return pd.merge(left, right, on='trade_date', how='left')


def chunk_iter(seq, size: int):
    for i in range(0, len(seq), size):
        yield seq[i:i + size]



def get_stock_list():
    df = ts_call(pro.stock_basic, exchange='', list_status='L', fields='ts_code,name,industry')
    if df is None or df.empty:
        return []
    _apply_symbol_meta('stock', df, mark_warm=True)
    df = df.dropna(subset=['ts_code']).copy()
    df['ts_code'] = df['ts_code'].astype(str)
    return df['ts_code'].tolist()


def get_etf_list():
    df = ts_call(pro.fund_basic, market='E', fields='ts_code,name')
    if df is None or df.empty:
        return []
    _apply_symbol_meta('etf', df, mark_warm=True)
    df = df.dropna(subset=['ts_code']).copy()
    df['ts_code'] = df['ts_code'].astype(str)
    return df['ts_code'].tolist()


def get_index_list():
    df = ts_call(pro.index_basic, fields='ts_code,name')
    if df is None or df.empty:
        return []
    _apply_symbol_meta('index', df, mark_warm=True)
    df = df.dropna(subset=['ts_code']).copy()
    df['ts_code'] = df['ts_code'].astype(str)
    return df['ts_code'].tolist()


def update_database(symbol_code, start_date, end_date, symbol_type='stock',
                    week_freq='W-FRI', align_periods=True):
    """
    更新单只标的的数据到 MySQL：
    1) 先更新 df_daily（主行情底表，仅写 TuShare 原始日线列）
    2) 底表写入成功后，再按接口顺序补充其它日频列（每步带重试）
    """
    symbol_type = symbol_type.lower()
    assert symbol_type in ('stock', 'index', 'etf'), "symbol_type 必须是 'stock'、'index' 或 'etf'"

    db_name = get_db_name(symbol_type)
    table = safe_table_name(symbol_code)

    end_ts = pd.to_datetime(end_date, format='%Y%m%d', errors='coerce')
    if pd.isna(end_ts):
        raise ValueError(f"end_date 无法解析：{end_date}")
    end_ts = end_ts.normalize()

    gap_info = {
        'scan_start': None,
        'scan_end': None,
        'expected_count': 0,
        'existing_count': 0,
        'missing_dates': [],
        'suspended_dates': [],
    }

    if not DRY_RUN:
        conn = None
        try:
            if db_name not in DB_POOLS.pools:
                DB_POOLS.init_pool(db_name)
            conn = DB_POOLS.get(db_name)

            eff_start, latest_dt = get_effective_start_date(
                conn, db_name, table, symbol_code, start_date, week_freq=week_freq
            )
            gap_info = inspect_missing_trade_dates(
                conn, db_name, table, symbol_code, symbol_type, start_date, end_date, latest_dt
            )
            gap_dates = gap_info['missing_dates']
            if gap_dates:
                _log(
                    f"[{symbol_code}] 缺口扫描 {gap_info['scan_start']:%Y-%m-%d}~{gap_info['scan_end']:%Y-%m-%d}："
                    f"交易日 {gap_info['expected_count']}，库内 {gap_info['existing_count']}，"
                    f"需回补 {len(gap_dates)} 个 -> {_format_date_list(gap_dates)}"
                )
            if gap_info['suspended_dates']:
                _log(
                    f"[{symbol_code}] 缺口中有 {len(gap_info['suspended_dates'])} 个停牌日已排除："
                    f"{_format_date_list(gap_info['suspended_dates'])}"
                )
            if latest_dt is not None:
                latest_ts = pd.to_datetime(latest_dt).normalize()
                if latest_ts >= end_ts and not gap_dates:
                    _log(
                        f"[{symbol_code}] 最新 trade_date={latest_ts:%Y-%m-%d} >= 目标 end_date={end_ts:%Y-%m-%d}，"
                        "且未发现缺口，跳过"
                    )
                    return
            eff_start_dt = datetime.strptime(eff_start, '%Y%m%d').date()
            if gap_dates:
                eff_start_dt = min(eff_start_dt, gap_dates[0])
                _log(
                    f"[{symbol_code}] 本次更新起点调整为 {eff_start_dt:%Y-%m-%d}"
                    f"（增量起点 {eff_start}，最早缺口 {gap_dates[0]:%Y-%m-%d}）"
                )
            start_date = eff_start_dt.strftime('%Y%m%d')
        finally:
            if conn is not None:
                DB_POOLS.put(db_name, conn)

    _warm_symbol_meta(symbol_type)
    name_val = _NAME_MAPS.get(symbol_type, {}).get(symbol_code, '未知')
    industry_val = _INDUSTRY_MAPS.get(symbol_type, {}).get(symbol_code)

    asset = 'E' if symbol_type == 'stock' else ('I' if symbol_type == 'index' else 'FD')
    df_daily = ts_call_range(
        ts.pro_bar, ts_code=symbol_code,
        start_date=start_date, end_date=end_date, freq='D', asset=asset
    )
    df_daily = prepare_bar_df(df_daily)

    start_ts = pd.to_datetime(start_date, format='%Y%m%d', errors='coerce')
    if pd.notna(start_ts):
        start_ts = start_ts.normalize()
        df_daily = df_daily[df_daily['trade_date'] >= start_ts]
    df_daily = df_daily[df_daily['trade_date'] <= end_ts]

    if df_daily is None or df_daily.empty:
        _log(f"[{symbol_code}] 主行情为空")
        return

    df_daily = df_daily.rename(columns={'vol': 'volume'})
    df_daily['name'] = name_val
    df_daily['industry'] = industry_val
    df_daily['ts_code'] = symbol_code

    base_cols = [
        'ts_code', 'name', 'trade_date',
        'industry',
        'open', 'high', 'low', 'close', 'pre_close', 'change', 'pct_chg',
        'volume', 'amount',
    ]
    base_rows = run_step(
        symbol_code,
        "主行情写库",
        lambda: write_df_to_mysql(symbol_code, db_name, table, df_daily, base_cols),
        required=True,
    )
    _log(f"[{symbol_code}] 主行情更新完成，共 {base_rows} 条")

    if not DRY_RUN and gap_info['missing_dates']:
        conn = None
        try:
            if db_name not in DB_POOLS.pools:
                DB_POOLS.init_pool(db_name)
            conn = DB_POOLS.get(db_name)
            persisted_dates = set(
                read_existing_trade_dates(
                    conn,
                    db_name,
                    table,
                    symbol_code,
                    gap_info['missing_dates'][0].strftime('%Y%m%d'),
                    gap_info['missing_dates'][-1].strftime('%Y%m%d'),
                )
            )
            remaining = [d for d in gap_info['missing_dates'] if d not in persisted_dates]
            if remaining:
                _log(
                    f"[{symbol_code}] 缺口回补后仍缺 {len(remaining)} 个交易日："
                    f"{_format_date_list(remaining)}；可能是停牌或 TuShare 无主行情返回"
                )
            else:
                _log(f"[{symbol_code}] 检测到的 {len(gap_info['missing_dates'])} 个缺失交易日已补齐")
        finally:
            if conn is not None:
                DB_POOLS.put(db_name, conn)

    if symbol_type != 'stock':
        return

    base_dates = df_daily[['trade_date']].copy()

    # 统一用全局 `normalize_trade_date_df` 处理 trade_date/去重

    basic_fields = (
        'trade_date,'
        'turnover_rate,turnover_rate_f,volume_ratio,'
        'pe,pe_ttm,pb,ps,ps_ttm,dv_ratio,dv_ttm,'
        'total_share,float_share,free_share,total_mv,circ_mv'
    )
    def _daily_basic_step():
        df_basic_api = normalize_trade_date_df(
            ts_call_range(
                pro.daily_basic,
                ts_code=symbol_code,
                start_date=start_date,
                end_date=end_date,
                max_rows=TS_MAX_ROWS_EXT,
                fields=basic_fields,
            )
        )
        if df_basic_api.empty:
            raise RuntimeError("daily_basic 返回空")
        df_basic_out = merge_on_trade_date(base_dates, df_basic_api)
        df_basic_out['ts_code'] = symbol_code
        return write_df_to_mysql(
            symbol_code,
            db_name,
            table,
            df_basic_out,
            ['ts_code', 'trade_date',
             'turnover_rate', 'turnover_rate_f', 'volume_ratio',
             'pe', 'pe_ttm', 'pb', 'ps', 'ps_ttm', 'dv_ratio', 'dv_ttm',
             'total_share', 'float_share', 'free_share', 'total_mv', 'circ_mv'],
        )

    mf_fields = (
        'trade_date,'
        'buy_sm_vol,buy_sm_amount,sell_sm_vol,sell_sm_amount,'
        'buy_md_vol,buy_md_amount,sell_md_vol,sell_md_amount,'
        'buy_lg_vol,buy_lg_amount,sell_lg_vol,sell_lg_amount,'
        'buy_elg_vol,buy_elg_amount,sell_elg_vol,sell_elg_amount,'
        'net_mf_vol,net_mf_amount'
    )
    def _moneyflow_step():
        df_mf_api = normalize_trade_date_df(
            ts_call_range(pro.moneyflow, ts_code=symbol_code, start_date=start_date, end_date=end_date, max_rows=TS_MAX_ROWS_EXT, fields=mf_fields)
        )
        if df_mf_api.empty:
            raise RuntimeError("moneyflow 返回空")
        df_mf = merge_on_trade_date(base_dates, df_mf_api)
        df_mf['ts_code'] = symbol_code
        cols = [
            'ts_code', 'trade_date',
            'buy_sm_vol', 'buy_sm_amount', 'sell_sm_vol', 'sell_sm_amount',
            'buy_md_vol', 'buy_md_amount', 'sell_md_vol', 'sell_md_amount',
            'buy_lg_vol', 'buy_lg_amount', 'sell_lg_vol', 'sell_lg_amount',
            'buy_elg_vol', 'buy_elg_amount', 'sell_elg_vol', 'sell_elg_amount',
            'net_mf_vol', 'net_mf_amount',
        ]
        return write_df_to_mysql(symbol_code, db_name, table, df_mf, cols)

    def _adj_factor_step():
        df_adj_api = normalize_trade_date_df(
            ts_call_range(
                pro.adj_factor,
                ts_code=symbol_code,
                start_date=start_date,
                end_date=end_date,
                max_rows=TS_MAX_ROWS_EXT,
                fields='trade_date,adj_factor',
            )
        )
        if df_adj_api.empty:
            raise RuntimeError("adj_factor 返回空")
        df_adj_out = merge_on_trade_date(base_dates, df_adj_api)
        df_adj_out['ts_code'] = symbol_code
        return write_df_to_mysql(symbol_code, db_name, table, df_adj_out, ['ts_code', 'trade_date', 'adj_factor'])

    def _stk_limit_step():
        df_limit_api = normalize_trade_date_df(
            ts_call_range(
                pro.stk_limit,
                ts_code=symbol_code,
                start_date=start_date,
                end_date=end_date,
                max_rows=TS_MAX_ROWS_EXT,
                fields='trade_date,up_limit,down_limit',
            )
        )
        if df_limit_api.empty:
            raise RuntimeError("stk_limit 返回空")
        df_limit_out = merge_on_trade_date(base_dates, df_limit_api)
        df_limit_out['ts_code'] = symbol_code
        return write_df_to_mysql(symbol_code, db_name, table, df_limit_out, ['ts_code', 'trade_date', 'up_limit', 'down_limit'])

    bak_fields = (
        'trade_date,'
        'pct_change,vol_ratio,turn_over,swing,'
        'selling,buying,'
        'industry,area,'
        'float_mv,avg_price,'
        'strength,activity,avg_turnover,attack,interval_3,interval_6'
    )

    # 表驱动的扩展列更新顺序（可按需在此追加 step）
    step_specs = [
        StepSpec("daily_basic 写库", _daily_basic_step),
        StepSpec("moneyflow 写库", _moneyflow_step),
        StepSpec("adj_factor 写库", _adj_factor_step),
        StepSpec("stk_limit 写库", _stk_limit_step),
        StepSpec(
            "suspend_d 写库",
            lambda: write_df_to_mysql(
                symbol_code,
                db_name,
                table,
                merge_on_trade_date(
                    base_dates,
                    normalize_trade_date_df(
                        ts_call_range(
                            pro.suspend_d,
                            ts_code=symbol_code,
                            start_date=start_date,
                            end_date=end_date,
                            max_rows=TS_MAX_ROWS_EXT,
                            fields='trade_date,suspend_timing,suspend_type',
                        )
                    ),
                ).assign(ts_code=symbol_code),
                ['ts_code', 'trade_date', 'suspend_timing', 'suspend_type'],
            ),
        ),
        StepSpec(
            "margin_detail 写库",
            lambda: write_df_to_mysql(
                symbol_code,
                db_name,
                table,
                merge_on_trade_date(
                    base_dates,
                    normalize_trade_date_df(
                        ts_call_range(
                            pro.margin_detail,
                            ts_code=symbol_code,
                            start_date=start_date,
                            end_date=end_date,
                            max_rows=TS_MAX_ROWS_EXT,
                            fields='trade_date,rzye,rqye,rzmre,rqyl,rzche,rqchl,rqmcl,rzrqye',
                        )
                    ),
                ).assign(ts_code=symbol_code),
                ['ts_code', 'trade_date', 'rzye', 'rqye', 'rzmre', 'rqyl', 'rzche', 'rqchl', 'rqmcl', 'rzrqye'],
            ),
        ),
        StepSpec(
            "bak_daily 写库",
            lambda: write_df_to_mysql(
                symbol_code,
                db_name,
                table,
                merge_on_trade_date(
                    base_dates,
                    normalize_trade_date_df(
                        ts_call_range(
                            pro.bak_daily,
                            ts_code=symbol_code,
                            start_date=start_date,
                            end_date=end_date,
                            max_rows=TS_MAX_ROWS_EXT,
                            fields=bak_fields,
                        )
                    ),
                ).assign(ts_code=symbol_code),
                ['ts_code', 'trade_date',
                 'pct_change', 'vol_ratio', 'turn_over', 'swing', 'selling', 'buying',
                 'industry', 'area', 'float_mv', 'avg_price', 'strength', 'activity',
                 'avg_turnover', 'attack', 'interval_3', 'interval_6'],
            ),
        ),
    ]
    for step in step_specs:
        run_step(symbol_code, step.name, step.fn, required=step.required)

    return


def update_with_retry(code, retries, start_date, end_date, symbol_type, week_freq='W-FRI'):
    """带重试机制的更新封装"""
    for i in range(1, retries + 1):
        try:
            update_database(code, start_date, end_date, symbol_type, week_freq=week_freq, align_periods=True)
            return None
        except Exception as e:
            _log(f"[{code}] 第{i}次失败：{e}，{5 * i}s后重试")
            time.sleep(5 * i)
    return code


def main(start_date, end_date,
         update_stock=True, update_index=False, update_etf=False,
         week_freq='W-FRI', max_workers=API_MAX_CONCURRENCY,
         code_lists: dict[str, list[str]] | None = None):
    """
    主入口：并行更新所选标的类型，并显示进度条。
    """
    if CHECK_MISSING_GAPS:
        cal_dates = get_open_trade_dates(start_date, end_date, exchange=TRADE_CAL_EXCHANGE)
        if cal_dates:
            _log(
                f"[trade_cal] 已缓存 {start_date}~{end_date} 交易日历，"
                f"共 {len(cal_dates)} 个交易日（exchange={TRADE_CAL_EXCHANGE}）"
            )
        else:
            _log(
                f"[trade_cal] {start_date}~{end_date} 交易日历为空，"
                "本轮将退化为仅按最新日期做增量更新"
            )
    lists = {} if code_lists is None else {k: list(v) for k, v in code_lists.items()}
    if code_lists is None:
        if update_stock:
            lists['stock'] = get_stock_list()
        if update_index:
            #lists['index'] = get_index_list()
            lists['index'] = ['000001.SH', '000300.SH', '000905.SH', '399001.SZ', '399006.SZ']
        if update_etf:
            lists['etf'] = get_etf_list()
    for symbol_type, codes in lists.items():
        total = len(codes)
        if not total:
            _log(f"\n{symbol_type}: 无代码，跳过")
            continue

        _warm_symbol_meta(symbol_type)
        effective_workers = _effective_max_workers(max_workers, total)
        if effective_workers != max(1, int(max_workers)):
            _log(
                f"{symbol_type}: max_workers={max_workers} 已收敛到 {effective_workers} "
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

            results = _joblib_parallel(
                n_jobs=effective_workers,
                tasks=[delayed(_one)(code) for code in codes],
            )
            failed = [c for c in results if c]

        # 对失败的再重试一次（也显示进度）
        if failed:
            _log(f"{symbol_type}: 以下标的更新失败，正在重试（{len(failed)}）")
            with tqdm(total=len(failed), desc=f"{symbol_type} 失败重试", unit="stk", dynamic_ncols=True, leave=True) as pbar2:
                pbar2_lock = Lock()

                def _one_retry(code):
                    res = update_with_retry(code, 2, start_date, end_date, symbol_type, week_freq)
                    with pbar2_lock:
                        pbar2.update(1)
                    return res

                retry_results = _joblib_parallel(
                    n_jobs=effective_workers,
                    tasks=[delayed(_one_retry)(code) for code in failed],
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
        help=f"并发线程数（默认 {API_MAX_CONCURRENCY}，实际不会超过 API_MAX_CONCURRENCY）",
    )
    p.add_argument("--dry-run", action="store_true", help="只拉取，不写 MySQL（也跳过读库判断）")

    g = p.add_mutually_exclusive_group()
    g.add_argument("--stock", action="store_true", help="更新股票（全量）")
    g.add_argument("--index", action="store_true", help="更新指数（全量/示例列表）")
    g.add_argument("--etf", action="store_true", help="更新ETF（全量）")

    p.add_argument("--codes", nargs="*", default=None, help="仅更新指定 ts_code 列表（覆盖全量列表）")
    p.add_argument("--symbol-type", choices=["stock", "index", "etf"], default="stock", help="--codes 的标的类型（默认 stock）")

    args = p.parse_args(argv)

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


if __name__ == '__main__':
    # 兼容旧用法：不带参数时仍按脚本内默认配置执行。
    if len(sys.argv) == 1:
        main(
            start_date='20260301',
            end_date='20261231',
            update_stock=True,
            update_index=True,
            update_etf=False,
            week_freq='W-FRI',
            max_workers=API_MAX_CONCURRENCY,
        )
    else:
        raise SystemExit(cli_main())
