"""MySQL storage owner for the TuShare data update tool.

The command entrypoint still owns runtime configuration and logging.  This
module owns the database policy and accepts those runtime values explicitly so
schema/upsert behavior can be tested without a live MySQL server.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable, MutableMapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from queue import Empty, Full, Queue
from threading import Lock
from typing import Any

import pandas as pd
from pymysql import connect

Logger = Callable[[Any], None]
ConnectionFactory = Callable[..., Any]
TABLE_SCHEMA_CACHE: dict[str, dict[str, str]] = {}
DECIMAL_RE = re.compile(r"decimal\((\d+),(\d+)\)")


@dataclass(frozen=True, slots=True)
class StorageSettings:
    mysql_host: str
    mysql_port: int
    mysql_user: str
    mysql_password: str
    mysql_charset: str
    db_pool_get_timeout: float
    db_connect_timeout: float
    batch_size: int
    only_update_missing: bool = False
    dry_run: bool = False


def safe_table_name(symbol_code: str) -> str:
    name = str(symbol_code).replace(".", "_").lower()
    if not re.fullmatch(r"[a-z0-9_]+", name):
        raise ValueError(f"非法表名: {name}")
    return name


def dtype_for(col: str) -> str | None:
    name = str(col).lower()
    if name == "ts_code":
        return "VARCHAR(20)"
    if name == "name":
        return "VARCHAR(100)"
    if name == "trade_date":
        return None
    if name in {"industry", "area", "suspend_type", "suspend_timing"}:
        return "VARCHAR(100)"
    if name == "adj_factor":
        return "DECIMAL(20,6)"
    if name in {
        "volume",
        "week_volume",
        "month_volume",
        "total_share",
        "float_share",
        "free_share",
        "buy_sm_vol",
        "sell_sm_vol",
        "buy_md_vol",
        "sell_md_vol",
        "buy_lg_vol",
        "sell_lg_vol",
        "buy_elg_vol",
        "sell_elg_vol",
        "net_mf_vol",
        "selling",
        "buying",
        "rqyl",
        "rqchl",
        "rqmcl",
    }:
        return "BIGINT"
    if name in {
        "amount",
        "total_mv",
        "circ_mv",
        "float_mv",
        "net_mf_amount",
        "net_amount",
        "buy_sm_amount",
        "sell_sm_amount",
        "buy_md_amount",
        "sell_md_amount",
        "buy_lg_amount",
        "sell_lg_amount",
        "buy_elg_amount",
        "sell_elg_amount",
        "rzye",
        "rqye",
        "rzmre",
        "rzche",
        "rzrqye",
    }:
        return "DECIMAL(20,2)"
    return "DECIMAL(20,4)"


def base_sql_type(mysql_type: str) -> str:
    return str(mysql_type).strip().lower().split("(")[0].split()[0]


def need_type_upgrade(current_type: str, desired_type: str) -> bool:
    current = str(current_type).strip().lower()
    desired = str(desired_type).strip().lower()
    current_base = base_sql_type(current)
    desired_base = base_sql_type(desired)

    if desired_base == "bigint":
        return current_base != "bigint"
    if desired_base != "decimal":
        return False
    if current_base != "decimal":
        return True
    current_match = DECIMAL_RE.search(current)
    desired_match = DECIMAL_RE.search(desired)
    if not current_match or not desired_match:
        return True
    current_precision, current_scale = map(int, current_match.groups())
    desired_precision, desired_scale = map(int, desired_match.groups())
    return current_precision < desired_precision or current_scale < desired_scale


def ensure_table_and_columns(
    conn: Any,
    db_name: str,
    table: str,
    save_cols: list[str],
    *,
    schema_cache: MutableMapping[str, dict[str, str]] | None = None,
) -> None:
    cache = TABLE_SCHEMA_CACHE if schema_cache is None else schema_cache
    cache_key = f"{db_name}.{table}"
    schema = cache.get(cache_key)
    if schema is None:
        cursor = conn.cursor()
        try:
            cursor.execute(
                f"""
                CREATE TABLE IF NOT EXISTS `{table}` (
                    `ts_code` VARCHAR(20) NOT NULL,
                    `name`    VARCHAR(100),
                    `industry` VARCHAR(100),
                    `trade_date` DATE NOT NULL,
                    PRIMARY KEY (`ts_code`, `trade_date`)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                """
            )
            cursor.execute(f"SHOW COLUMNS FROM `{table}`;")
            schema = {str(row[0]).lower(): str(row[1]).lower() for row in cursor.fetchall()}
            cache[cache_key] = schema.copy()
        finally:
            cursor.close()

    to_add: list[tuple[str, str]] = []
    to_modify: list[tuple[str, str]] = []
    for column in save_cols:
        name = str(column).lower()
        desired_type = dtype_for(name)
        if name not in schema:
            if desired_type:
                to_add.append((name, desired_type))
            continue
        if not desired_type or base_sql_type(desired_type) not in {"bigint", "decimal"}:
            continue
        if need_type_upgrade(schema.get(name, ""), desired_type):
            to_modify.append((name, desired_type))

    if not to_add and not to_modify:
        return

    cursor = conn.cursor()
    try:
        for column, desired_type in to_add:
            cursor.execute(f"ALTER TABLE `{table}` ADD COLUMN `{column}` {desired_type};")
            schema[column] = desired_type.lower()
        for column, desired_type in to_modify:
            cursor.execute(f"ALTER TABLE `{table}` MODIFY COLUMN `{column}` {desired_type};")
            schema[column] = desired_type.lower()
        conn.commit()
        cache[cache_key] = schema.copy()
    finally:
        cursor.close()


def compose_upsert_sql(table: str, cols: list[str], only_update_missing: bool) -> str:
    columns = ", ".join(f"`{column}`" for column in cols)
    values = ", ".join(["%s"] * len(cols))
    if only_update_missing:
        updates = ", ".join(
            f"`{column}`=IFNULL(`{column}`, VALUES(`{column}`))"
            for column in cols
            if column not in {"trade_date", "ts_code"}
        )
    else:
        updates = ", ".join(
            f"`{column}`=IFNULL(VALUES(`{column}`), `{column}`)"
            for column in cols
            if column not in {"trade_date", "ts_code"}
        )
    return f"INSERT INTO `{table}` ({columns}) VALUES ({values}) ON DUPLICATE KEY UPDATE {updates};"


def df_to_db_values(df: pd.DataFrame, cols: list[str]) -> list[list[Any]]:
    values = df[cols].replace([float("inf"), float("-inf")], pd.NA)
    values = values.astype(object).where(pd.notna(values), None)
    return values.values.tolist()


def chunk_iter(seq: list[Any], size: int):
    for start in range(0, len(seq), max(1, int(size))):
        yield seq[start : start + max(1, int(size))]


class ConnectionPools:
    """Small per-database connection pool with injectable runtime settings."""

    def __init__(
        self,
        pool_size: int,
        *,
        settings_provider: Callable[[], StorageSettings],
        connect_fn: ConnectionFactory | None = None,
    ) -> None:
        self.pool_size = max(1, int(pool_size))
        self._settings_provider = settings_provider
        self._connect_fn = connect_fn or connect
        self._lock = Lock()
        self.pools: dict[str, Queue[Any]] = {}

    def _create_conn(self, db: str) -> Any:
        settings = self._settings_provider()
        return self._connect_fn(
            host=settings.mysql_host,
            port=settings.mysql_port,
            user=settings.mysql_user,
            password=settings.mysql_password,
            database=db,
            charset=settings.mysql_charset,
            autocommit=False,
            connect_timeout=max(1, int(settings.db_connect_timeout)),
            read_timeout=30,
            write_timeout=30,
        )

    def init_pool(self, db: str) -> None:
        with self._lock:
            if db in self.pools:
                return
            queue: Queue[Any] = Queue(maxsize=self.pool_size)
            for _ in range(self.pool_size):
                queue.put(self._create_conn(db))
            self.pools[db] = queue

    def get(self, db: str, timeout: float | None = None) -> Any:
        wait_timeout = self._settings_provider().db_pool_get_timeout if timeout is None else float(timeout)
        try:
            conn = self.pools[db].get(timeout=max(0.1, wait_timeout))
        except Empty as exc:
            raise RuntimeError(f"数据库连接池耗尽：{db}，等待 {wait_timeout}s 后仍无可用连接") from exc

        try:
            conn.ping(reconnect=True)
        except Exception:
            try:
                conn.close()
            except Exception:
                pass
            conn = self._create_conn(db)
        return conn

    def put(self, db: str, conn: Any) -> None:
        if conn is None:
            return
        try:
            self.pools[db].put_nowait(conn)
        except Full:
            try:
                conn.close()
            except Exception:
                pass


def write_df_to_mysql(
    symbol_code: str,
    db_name: str,
    table: str,
    df: pd.DataFrame,
    cols: list[str],
    *,
    settings: StorageSettings,
    db_pools: ConnectionPools,
    schema_cache: MutableMapping[str, dict[str, str]] | None = None,
    logger: Logger | None = None,
    ensure_schema: Callable[..., None] = ensure_table_and_columns,
    sql_builder: Callable[[str, list[str], bool], str] = compose_upsert_sql,
    values_builder: Callable[[pd.DataFrame, list[str]], list[list[Any]]] = df_to_db_values,
    chunker: Callable[[list[Any], int], Any] = chunk_iter,
) -> int:
    """Upsert selected DataFrame columns without requiring a live database in tests."""
    if df is None or df.empty:
        return 0

    log = logger or (lambda _message: None)
    reset = df.reset_index(drop=True)
    available = [column for column in cols if column in reset.columns]
    if not available:
        return 0

    key_cols = {"ts_code", "trade_date"}
    keep_cols: list[str] = []
    for column in available:
        if column in key_cols:
            keep_cols.append(column)
            continue
        try:
            if reset[column].isna().all():
                continue
        except Exception:
            pass
        keep_cols.append(column)

    if set(keep_cols).issubset(key_cols):
        return 0

    reset = reset[keep_cols]
    reset["trade_date"] = pd.to_datetime(reset["trade_date"], errors="coerce").dt.date
    reset = reset.dropna(subset=["trade_date"])
    if reset.empty:
        return 0

    if settings.dry_run:
        log(f"[{symbol_code}] DRY_RUN=1，跳过写库；列数={len(keep_cols)}")
        try:
            log(f"[{symbol_code}] 列：{keep_cols}")
            log(reset.tail(3))
        except Exception:
            pass
        return int(len(reset))

    if db_name not in db_pools.pools:
        db_pools.init_pool(db_name)
    conn = db_pools.get(db_name)
    cursor: Any = None
    had_error = False
    try:
        cursor = conn.cursor()
        ensure_schema(conn, db_name, table, keep_cols, schema_cache=schema_cache)
        sql = sql_builder(table, keep_cols, settings.only_update_missing)
        data = values_builder(reset, keep_cols)
        for batch in chunker(data, settings.batch_size):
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
            conn = None
            try:
                conn = db_pools._create_conn(db_name)
            except Exception as exc:
                log(f"[{symbol_code}] 写库失败后重建数据库连接失败：{exc}")
        if conn is not None:
            db_pools.put(db_name, conn)


def assert_mysql_available(
    db_names: list[str] | tuple[str, ...] | set[str],
    *,
    settings: StorageSettings,
    connect_fn: ConnectionFactory | None = None,
) -> None:
    if settings.dry_run:
        return
    connect_impl = connect_fn or connect
    for db_name in sorted({str(name).strip() for name in db_names if str(name).strip()}):
        conn = None
        try:
            conn = connect_impl(
                host=settings.mysql_host,
                port=settings.mysql_port,
                user=settings.mysql_user,
                password=settings.mysql_password,
                database=db_name,
                charset=settings.mysql_charset,
                autocommit=True,
                connect_timeout=max(1, int(settings.db_connect_timeout)),
                read_timeout=10,
                write_timeout=10,
            )
        except Exception as exc:
            raise RuntimeError(
                f"无法连接 MySQL：{settings.mysql_host}:{settings.mysql_port}/{db_name}。"
                "请确认 MySQL 服务已启动、端口和账号密码正确，并且目标数据库已创建；"
                "连接参数来自主项目配置 config/config.ini、config/config.local.ini "
                "以及 [mysql] password_env 指向的环境变量（默认 MYSQL_PASSWORD）；"
                "也可通过 --mysql-password、--mysql-password-env 或 --mysql-password-prompt 传入密码。"
                f" 原始错误：{exc}"
            ) from exc
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass


def get_effective_start_date(conn, db_name: str, table: str, ts_code: str, user_start: str, week_freq="W-FRI"):
    """
    从库里取 MAX(trade_date)，按“用户起点 vs 最新日期+1”确定本次拉取起点。
    返回 (eff_start_yyyymmdd, latest_trade_date_or_none)。
    """
    try:
        cur = conn.cursor()

        cur.execute("SELECT 1 FROM information_schema.tables WHERE table_schema=%s AND table_name=%s", (db_name, table))
        if cur.fetchone() is None:
            cur.close()
            return user_start, None

        cur.execute(f"SELECT MAX(trade_date) FROM `{table}` WHERE ts_code=%s", (ts_code,))
        row = cur.fetchone()
        cur.close()

        if not row or not row[0]:
            return user_start, None

        latest_dt: dt.date = row[0]
        user_dt = datetime.strptime(user_start, "%Y%m%d").date()
        next_dt = latest_dt + timedelta(days=1)
        eff_dt = max(user_dt, next_dt)
        return eff_dt.strftime("%Y%m%d"), latest_dt
    except Exception:
        return user_start, None


def read_existing_trade_dates(
    conn, db_name: str, table: str, ts_code: str, start_date: str, end_date: str, *, logger: Logger
) -> list[dt.date]:
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                "SELECT 1 FROM information_schema.tables WHERE table_schema=%s AND table_name=%s", (db_name, table)
            )
            if cur.fetchone() is None:
                return []

            start_dt = datetime.strptime(start_date, "%Y%m%d").date()
            end_dt = datetime.strptime(end_date, "%Y%m%d").date()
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
        logger(f"[{ts_code}] 读取库内 trade_date 失败：{e}")
        return []


def read_empty_daily_dates(
    conn,
    db_name: str,
    table: str,
    ts_code: str,
    start_date: str,
    end_date: str,
    *,
    fill_empty_daily: bool,
    required_columns: tuple[str, ...],
    logger: Logger,
) -> list[dt.date]:
    if not fill_empty_daily:
        return []
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                "SELECT 1 FROM information_schema.tables WHERE table_schema=%s AND table_name=%s", (db_name, table)
            )
            if cur.fetchone() is None:
                return []

            cur.execute(f"SHOW COLUMNS FROM `{table}`;")
            schema_cols = {str(row[0]).lower() for row in cur.fetchall()}
            required = [c for c in required_columns if c.lower() in schema_cols]
            if not required:
                return []

            start_dt = datetime.strptime(start_date, "%Y%m%d").date()
            end_dt = datetime.strptime(end_date, "%Y%m%d").date()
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
        logger(f"[{ts_code}] 读取主行情空值日期失败：{e}")
        return []


__all__ = [
    "ConnectionPools",
    "DECIMAL_RE",
    "StorageSettings",
    "TABLE_SCHEMA_CACHE",
    "assert_mysql_available",
    "base_sql_type",
    "chunk_iter",
    "compose_upsert_sql",
    "df_to_db_values",
    "dtype_for",
    "ensure_table_and_columns",
    "need_type_upgrade",
    "get_effective_start_date",
    "read_existing_trade_dates",
    "read_empty_daily_dates",
    "safe_table_name",
    "write_df_to_mysql",
]
